"""Stock Piper narration with explicit, project-scoped reuse of verified sentence PCM."""
from __future__ import annotations

import hashlib
import io
import json
import re
import wave
from collections import OrderedDict, defaultdict, deque
from importlib.metadata import version
from pathlib import Path
from typing import Any, Callable

from . import voice_lab, voices
from .voice_lab import VoiceSpecError

_TAG = re.compile(r"^\[([^\[\]\n]{1,48})\][ \t]*")
_PARAGRAPH = re.compile(r"\n\s*\n+|\n(?=[ \t]*\[)")


def directory(job_id: str) -> str:
    # Each edition owns its chapters, subtitle files and manifest, even for an identical manuscript.
    return "cast-" + hashlib.sha256(job_id.encode()).hexdigest()[:32]


def previous(store, params: dict) -> tuple[Path, list[dict]] | None:
    base = params.get("reuse_job")
    if not base:
        return None
    old = store.get_job(base)
    if (old["type"] != "audiobook" or old["state"] != "done" or not params.get("project_id")
            or old["project_id"] != params["project_id"] or old["params"].get("cast") is None):
        raise VoiceSpecError("bad_book_revision", "Choose a finished cast audiobook from this project.")
    root = store.data_dir / "voice_studio" / "audiobooks"
    folder = root / directory(old["id"])
    if not folder.is_dir() or folder.resolve().parent != root.resolve():
        raise VoiceSpecError("missing_book_revision", "The earlier narration is unavailable. Render a new edition.")
    chapters = old["outputs"].get("chapters")
    if not chapters:
        raise VoiceSpecError("missing_book_revision", "The earlier narration has no chapters.")
    return folder, chapters


def plan(store, params: dict, chapters: list[dict], split: Callable) -> list[list[tuple[str, str]]]:
    spec, cast = params["voice"], params["cast"]
    if not params.get("project_id"):
        raise VoiceSpecError("project_required", "Select a project to use a cast.")
    store.get_project(params["project_id"])
    if (spec.get("engine_id") != "piper" or not spec.get("voice_ref")
            or any(spec.get(k) for k in ("preset", "voice_id", "style", "pitch"))):
        raise VoiceSpecError("bad_cast", "Select Piper and an installed narrator voice_ref. Library voices and presets are unavailable.")
    if spec.get("speed") is not None and not 0.5 <= spec["speed"] <= 2:
        raise VoiceSpecError("bad_speed", "Use a Piper narration speed between 0.5 and 2.")
    available = {v["id"] for v in voices.list_curated_voices(store.data_dir / "voices") if v["downloaded"]}
    if any(v not in available for v in (spec["voice_ref"], *cast.values())):
        raise VoiceSpecError("missing_cast_voice", "Select installed Piper voices for the narrator and every role.")
    if len(cast) > 16 or any(not name.strip() or name.strip() != name or not _TAG.fullmatch(f"[{name}]") for name in cast):
        raise VoiceSpecError("bad_cast", "Use up to 16 role names of 1–48 characters without brackets.")
    previous(store, params)
    result = []
    for chapter in chapters:
        lines = []
        for paragraph in _PARAGRAPH.split(chapter["text"] or chapter["title"]):
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            tag = _TAG.match(paragraph)
            role = ""
            if tag:
                role, paragraph = tag[1], paragraph[tag.end():].strip()
                if role not in cast or not paragraph:
                    raise VoiceSpecError("bad_cast_role", f"Assign [{role}] a voice and give it text in the same paragraph.")
            elif paragraph.startswith("["):
                raise VoiceSpecError("bad_cast_role", "Use [Name] followed by the paragraph for that role.")
            lines.extend((role, text) for text in split(paragraph))
        result.append(lines)
    return result


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _model_hash(path: Path) -> str:
    h = hashlib.sha256()
    for part in (path, path.with_suffix(".onnx.json")):
        with part.open("rb") as stream:
            h.update(hashlib.file_digest(stream, "sha256").digest())
    return h.hexdigest()


class Reader:
    """One job. Consume matching occurrences in their original order, at most once each."""

    def __init__(self, store, params: dict, rate: int):
        self.params, self.rate = params, rate
        self.spec = params["voice"]
        self.version = version("piper-tts")
        self.folder = store.data_dir / "voices"
        self.models: OrderedDict[str, Any] = OrderedDict()
        self.hashes: dict[str, str] = {}
        self.used = 0
        self.index: dict[str, deque] = defaultdict(deque)
        source = previous(store, params)
        if source:
            root, chapters = source
            for idx, chapter in enumerate(chapters):
                manifest = root / f"ch{idx:03d}.lines.json"
                if not manifest.is_file() or manifest.resolve().parent != root.resolve():
                    raise VoiceSpecError("bad_book_revision", "The earlier chapter manifest is missing.")
                data = manifest.read_bytes()
                if _digest(data) != chapter.get("manifest_sha256"):
                    raise VoiceSpecError("bad_book_revision", "The earlier chapter manifest changed. Render again without reuse.")
                audio = root / f"ch{idx:03d}.wav"
                for line in json.loads(data):
                    self.index[line["signature"]].append((audio, line))

    def _render(self, voice_ref: str, spoken: str) -> bytes:
        # Keep at most two models for dialogue, local to this job. Never trigger a download.
        from piper import PiperVoice, SynthesisConfig

        if voice_ref not in self.models:
            if len(self.models) >= 2:
                self.models.popitem(last=False)
            self.models[voice_ref] = PiperVoice.load(str(self.folder / f"{voice_ref}.onnx"))
        self.models.move_to_end(voice_ref)
        buf = io.BytesIO()
        speed = self.spec.get("speed")
        with wave.open(buf, "wb") as stream:
            self.models[voice_ref].synthesize_wav(spoken, stream, syn_config=SynthesisConfig(length_scale=1 / speed if speed else None))
        return buf.getvalue()

    def _read(self, path: Path, line: dict) -> bytes:
        try:
            if path.resolve().parent != path.parent.resolve():
                raise ValueError()
            with wave.open(str(path), "rb") as wav:
                if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (self.rate, 1, 2):
                    raise ValueError()
                wav.setpos(line["start_frame"])
                data = wav.readframes(line["frames"])
            if len(data) == 2 * line["frames"] and _digest(data) == line["sha256"]:
                return data
        except (OSError, EOFError, wave.Error, ValueError):
            pass
        raise VoiceSpecError("bad_book_revision", "The earlier audio changed. Render again without reuse.")

    def sentence(self, role: str, text: str, start: int, convert: Callable[[bytes], bytes]) -> tuple[bytes, dict]:
        ref = self.params["cast"][role] if role else self.spec["voice_ref"]
        if ref not in self.hashes:
            self.hashes[ref] = _model_hash(self.folder / f"{ref}.onnx")
        spoken = voice_lab.apply_lexicon(text, self.spec.get("lexicon"))
        key = _digest(json.dumps([1, self.version, self.rate, ref, self.hashes[ref],
                                  self.spec.get("speed"), role, spoken], ensure_ascii=False).encode())
        if self.index.get(key):
            pcm = self._read(*self.index[key].popleft())
            self.used += 1
        else:
            pcm = convert(self._render(ref, spoken))
        return pcm, {"role": role, "voice_ref": ref, "signature": key, "sha256": _digest(pcm),
                     "start_frame": start, "frames": len(pcm) // 2}
