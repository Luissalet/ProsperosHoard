"""Speech synthesis through the family proxy, with an explicit local reserve."""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from time import monotonic, sleep
from typing import Any, Callable
import json
import re
import wave

from .hoard_link._hubclient import fetch_detailed
from .util import write_text_atomic

VERSION = "cyrano.voice/v0"
VOICE_APPS = ("boltagon", "cyrano")
LOCAL_ORIGINS = (*VOICE_APPS, "prospero")
CALLER = ContextVar("prospero_voice_caller", default="")
LEGACY_RETURN_REASON = "Synthesize the requested text as a WAV file"
LOCALES = {"es": "es", "es-es": "es-ES", "en": "en", "en-gb": "en-GB", "en-us": "en-US"}
RESIDENT_ENGINES = {"qwen3-tts", "voxcpm2"}
READY = {"cold", "loading", "ready", "busy"}
UNSUBMITTED = {
    "app_down", "app_missing", "app_stopped", "not_running", "tool_missing", "unknown_tool",
    "no_hub", "voice_disabled", "voice_config_invalid", "voice_queue_full", "module_disabled",
}
PENDING = {"queued", "running"}


class VoiceProviderError(ValueError):
    def __init__(self, code: str, message: str, *, job_id: str | None = None):
        self.code, self.job_id = code, job_id
        super().__init__(message)


@dataclass(frozen=True)
class Speech:
    wav: bytes
    engine_id: str
    via: str = "boltagon"


def origin(headers, body: dict | None = None) -> str:
    """Accept the proxy caller, an explicit origin, or the pre-marker gateway's reason."""
    body = body or {}
    args = body.get("arguments")
    args = args if isinstance(args, dict) else {}
    candidates = (body.get("origin"), args.get("origin"), body.get("caller"), body.get("agent"),
                  headers.get(b"x-agent-id", b"").decode("utf-8", "replace"))
    identities = [v.strip().lower() for v in candidates if isinstance(v, str) and v.strip()]
    returning = next((v for v in identities if v in LOCAL_ORIGINS), None)
    if returning or args.get("reason", body.get("reason")) == LEGACY_RETURN_REASON:
        return returning or "cyrano"
    return identities[0] if identities else ""


def remote_arguments(spec: dict[str, Any]) -> dict | None:
    if CALLER.get() in LOCAL_ORIGINS or spec.get("origin") in LOCAL_ORIGINS or spec.get("local_only"):
        return None
    if any(spec.get(key) for key in ("voice_id", "preset", "pitch", "style", "lexicon")):
        return None
    if spec.get("voice_ref") not in (None, "", "default"):
        return None
    engine = spec.get("engine_id")
    if engine and engine not in RESIDENT_ENGINES and not (engine == "piper" and spec.get("legacy_links_default")):
        return None
    language = spec.get("language") or "es-ES"
    locale = language.strip().lower().replace("_", "-") if isinstance(language, str) else ""
    if locale not in LOCALES:
        return None
    speed = spec.get("speed")
    if speed is not None and (not isinstance(speed, (int, float)) or not 0.5 <= speed <= 2.0):
        return None
    return {"version": VERSION, "voice": "default", "lang": LOCALES[locale],
            "speed": speed if speed is not None else 1.0,
            **({"engine": engine} if engine in RESIDENT_ENGINES else {})}


def _error_code(reply: dict) -> str:
    for value in (reply.get("error"), reply.get("result"), reply):
        if isinstance(value, dict):
            value = value.get("detail", value)
        if isinstance(value, dict):
            value = value.get("code") or value.get("kind") or value.get("error")
        if isinstance(value, str):
            code = value.strip().lower().split(":", 1)[0]
            if re.fullmatch(r"[a-z][a-z0-9_]*", code):
                return code
    return ""


def _receipt_id(reply: dict) -> str | None:
    pending = [reply]
    while pending:
        item = pending.pop()
        value = item.get("job_id")
        if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value):
            return value
        pending.extend(item[key] for key in ("error", "details", "detail", "result", "receipt", "job")
                       if isinstance(item.get(key), dict))
    return None


@dataclass
class SpeechChoice:
    """Pin the voice of a resumable job after its first successful synthesis."""

    path: Path
    via: str | None = None
    engine_id: str | None = None

    @classmethod
    def load(cls, work_dir: Path, *, legacy_audio: bool) -> SpeechChoice:
        path = work_dir / "speech-provider.json"
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls(path, "prospero" if legacy_audio else None)
        except (OSError, ValueError) as exc:
            raise VoiceProviderError("voice_provider_invalid", "Cannot read the saved speech provider / No se puede leer el proveedor guardado") from exc
        if not isinstance(saved, dict) or saved.get("via") not in {"prospero", "boltagon"}:
            raise VoiceProviderError("voice_provider_invalid", "Invalid saved speech provider / Proveedor de voz guardado inválido")
        engine_id = saved.get("engine_id")
        if not isinstance(engine_id, str) or not engine_id:
            raise VoiceProviderError("voice_provider_invalid", "Invalid saved speech engine / Motor de voz guardado inválido")
        return cls(path, saved["via"], engine_id)

    def record(self, via: str, engine_id: str) -> None:
        if self.engine_id is None:
            write_text_atomic(self.path, json.dumps({"via": via, "engine_id": engine_id}))
            self.via, self.engine_id = via, engine_id


class VoiceProvider:
    def __init__(self, call: Callable[[str, str, dict, float], dict]):
        self.call = call

    @classmethod
    def through_hub(cls, hub: str, token_file: Path) -> VoiceProvider:
        def call(app: str, tool: str, arguments: dict, timeout: float) -> dict:
            try:
                token = token_file.read_text(encoding="utf-8").strip()
            except OSError:
                token = ""
            if not token:
                return {"ok": False, "code": "no_hub"}
            status, reply, problem = fetch_detailed(
                f"{hub.rstrip('/')}/api/apps/{app}/call",
                {"tool": tool, "arguments": arguments, "timeout_s": timeout},
                headers={"Authorization": "Bearer " + token}, timeout=timeout + 2,
            )
            if not isinstance(reply, dict):
                return {"ok": False, "status": status, "transport": problem}
            return {"status": status, **reply}
        return cls(call)

    def synthesize(self, text: str, spec: dict[str, Any], *, expected_engine: str | None = None) -> Speech | None:
        args = remote_arguments(spec)
        if args is None or not text.strip() or len(text) > 20_000:
            return None
        for app in VOICE_APPS:
            ready = self.call(app, "voice_status", {"version": VERSION}, 3)
            health = ready.get("result")
            if ready.get("ok") is not True or not isinstance(health, dict):
                continue
            engine = health.get("engine_id")
            if (health.get("version") != VERSION or health.get("state") not in READY
                    or not isinstance(engine, str) or not engine
                    or (expected_engine or args.get("engine", engine)) != engine):
                return None
            # Pin the announced engine so the gateway cannot choose a different voice.
            reply = self.call(app, "voice_tts", {
                **args, "engine": engine, "text": text, "origin": "prospero",
                "reason": "Synthesize the requested speech for a production",
            }, 62)
            result = reply.get("result")
            if reply.get("ok") is True and isinstance(result, dict) and result.get("ok") is True:
                return self._read_wav(result, engine)
            code = _error_code(reply)
            job_id = _receipt_id(reply)
            if job_id and (code in {"timeout", "outcome_unknown"} or reply.get("submission_unknown")
                           or (isinstance(result, dict) and result.get("state") in PENDING)):
                return self._wait_for_job(app, job_id, engine)
            if not job_id and not reply.get("submission_unknown") and self._unsubmitted(reply, code):
                return None
            uncertain = (reply.get("status") is None or reply.get("submission_unknown")
                         or reply.get("status") in (502, 504) or code in {"timeout", "outcome_unknown"})
            raise VoiceProviderError("voice_outcome_unknown" if uncertain else "voice_provider_error",
                                     "Boltagon did not return a usable synthesis receipt / Boltagon no devolvió un recibo utilizable",
                                     job_id=job_id)
        return None

    @staticmethod
    def _unsubmitted(reply: dict, code: str) -> bool:
        if code in UNSUBMITTED or reply.get("status") == 404:
            return True
        return reply.get("status") is None and str(reply.get("error", "")).lower() == (
            "voice provider not reachable or tool unavailable"
        )

    def _wait_for_job(self, app: str, job_id: str, engine: str) -> Speech:
        deadline = monotonic() + 48
        while monotonic() < deadline:
            reply = self.call(app, "voice_status", {"version": VERSION, "job_id": job_id}, 3)
            status = reply.get("result")
            job = status.get("job") if isinstance(status, dict) else None
            if isinstance(job, dict) and job.get("job_id") == job_id:
                if job.get("state") == "succeeded":
                    return self._read_wav(job, engine)
                if job.get("state") in {"error", "cancelled"}:
                    raise VoiceProviderError("voice_provider_error", "The voice job failed / Falló la locución", job_id=job_id)
            sleep(0.5)
        raise VoiceProviderError("voice_outcome_unknown", "The voice job is still pending / La locución sigue pendiente",
                                 job_id=job_id)

    @staticmethod
    def _read_wav(result: dict, engine: str) -> Speech:
        path_value = result.get("path")
        used_engine = result.get("engine_id")
        via = "prospero" if result.get("via") == "prospero" else "boltagon"
        try:
            if (result.get("version") != VERSION or not isinstance(used_engine, str) or not used_engine
                    or (via == "boltagon" and used_engine != engine)):
                raise ValueError("The reply does not describe the selected engine")
            path = Path(path_value or "")
            if not path.is_absolute() or path.suffix.lower() != ".wav":
                raise ValueError("Expected a shared absolute WAV path")
            wav = path.read_bytes()
            size = result.get("bytes")
            if size is not None and size != len(wav):
                raise ValueError("WAV size disagrees with the receipt")
            with wave.open(BytesIO(wav), "rb") as audio:
                if not audio.readframes(1):
                    raise ValueError("Empty WAV")
        except (OSError, ValueError, TypeError, EOFError, wave.Error) as exc:
            raise VoiceProviderError("voice_audio_unavailable",
                                     "The returned WAV is not accessible / El WAV devuelto no es accesible") from exc
        return Speech(wav, used_engine, via)
