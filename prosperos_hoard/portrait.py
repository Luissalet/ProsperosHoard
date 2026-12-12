"""Optional local audio-driven portrait. Paths come only from the installation."""
from pathlib import Path
import json
import math
import os
import secrets
import tempfile
import time

from . import engine, gpu_lease, procutil
from .backend import ffmpeg_path
from .hoard_link.proc import kill_tree

TEMPLATE = "flashhead_lite"
LABEL = "FlashHead Lite · 512 × 512"
VRAM_MB = 8192
WORKER = Path(__file__).resolve().parents[1] / "scripts" / "portrait" / "render.py"


def installation(data_dir):
    try:
        config = json.loads((Path(data_dir) / "portrait.json").read_text(encoding="utf-8-sig"))
        python, runtime, models = (Path(config[k]) for k in ("python", "runtime", "models"))
        base = models / "SoulX-FlashHead-1_3B"
        files = [python, WORKER, runtime / "upstream/flash_head/inference.py",
                 runtime / "upstream/flash_head/configs/infer_params.yaml",
                 models / "wav2vec2-base-960h/model.safetensors", models / "wav2vec2-base-960h/config.json"]
        for part in ("Model_Lite", "VAE_LTX"):
            files.extend([base / part / "diffusion_pytorch_model.safetensors", base / part / "config.json"])
        if all(p.is_absolute() and p.is_file() and p.stat().st_size for p in files):
            return python, runtime, models
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return None


def require(data_dir):
    paths = installation(data_dir)
    if not paths:
        raise engine.EngineError("portrait_missing", "Set up FlashHead Lite (portrait.json) / Falta configurar FlashHead Lite")
    return paths


def params(store, project, body):
    for asset_id, kind in ((body.reference_asset_id, "image"), (body.audio_asset_id, "audio")):
        if not asset_id:
            raise engine.EngineError("portrait_input", "Connect a portrait and audio / Conecta retrato y audio")
        asset = store.get_asset(asset_id)
        if asset["kind"] != kind or asset["project_id"] != project:
            raise engine.EngineError("portrait_input", "Use an image and audio from this project")
    start = body.audio_start_s if body.audio_start_s is not None else 0
    seconds = body.audio_seconds if body.audio_seconds is not None else 4.8
    if not math.isfinite(start) or start < 0 or not 1 <= seconds <= 90 or body.count != 1:
        raise engine.EngineError("portrait_range", "Choose one portrait and 1–90 s of audio")
    if body.seed is not None and not 0 <= body.seed < 2**32:
        raise engine.EngineError("portrait_seed", "Use a seed between 0 and 4294967295")
    require(store.data_dir)
    return dict(template=TEMPLATE, reference_asset_id=body.reference_asset_id, audio_asset_id=body.audio_asset_id,
                audio_start_s=start, audio_seconds=seconds, seed=body.seed if body.seed is not None else secrets.randbits(32))


def _worker(args, folder, lease, progress):
    env = dict(os.environ, CUDA_DEVICE_ORDER="PCI_BUS_ID")
    if lease is not None and lease.gpu is not None:
        query = procutil.run(["nvidia-smi", "-i", str(lease.gpu), "--query-gpu=uuid", "--format=csv,noheader"],
                             text=True, timeout=15, check=True)
        env["CUDA_VISIBLE_DEVICES"] = query.stdout.strip()
    log = folder / "render.log"
    with log.open("wb") as stream:
        process = procutil.popen([str(a) for a in args], cwd=folder, env=env, stdout=stream, stderr=procutil.subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 1800
            last = 0
            while process.poll() is None:
                progress.check_cancel()
                if time.monotonic() > deadline:
                    raise engine.EngineError("portrait_timeout", "Portrait generation exceeded 30 minutes")
                if lease is not None and lease.state == "lost":
                    raise engine.EngineError("portrait_lease", "The GPU reservation expired")
                if time.monotonic() - last >= 2:
                    last = time.monotonic()
                    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
                    counts = next((x.split() for x in reversed(lines) if x.startswith("frames ")), None)
                    if counts and len(counts) == 3:
                        progress(0.1 + 0.8 * int(counts[1]) / int(counts[2]), " ".join(counts))
                time.sleep(0.3)
        finally:
            if process.poll() is None:
                kill_tree(process)
                process.wait(timeout=15)
    if process.returncode:
        last_line = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        detail = last_line[-1][:300] if last_line else str(process.returncode)
        raise engine.EngineError("portrait_failed", f"FlashHead Lite: {detail}")


def render(store, job, progress, resolve, on_gpu):
    p = job["params"]
    python, runtime, models = require(store.data_dir)
    image, sound = [resolve(store, store.get_asset(p[k])["file_path"]) for k in ("reference_asset_id", "audio_asset_id")]
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        raise engine.EngineError("ffmpeg_missing", "FlashHead Lite requires ffmpeg")
    progress(0.02, "Audio")
    with tempfile.TemporaryDirectory(prefix="portrait-") as tmp:
        folder = Path(tmp)
        pcm = folder / "line.pcm"
        audio_format = ["-f", "s16le", "-ar", "16000", "-ac", "1"]
        procutil.run([ffmpeg, "-v", "error", "-ss", str(p["audio_start_s"]), "-i", str(sound),
                      "-t", str(p["audio_seconds"]), "-vn", *audio_format, str(pcm)], timeout=120, check=True)
        duration = pcm.stat().st_size / 32000
        if duration < 1:
            raise engine.EngineError("portrait_empty", "Select at least one second of audio / Selecciona al menos un segundo de audio")
        progress(0.08, LABEL)
        with gpu_lease.hold(job, lambda: {TEMPLATE: VRAM_MB}, on_gpu=on_gpu) as held:
            if gpu_lease.enabled() and (held is None or held.gpu is None or held.state in ("local", "lost")):
                raise engine.EngineError("portrait_gpu", "No graphics card was assigned")
            _worker([python, "-u", WORKER, runtime, models, image, pcm, folder, p["seed"]], folder, held, progress)
        progress(0.93, "MP4")
        video = folder / "portrait.mp4"
        procutil.run([ffmpeg, "-v", "error", "-i", str(folder / "silent.mp4"), *audio_format, "-i", str(pcm),
                      "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart",
                      str(video)], timeout=120, check=True)
        progress.check_cancel()
        recipe = dict(p, audio_seconds=duration, fps=25, input_asset_ids=[p["reference_asset_id"], p["audio_asset_id"]])
        asset = engine.import_asset(store, job["project_id"], video, recipe=recipe, source="generated")
    return {"asset_ids": [asset["id"]], "duration_s": duration, "template": TEMPLATE}
