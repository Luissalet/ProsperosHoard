"""One small text encoder on the processor, shared by the family: turns texts into vectors that are near when they mean
the same, in Spanish, English and some forty languages more.

    from hoard_link import encoder

    model = encoder.load()                       # None when it is not installed; never downloads anything
    if model:
        vectors = model.encode(["la escena donde Inés miente"])      # float32, one row per text, length 1

A model is a folder with ``model.onnx``, ``tokenizer.json`` and ``encoder.json``::

    {"id": "bekko-a8m-384", "pooling": "mean", "normalize": true, "dims": 384, "query_prefix": "", "doc_prefix": "",
     "max_tokens": 512}

``id`` names the vector space: keep it next to stored vectors and make them again when it is another. The folders live in
``~/.hoard/encoders/<id>`` (``HOARD_ENCODERS`` moves them), so every app of this computer reads the same files. An app
with a model of its own passes its folder: ``encoder.load("…/tool-router")``.

It needs ``numpy``, ``onnxruntime`` and ``tokenizers`` (no torch); none is imported before :func:`load`.
``python -m hoard_link.encoder install`` installs what is missing and fetches the default model (160 MB, once);
``python -m hoard_link.encoder`` says how it is.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from ._process import run_hidden

DEFAULT = "bekko-a8m-384"
PACKAGES = {"numpy": "numpy>=1.26", "onnxruntime": "onnxruntime>=1.20", "tokenizers": "tokenizers>=0.20,<1"}
_HF = "https://huggingface.co/hotchpotch/bekko-embedding-v1-a8m/resolve/c721113d59a1d91b447450324f51c4b3332c924a"
#: What ``install`` can fetch: ``{id: {"files": {name: (address, sha256)}, "encoder": {...}}}``.
MODELS: dict[str, dict[str, Any]] = {
    DEFAULT: {
        "source": "hotchpotch/bekko-embedding-v1-a8m", "license": "MIT",
        "files": {"model.onnx": (f"{_HF}/onnx/model.onnx", "96d8cc6199e96357b21b2fb12f6d7ffd2d4abc7b182fe94b5468fbd6dc819af7"),
                  "tokenizer.json": (f"{_HF}/tokenizer.json", "8bd47075711f75a143d1b78e01a41cc65c1c591b00d3cfeffc23db07adce1392")},
        "encoder": {"id": DEFAULT, "pooling": "mean", "normalize": True, "dims": 384, "query_prefix": "", "doc_prefix": "", "max_tokens": 512},
    },
}


def home() -> Path:
    """Where the models of this computer live."""
    told = os.environ.get("HOARD_ENCODERS")
    if told:
        return Path(told).expanduser()
    root = os.environ.get("HOARD_HOME")
    return (Path(root).expanduser() if root else Path.home() / ".hoard") / "encoders"


def missing_packages() -> list[str]:
    return [name for name in PACKAGES if importlib.util.find_spec(name) is None]


def folder_of(which: Any = None) -> Optional[Path]:
    """The folder of a model given by id or by path, when it is complete."""
    path = Path(str(which)).expanduser() if which and (os.sep in str(which) or "/" in str(which)) else home() / str(which or DEFAULT)
    return path if all((path / name).is_file() for name in ("model.onnx", "tokenizer.json", "encoder.json")) else None


def installed(which: Any = None) -> bool:
    return not missing_packages() and folder_of(which) is not None


class Encoder:
    """A loaded model. :meth:`encode` may be called from several threads."""

    def __init__(self, folder: Path):
        import onnxruntime
        from tokenizers import Tokenizer
        self.folder = Path(folder)
        told = json.loads((self.folder / "encoder.json").read_text(encoding="utf-8"))
        self.id = str(told.get("id") or self.folder.name)
        self.dims = int(told.get("dims") or 0)
        self.max_tokens = int(told.get("max_tokens") or 512)
        self.pooling = str(told.get("pooling") or "mean")
        self.normalize = told.get("normalize") is not False
        self.prefixes = {"query": str(told.get("query_prefix") or ""), "document": str(told.get("doc_prefix") or "")}
        words = Tokenizer.from_file(str(self.folder / "tokenizer.json"))
        if hasattr(words, "no_padding"):
            words.no_padding()
            words.enable_truncation(self.max_tokens)
        elif hasattr(words, "compile"):                      # tokenizers 1.x: settings first, then a compiled one
            words.padding = None
            words = words.compile()
        self._words = words
        self._ort = onnxruntime
        self._sessions: dict[int, Any] = {}
        self._lock = threading.Lock()
        self._inputs = {i.name for i in self._session(1).get_inputs()}

    def _session(self, threads: int) -> Any:
        with self._lock:
            found = self._sessions.get(threads)
            if found is None:
                options = self._ort.SessionOptions()
                options.intra_op_num_threads = threads       # 1: the calling thread does it all, with its own priority
                options.inter_op_num_threads = 1
                options.log_severity_level = 3
                options.enable_cpu_mem_arena = False         # a long batch does not leave its memory taken
                options.add_session_config_entry("session.intra_op.allow_spinning", "0")
                found = self._sessions[threads] = self._ort.InferenceSession(str(self.folder / "model.onnx"), options, providers=["CPUExecutionProvider"])
            return found

    def encode(self, texts: Iterable[str], *, kind: str = "document", threads: int = 1, batch: int = 16) -> Any:
        """One vector per text (``kind``: ``document`` or ``query``, for the models that tell them apart)."""
        import numpy as np
        prefix = self.prefixes.get(kind, "")
        items = [prefix + str(t or " ") for t in texts]
        out = np.zeros((len(items), self.dims), dtype=np.float32)
        if not items:
            return out
        ids = [e.ids[:self.max_tokens] or [0] for e in self._words.encode_batch(items)]
        session = self._session(max(1, int(threads)))
        order = sorted(range(len(ids)), key=lambda i: len(ids[i]))       # texts of a length go together: less padding
        for start in range(0, len(order), batch):
            rows = order[start:start + batch]
            wide = max(len(ids[i]) for i in rows)
            tokens, mask = np.zeros((len(rows), wide), dtype=np.int64), np.zeros((len(rows), wide), dtype=np.int64)
            for n, i in enumerate(rows):
                tokens[n, :len(ids[i])] = ids[i]
                mask[n, :len(ids[i])] = 1
            feed = {"input_ids": tokens, "attention_mask": mask}
            if "token_type_ids" in self._inputs:
                feed["token_type_ids"] = np.zeros_like(tokens)
            hidden = session.run(None, feed)[0]
            if hidden.ndim == 2:
                pooled = hidden
            elif self.pooling == "cls":
                pooled = hidden[:, 0]
            else:
                weight = mask[:, :, None].astype(np.float32)
                pooled = (hidden * weight).sum(1) / weight.sum(1)
            pooled = pooled[:, :self.dims]
            if self.normalize:
                pooled = pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)
            out[rows] = pooled
        return out


_loaded: dict[str, Encoder] = {}
_loading = threading.Lock()


def load(which: Any = None) -> Optional[Encoder]:
    """The model, loaded once per process (under a second); None when its files or packages are not there."""
    folder = folder_of(which)
    if folder is None or missing_packages():
        return None
    key = str(folder)
    with _loading:
        if key not in _loaded:
            _loaded[key] = Encoder(folder)
        return _loaded[key]


#: A one-step network, ``rows (int8) x vector (int8)``: the runtime multiplies small numbers several times faster than numpy.
_PRODUCT = "CAgSADpiChgKAWEKAWISAXkiDU1hdE11bEludGVnZXISAWdaFQoBYRIQCg4IAxIKCgMSAW4KAxIBZFoVCgFiEhAKDggDEgoKAxIBZAoDEgFxYhUKAXkSEAoOCAYSCgoDEgFuCgMSAXFCBAoAEA0="
_product: Any = None


def products(rows: Any, vector: Any) -> Any:
    """How much each stored vector (a row of int8) points where ``vector`` does, exactly, some 4 million rows a second and thread."""
    import numpy as np
    global _product
    small = np.rint(np.asarray(vector, np.float32) * (127.0 / max(1e-9, float(np.abs(vector).max())))).astype(np.int8)
    if _product is None:
        import base64
        import onnxruntime
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        options.log_severity_level = 3
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        _product = onnxruntime.InferenceSession(base64.b64decode(_PRODUCT), options, providers=["CPUExecutionProvider"])
    return _product.run(None, {"a": rows, "b": small[:, None]})[0][:, 0].astype(np.float32) / max(1e-9, float(np.linalg.norm(small.astype(np.float32))))


def unload(which: Any = None) -> None:
    """Give its memory back (some 300 MB); the next :func:`load` reads it again."""
    folder = folder_of(which)
    with _loading:
        _loaded.pop(str(folder), None)


def status(which: Any = None) -> dict[str, Any]:
    folder = folder_of(which)
    return {"id": str(which or DEFAULT), "installed": installed(which), "folder": str(folder or home() / str(which or DEFAULT)),
            "files": folder is not None, "missing_packages": missing_packages(), "loaded": str(folder) in _loaded}


def fetch(which: str = DEFAULT, say: Callable[[str], None] = lambda _t: None) -> Path:
    """Download the files of a known model, checked against their hash. Nothing is left half done."""
    import urllib.request
    model = MODELS[which]
    folder = home() / which
    folder.mkdir(parents=True, exist_ok=True)
    for name, (address, digest) in model["files"].items():
        target = folder / name
        if target.is_file() and _sha(target) == digest:
            continue
        part = folder / (name + ".part")
        say(f"{name}…")
        with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "hoard-link"}), timeout=60) as answer, open(part, "wb") as fh:
            shutil.copyfileobj(answer, fh, 1 << 20)
        if _sha(part) != digest:
            part.unlink()
            raise ValueError(f"{name}: the download is not the expected file")
        os.replace(part, target)
    (folder / "encoder.json").write_text(json.dumps(model["encoder"], indent=1), encoding="utf-8")
    return folder


def _sha(path: Path) -> str:
    done = hashlib.sha256()
    with open(path, "rb") as fh:
        for piece in iter(lambda: fh.read(1 << 20), b""):
            done.update(piece)
    return done.hexdigest()


def install(which: str = DEFAULT, say: Callable[[str], None] = lambda _t: None) -> dict[str, Any]:
    """Packages this Python lacks, then the files. Safe to repeat."""
    lacking = missing_packages()
    if lacking:
        say("pip install " + " ".join(lacking))
        steps = [[sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check"]]
        if importlib.util.find_spec("pip") is None:          # an environment made without it
            uv = shutil.which("uv")
            steps = [[uv, "pip", "install", "--quiet", "--python", sys.executable]] if uv else [[sys.executable, "-m", "ensurepip"], *steps]
        for step in steps:
            done = run_hidden(step + ([PACKAGES[p] for p in lacking] if "install" in step else []),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800)
            if done.returncode:
                break
        importlib.invalidate_caches()
        if done.returncode:
            return {"ok": False, "error": done.stdout.decode("utf-8", "replace")[-600:]}
    try:
        fetch(which, say)
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return {"ok": True, **status(which)}


def main(argv: Optional[list[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["install"]:
        done = install(args[1] if len(args) > 1 else DEFAULT, print)
        if not done["ok"]:
            print(done["error"])
            return 1
    state = status()
    print(json.dumps(state, indent=1))
    if state["installed"]:
        started = time.perf_counter()
        model = load()
        loaded = time.perf_counter()
        near = model.encode(["el recibo de la luz", "factura de electricidad", "receta de lentejas"])
        print(f"{loaded - started:.2f} s to load, {(time.perf_counter() - loaded) * 1000:.0f} ms for three texts, "
              f"{near[0] @ near[1]:.2f} against {near[0] @ near[2]:.2f}")
    return 0


__all__ = ["DEFAULT", "MODELS", "Encoder", "fetch", "folder_of", "home", "install", "installed", "load", "missing_packages", "products", "status", "unload"]

if __name__ == "__main__":
    sys.exit(main())
