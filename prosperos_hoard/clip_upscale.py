"""A clip made bigger and sharper: every frame goes through the upscale model
(Real-ESRGAN, ComfyUI core nodes) and is mixed with a plain enlargement of
itself, so skin, wood and grain keep their texture instead of turning to
plastic. The clip is sent in pieces that fit in memory and joined again at
its own frame rate, with its own sound."""

from __future__ import annotations

import io
import subprocess
import time
from typing import Any

import numpy as np
from PIL import Image

from . import comfy_driver, engine
from .store import new_id, now_iso

TEMPLATE = "esrgan_upscale_video"
HEIGHTS = (720, 1080, 1440, 2160)       # the short side of the result
MAX_SECONDS = 60
PIECE_BYTES = 4_000_000_000             # the model's 4x frames of one piece, as floats


def target_size(width: int, height: int, short: int = 1080) -> tuple[int, int]:
    """The clip's shape with its short side at `short`, in even pixels. A side
    a few pixels off a video size (704, 1088...) lands on it."""
    if isinstance(short, bool) or short not in HEIGHTS:
        raise engine.EngineError("bad_parameter", f"height is one of {', '.join(map(str, HEIGHTS))}")
    k = short / min(width, height)
    if k <= 1:
        raise engine.EngineError("already_big", f"the clip is already {width}x{height}")
    long = max(width, height) * k
    full = short * 16 / 9
    long = full if abs(long - full) < full * .03 else long
    long = int(round(long / 2) * 2)
    return (long, short) if width >= height else (short, long)


def check(store: Any, asset_id: str, short: int = 1080) -> tuple[dict[str, Any], tuple[int, int], tuple[int, int]]:
    """The clip, its size and the size it will have."""
    clip = store.get_asset(asset_id)
    if clip["kind"] != "video":
        raise engine.EngineError("not_video", "only a clip can be enlarged this way; for a picture use studio_edit_image with operation upscale")
    if float(clip.get("duration_s") or 0) > MAX_SECONDS:
        raise engine.EngineError("clip_too_long", f"a clip of up to {MAX_SECONDS} s: enlarge the shots before joining them")
    size = clip.get("width"), clip.get("height")
    if not all(size):                    # an old import without its size written down
        size = engine._probe_video_size(store.data_dir / clip["file_path"])
    if not all(size):
        raise engine.EngineError("upscale_failed", "the clip cannot be read")
    size = int(size[0]), int(size[1])
    return clip, size, target_size(*size, short)


def pick_model(backend: Any, wanted: Any = None) -> str:
    """The file asked for; else the small model when it is installed; else the one pictures use."""
    if not wanted:
        info = engine._object_info(backend) or {}
        there = comfy_driver.combo_choices(info, "UpscaleModelLoader", "model_name") if "UpscaleModelLoader" in info else []
        wanted = next((x for x in there if x.replace("\\", "/").rsplit("/", 1)[-1] == engine.UPSCALE_CLIP), engine.UPSCALE_MODEL_DEFAULT)
    return engine.require_model_file(backend, "upscale", str(wanted))


def run(store: Any, backend: Any, job: dict[str, Any], progress) -> dict[str, Any]:
    p = job["params"]
    clip, (w, h), (W, H) = check(store, p["asset_id"], int(p.get("height") or 1080))
    exe = engine.ffmpeg_path()
    if not exe:
        raise engine.EngineError("no_ffmpeg", "ffmpeg is needed to enlarge a clip")
    started = time.monotonic()
    src = store.data_dir / clip["file_path"]
    fps = engine._video_fps(exe, src)
    workflow, spec = comfy_driver.load_template(TEMPLATE, store.data_dir)
    progress(0.02, "checking free VRAM")
    engine.check_vram_or_wait(backend, spec)
    model = pick_model(backend, p.get("model"))
    values = {**(spec.get("defaults") or {}), "upscale_model": model, "width": W, "height": H, "plain_width": W, "plain_height": H}
    frames = engine._read_frames(exe, src, w, h, fps)
    if not len(frames):
        raise engine.EngineError("upscale_failed", "the clip has no readable frames")
    piece = max(4, int(PIECE_BYTES // (w * h * 16 * 3 * 4)))
    asset_id = new_id("a")
    dest = store.path_for_asset_file(asset_id, ".mp4")
    node, _, inp = spec["source_video_node"].partition(".")
    cmd = [exe, "-y", "-nostdin", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", f"{fps:g}", "-i", "pipe:0",
           "-i", str(src), "-map", "0:v", "-map", "1:a?", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264",
           "-preset", "medium", "-crf", "14", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", str(dest)]
    sink = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for a in range(0, len(frames), piece):
            if hasattr(progress, "check_cancel"):
                progress.check_cancel()
            part = frames[a:a + piece]
            progress(0.05 + 0.9 * a / len(frames), f"enlarging {a + 1}-{a + len(part)} of {len(frames)} frames")
            wf = comfy_driver.apply_params(workflow, spec, values)
            name = f"prospero_{asset_id}_{a:05d}.mp4"
            wf[node]["inputs"][inp] = name
            outputs = engine._run_comfy_workflow(backend, wf, [(engine._encode_frames(store, exe, part, fps, "upscale_failed"), name)], progress,
                                                 timeout_s=engine.comfy_timeout_s("video"), output_node=spec["output_node"])
            if len(outputs) < len(part):
                raise engine.EngineError("upscale_failed", f"ComfyUI returned {len(outputs)} of {len(part)} frames")
            for out in outputs[:len(part)]:
                with Image.open(io.BytesIO(engine._download_output(backend, out))) as im:
                    im = im.convert("RGB")
                    sink.stdin.write(np.asarray(im if im.size == (W, H) else im.resize((W, H), Image.LANCZOS)).tobytes())
        sink.stdin.close()
        error = sink.stderr.read().decode("utf-8", "replace")
        if sink.wait() != 0:
            raise engine.EngineError("upscale_failed", f"could not write the enlarged clip: {error[-300:]}")
    except BaseException:
        sink.kill()
        sink.wait()
        dest.unlink(missing_ok=True)
        raise
    progress(0.97, "saving")
    recipe = {"operation": "clip_upscale", "backend": "comfyui", "template": TEMPLATE, "template_hash": comfy_driver.template_hash(workflow, spec),
              "params": {**values, "fps": fps}, "upscale_of": clip["id"], "derived_from": clip["id"], "input_asset_ids": [clip["id"]],
              "prompt": (clip.get("recipe") or {}).get("prompt"), "elapsed_s": round(time.monotonic() - started, 2), "job_id": job.get("id"),
              "created_at": now_iso()}
    made = store.create_asset(project_id=clip["project_id"], kind="video", file_path=engine._rel(store, dest), mime="video/mp4", width=W, height=H,
                              duration_s=engine.audio_mod.probe_duration_s(dest), thumb_path=engine._video_thumbnail(dest, store.path_for_thumb(asset_id)),
                              source="generated", recipe=recipe, asset_id=asset_id, name=f"{(clip.get('name') or clip['id'])[:60]} {min(W, H)}p")
    return {"asset_ids": [made["id"]], "asset_id": made["id"], "width": W, "height": H, "elapsed_s": recipe["elapsed_s"]}
