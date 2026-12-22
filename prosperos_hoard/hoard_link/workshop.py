"""«In the workshop»: an app sends the worker it runs on this computer's GPU to a Spark that is a workshop, and its files come back.

    from .hoard_link import workshop

    if workshop.available(memory_gb=30):                      # a Spark is a workshop and a job like this fits; asks once, never raises
        workshop.run(["{python}", "{code}/worker.py", "{in}/request.json"], code=[worker_folder], files=[request, picture],
                     out=folder, needs={"gpu": True, "memory_gb": 30}, title="Mesh of the case", tell=lambda share, text: ...)

The program is the app's own: its code travels as a package, its files beside it, and ``{python}``, ``{code}``, ``{in}``, ``{out}`` and ``{models}``
are its places over there (also inside a ``.json`` it is given). Lines it prints as ``@@{"progress": 0.4, "es": "…", "en": "…"}`` are its progress.
``models=[{"repo", "revision", "to", "files"}]`` brings weights the first time. ``run_kind("mesh", [picture], {...}, out=folder)`` asks for a job Prometheus
already knows how to do, with nothing of the app's own. Prometheus queues it, finds room and keeps the limits of the machines.

Only the standard library. Prometheus is found where it lives now (``where.app_url``), so it works from any computer of the house."""

from __future__ import annotations

import io
import json
import os
import re
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from .atomic import replace_with_retry

SKIP = re.compile(r"(^|/)(__pycache__|\.git|\.venv|node_modules|\.pytest_cache)(/|$)|\.pyc$")
FINAL = ("done", "failed", "cancelled")
_known: dict[str, Any] = {"at": 0.0, "status": None}


class WorkshopError(RuntimeError):
    """The work did not come out; the text says why, for the person."""

    def __init__(self, message: str, code: str = "workshop"):
        super().__init__(message)
        self.code = code


def base_url() -> str:
    """Where Prometheus is now, or an empty text."""
    own = os.environ.get("HOARD_WORKSHOP_URL", "").rstrip("/")
    if own:
        return own
    try:
        from .where import app_url

        return str(app_url("prometheus", "http://127.0.0.1:5205") or "").rstrip("/")
    except Exception:  # noqa: BLE001 - without it there is simply no workshop
        return ""


def _open(request: urllib.request.Request, timeout: float) -> Any:
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout)


def call(tool: str, arguments: Optional[dict[str, Any]] = None, *, base: str = "", timeout: float = 30.0) -> dict[str, Any]:
    base = base or base_url()
    if not base:
        raise WorkshopError("Prometheus no contesta / Prometheus does not answer", "unavailable")
    body = json.dumps({"name": tool, "arguments": arguments or {}}, ensure_ascii=False).encode("utf-8")
    try:
        with _open(urllib.request.Request(base + "/api/ui/call", body, {"Content-Type": "application/json"}), timeout) as answer:
            data = json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        with exc:
            try:
                data = json.loads(exc.read().decode("utf-8"))
            except ValueError:
                data = {}
        raise WorkshopError(str(data.get("error") or f"HTTP {exc.code}"), str(data.get("code") or "workshop")) from None
    except (OSError, ValueError) as exc:
        raise WorkshopError(f"Prometheus no contesta / Prometheus does not answer ({type(exc).__name__})", "unavailable") from None
    if isinstance(data, dict) and data.get("error") and not data.get("id"):
        raise WorkshopError(str(data["error"]), str(data.get("code") or "workshop"))
    return data


def status(*, max_age_s: float = 15.0) -> Optional[dict[str, Any]]:
    """What the Sparks are for now (``workshop_status``), or None. Kept for a few seconds: ask it freely."""
    if time.monotonic() - _known["at"] > max_age_s or _known["at"] == 0.0:
        try:
            _known["status"] = call("workshop_status", timeout=6)
        except WorkshopError:
            _known["status"] = None
        _known["at"] = time.monotonic()
    return _known["status"]


def available(*, memory_gb: float = 0.0) -> bool:
    """A Spark is a workshop now, big enough for that. It may be busy: then the work waits its turn there."""
    now = status()
    return bool(now) and any(s.get("mode") == "workshop" and ((s.get("memory") or {}).get("total") or 0) >= memory_gb * 1e9 for s in now.get("sparks") or [])


def choices() -> list[dict[str, str]]:
    """For a selector «where to run it» of an app: empty while no Spark is a workshop."""
    return [{"value": "workshop", "es": "En el taller", "en": "In the workshop"}] if available() else []


def upload(base: str, path: str | os.PathLike, *, name: str = "", data: Optional[bytes] = None, timeout: float = 3600.0) -> str:
    """Leave a file for a job; its id goes in ``inputs``. It is read as it is sent, never whole in memory."""
    path = Path(path)
    label = re.sub(r'[\r\n"]', "_", name or path.name)
    mark = uuid.uuid4().hex
    head = f'--{mark}\r\nContent-Disposition: form-data; name="files"; filename="{label}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode("utf-8")
    tail = f"\r\n--{mark}--\r\n".encode("ascii")
    size = len(data) if data is not None else path.stat().st_size

    def body() -> Iterable[bytes]:
        yield head
        if data is not None:
            yield data
        else:
            with path.open("rb") as fh:
                while chunk := fh.read(2**20):
                    yield chunk
        yield tail

    request = urllib.request.Request(base + "/api/workshop/files", body(), {"Content-Type": f"multipart/form-data; boundary={mark}", "Content-Length": str(len(head) + size + len(tail))}, method="POST")
    try:
        with _open(request, timeout) as answer:
            return str(json.loads(answer.read().decode("utf-8"))["files"][0]["upload"])
    except (OSError, ValueError, KeyError, IndexError) as exc:
        raise WorkshopError(f"{label}: no se ha podido enviar / could not be sent ({type(exc).__name__})", "upload") from None


def download(base: str, task: dict[str, Any], folder: str | os.PathLike, *, names: Optional[Iterable[str]] = None, timeout: float = 3600.0) -> list[Path]:
    """The files a finished job left, in ``folder``, with their own subfolders."""
    folder, out, wanted = Path(folder), [], set(names or [])
    for item in task.get("outputs") or []:
        parts = [p for p in str(item["name"]).split("/") if p not in ("", ".", "..")]
        if not parts or (wanted and item["name"] not in wanted):
            continue
        target = folder.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        address = urllib.parse.quote(item["url"], safe="/?&=%:~+,")
        try:
            with _open(urllib.request.Request(base + address), timeout) as answer, open(str(target) + ".part", "wb") as fh:
                while chunk := answer.read(2**20):
                    fh.write(chunk)
        except OSError as exc:
            raise WorkshopError(f"{item['name']}: no ha llegado / did not arrive ({type(exc).__name__})", "download") from None
        replace_with_retry(str(target) + ".part", target)
        out.append(target)
    return out


def package(code: Iterable[str | os.PathLike]) -> bytes:
    """The code a worker needs, as one package: each folder or file keeps its name at the top."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz", compresslevel=3) as tar:
        for item in code:
            path = Path(item)
            tar.add(path, arcname=path.name, filter=lambda info: None if SKIP.search(info.name) else info)
    return buffer.getvalue()


def run(command: list[str], *, out: str | os.PathLike, code: Iterable[str | os.PathLike] = (), files: Iterable[str | os.PathLike] = (), needs: Optional[dict[str, Any]] = None,
        models: Optional[list[dict[str, Any]]] = None, packages: Optional[list[str]] = None, env: Optional[dict[str, str]] = None, title: str = "", app: str = "",
        tell: Optional[Callable[[Optional[float], str], None]] = None, cancelled: Callable[[], bool] = lambda: False, lang: str = "es", node: str = "", poll_s: float = 2.0) -> dict[str, Any]:
    """Run an app's worker in the workshop and wait for its files in ``out``. Raises :class:`WorkshopError`; ``cancelled()`` stops it there too."""
    packed = "code.tar.gz" if code else ""
    return run_kind("app", files, {"command": [str(c) for c in command], "code": packed, "title": title, "needs": needs, "models": models, "packages": packages, "env": env},
                    out=out, title=title, app=app, tell=tell, cancelled=cancelled, lang=lang, node=node, poll_s=poll_s, package_of=code if packed else ())


def run_kind(kind: str, files: Iterable[str | os.PathLike], params: dict[str, Any], *, out: str | os.PathLike, title: str = "", app: str = "",
             tell: Optional[Callable[[Optional[float], str], None]] = None, cancelled: Callable[[], bool] = lambda: False, lang: str = "es", node: str = "", poll_s: float = 2.0,
             package_of: Iterable[str | os.PathLike] = (), wanted: Callable[[str], bool] = lambda name: True) -> dict[str, Any]:
    """The same with a kind of job Prometheus already has (``mesh``, ``image``, ``transcribe``, ``video``, ``render``, ``slice``): nothing of the app travels but its files.
    ``wanted(name)`` chooses which of the files that came out are brought."""
    base = base_url()
    say = tell or (lambda share, text: None)
    say(None, "Enviando al taller" if lang == "es" else "Sending to the workshop")
    inputs = [upload(base, "code.tar.gz", data=package(package_of))] if package_of else []
    inputs += [upload(base, f) for f in files]
    task = call("workshop_task_start", {"kind": kind, "inputs": inputs, "title": title, "by": app or "app", "node": node, "params": params}, base=base, timeout=60)
    ident, silent = task["id"], 0
    while True:
        if cancelled():
            call("workshop_task_cancel", {"task": ident}, base=base)
            raise WorkshopError("Cancelado / Cancelled", "cancelled")
        try:
            task, silent = call("workshop_task_get", {"task": ident, "lines": 60}, base=base), 0
        except WorkshopError:                       # Prometheus restarting: the job goes on by itself on its Spark
            silent += 1
            if silent > 150:
                raise
            time.sleep(poll_s)
            continue
        if task["state"] in FINAL:
            break
        words = task.get("waiting") or task.get("step") or {}
        say(task.get("progress"), str(words.get(lang) or words.get("es") or "") if isinstance(words, dict) else str(words))
        time.sleep(poll_s)
    if task["state"] != "done":
        reason = task.get("error") or {}
        raise WorkshopError(str(reason.get(lang) or reason.get("es") or task["state"]) if isinstance(reason, dict) else str(reason), task["state"])
    say(0.99, "Trayendo el resultado" if lang == "es" else "Bringing the result")
    return {**task, "files": download(base, task, out, names=[o["name"] for o in task.get("outputs") or [] if wanted(o["name"])])}


__all__ = ["WorkshopError", "available", "base_url", "call", "choices", "download", "package", "run", "run_kind", "status", "upload"]
