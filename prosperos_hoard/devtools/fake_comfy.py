"""A fake ComfyUI server for the cloud demo and for tests.

Speaks the small subset of the real ComfyUI HTTP API that
`prosperos_hoard.comfy_driver` and `hoard_link.ComfyClient` use:
`/system_stats`, `/object_info[/{node}]`, `/upload/image`, `/prompt`,
`/history[/{id}]`, `/view`, `/free`, `/interrupt`. Instead of running any
model it "renders" a small deterministic procedural image, a short
procedural animated WEBP for SVD and Wan, or a short synthesised song with
a real beat for ACE-Step, from the prompt/tags/lyrics + seed, with Pillow
and numpy. Same seed + same prompt -> byte-identical output, which is what
the lineage-reproduces-the-same-asset test relies on.

`/object_info` is a real ComfyUI 0.37.0 dump (962 node classes,
`comfy_object_info.json`, taken live from an install with the Flux,
Kontext, Wan and ACE-Step files already on disk), with the model file
names merged in once more so the fixture keeps working if a future dump
is taken on a machine without them -- the built-in templates validate and
queue against this fake exactly as they would against the real thing.
"""

from __future__ import annotations

import json
import random
import re
import threading
import time
import uuid
import wave
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, ImageDraw, ImageFont

from ..workflows.convert import validate_values

CHECKPOINTS_SDXL = ["sd_xl_base_1.0.safetensors"]
CHECKPOINTS_SD15 = ["v1-5-pruned-emaonly-fp16.safetensors"]
CHECKPOINTS_SVD = ["svd_xt.safetensors"]
CHECKPOINTS_FLUX = ["flux1-schnell-fp8.safetensors"]
CHECKPOINTS_ACE = ["ace_step_1.5_turbo_aio.safetensors"]
UNET_FILES = ["flux1-dev-kontext_fp8_scaled.safetensors", "wan2.2_ti2v_5B_fp16.safetensors",
              "qwen_image_2.1_int8_convrot.safetensors"]
CLIP_FILES = ["umt5_xxl_fp8_e4m3fn_scaled.safetensors", "qwen3vl_8b_int8_convrot.safetensors"]
DUAL_CLIP_FILES = ["clip_l.safetensors", "t5xxl_fp8_e4m3fn_scaled.safetensors"]
VAE_FILES = ["ae.safetensors", "wan2.2_vae.safetensors", "qwen_image_2.1_vae_bf16.safetensors"]
MODEL_PATCH_FILES = ["qwen_image_2.1_fun_controlnet_union_int8_convrot.safetensors"]
QWEN_UNET_NAME = UNET_FILES[-1]
QWEN_CLIP_NAME = CLIP_FILES[-1]
QWEN_VAE_NAME = VAE_FILES[-1]
UPSCALE_MODEL_FILES = ["RealESRGAN_x4plus.safetensors", "2x_Text2HD_v.1-RealPLKSR.pth", "4xNomosWebPhoto_RealPLKSR.safetensors"]
BG_REMOVAL_FILES = ["birefnet.safetensors"]

_REAL_OBJECT_INFO_PATH = Path(__file__).parent / "comfy_object_info.json"
_real_object_info_cache: Optional[dict[str, Any]] = None


def _set_choices(object_info: dict[str, Any], class_type: str, input_name: str, choices: list[str]) -> None:
    node = object_info.get(class_type)
    if node is None:
        return
    spec = node.get("input", {})
    for bucket in ("required", "optional"):
        entry = (spec.get(bucket) or {}).get(input_name)
        if entry is not None:
            if entry[0] == "COMBO" and len(entry) > 1 and isinstance(entry[1], dict):
                # the newer schema: ["COMBO", {"options": [...]}]
                existing = entry[1].get("options") or []
                entry[1]["options"] = existing + [c for c in choices if c not in existing]
                continue
            existing = entry[0] if isinstance(entry[0], list) else []
            merged = existing + [c for c in choices if c not in existing]
            entry[0] = merged


def _replace_choices(node_info: dict[str, Any], input_name: str, choices: list[str]) -> None:
    """Set (not merge) the options of a combo input of one node's info, in
    either schema; used for the model lists a test installs or removes."""
    for bucket in ("required", "optional"):
        entry = (node_info.get("input", {}).get(bucket) or {}).get(input_name)
        if entry is None:
            continue
        if entry[0] == "COMBO" and len(entry) > 1 and isinstance(entry[1], dict):
            entry[1]["options"] = list(choices)
        else:
            entry[0] = list(choices)


def real_object_info() -> dict[str, Any]:
    """A real ComfyUI 0.37.0 `/object_info` dump (962 node classes) plus the
    MOSS-Image text-encoder mode of a 0.49.1 server,
    with the checkpoint/model files of the production example
    merged in (a no-op for the Flux/Wan/ACE files this dump already lists;
    the Qwen-Image 2.1 int8 files are added here since this particular dump
    predates that download - see docs/ARCHITECTURE.md "Models"). Loaded and patched once (module-level cache, ~1.7 MB): every
    caller in this process only ever reads it, so it is returned by
    reference rather than re-parsed or deep-copied per request."""
    global _real_object_info_cache
    if _real_object_info_cache is None:
        data = json.loads(_REAL_OBJECT_INFO_PATH.read_text(encoding="utf-8"))
        _set_choices(data, "CheckpointLoaderSimple", "ckpt_name",
                     CHECKPOINTS_SDXL + CHECKPOINTS_SD15 + CHECKPOINTS_FLUX + CHECKPOINTS_ACE)
        _set_choices(data, "ImageOnlyCheckpointLoader", "ckpt_name", CHECKPOINTS_SVD)
        _set_choices(data, "UNETLoader", "unet_name", UNET_FILES)
        _set_choices(data, "CLIPLoader", "clip_name", CLIP_FILES)
        _set_choices(data, "DualCLIPLoader", "clip_name1", DUAL_CLIP_FILES)
        _set_choices(data, "DualCLIPLoader", "clip_name2", DUAL_CLIP_FILES)
        _set_choices(data, "VAELoader", "vae_name", VAE_FILES)
        _set_choices(data, "ModelPatchLoader", "name", MODEL_PATCH_FILES)
        _set_choices(data, "UpscaleModelLoader", "model_name", UPSCALE_MODEL_FILES)
        _set_choices(data, "LoadBackgroundRemovalModel", "bg_removal_name", BG_REMOVAL_FILES)
        _real_object_info_cache = data
    return _real_object_info_cache

# the motion models (Wan 2.2 14B i2v + lightx2v, Wan Animate 2): not in the
# default fake so the production tests keep exercising the 5B clip route;
# `with_motion_models` adds them for the tests about those templates
MOTION_FILES = {
    ("UNETLoader", "unet_name"): ["wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors",
                                  "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",
                                  "wan_animate_2_distill_int8_convrot.safetensors",
                                  "wan2.2_s2v_14B_fp8_scaled.safetensors",
                                  "Wan2_1-I2V-14B-480p_fp8_e4m3fn_scaled_KJ.safetensors",
                                  "wan2.1_vace_1.3B_fp16.safetensors",
                                  "wan2.2_fun_vace_high_noise_14B_fp8_scaled.safetensors",
                                  "wan2.2_fun_vace_low_noise_14B_fp8_scaled.safetensors",
                                  "wan2.1_bernini_1.3B_fp16.safetensors",
                                  "wan2.2_bernini_r_high_noise_fp8_scaled.safetensors",
                                  "wan2.2_bernini_r_low_noise_fp8_scaled.safetensors"],
    ("AudioEncoderLoader", "audio_encoder_name"): ["wav2vec2_large_english_fp16.safetensors",
                                                   "wav2vec2-chinese-base_fp16.safetensors"],
    ("VAELoader", "vae_name"): ["wan_2.1_vae.safetensors", "Wan2_1_VAE_bf16.safetensors"],
    ("CLIPVisionLoader", "clip_name"): ["clip_vision_h.safetensors"],
    ("ModelPatchLoader", "name"): ["wan2.1_infiniteTalk_single_fp16.safetensors"],
    ("CheckpointLoaderSimple", "ckpt_name"): ["sdpose_wholebody_fp16.safetensors",
                                              "ltx-2.3-22b-distilled-fp8.safetensors"],
    ("LTXVAudioVAELoader", "ckpt_name"): ["ltx-2.3-22b-distilled-fp8.safetensors"],
    ("LTXAVTextEncoderLoader", "ckpt_name"): ["ltx-2.3-22b-distilled-fp8.safetensors"],
    ("LTXAVTextEncoderLoader", "text_encoder"): ["gemma_3_12B_it_fp4_mixed.safetensors"],
    ("LatentUpscaleModelLoader", "model_name"): ["ltx-2.3-spatial-upscaler-x2-1.1.safetensors"],
    ("LoadDA3Model", "model_name"): ["depth_anything_3_mono_large.safetensors"],
    ("LoraLoaderModelOnly", "lora_name"): ["wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors",
                                           "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors",
                                           "wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors",
                                           "wan2.2_t2v_lightx2v_4steps_lora_v1.1_low_noise.safetensors",
                                           "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
                                           "lightx2v_T2V_14B_cfg_step_distill_v2_lora_rank64_bf16.safetensors",
                                           "ltx-2.3-22b-ic-lora-union-control-ref0.5.safetensors"],
}


def with_motion_models(info: dict[str, Any]) -> dict[str, Any]:
    """A copy of an object_info with the motion model files listed too."""
    out = json.loads(json.dumps(info))
    for (cls, inp), files in MOTION_FILES.items():
        _set_choices(out, cls, inp, files)
    return out


# Independent of the workflow JSON so misspelled filenames still fail validation.
KREA_FILES = {
    ("UNETLoader", "unet_name"): "krea2_turbo_int8_convrot.safetensors",
    ("CLIPLoader", "clip_name"): "qwen3vl_4b_bf16.safetensors",
    ("VAELoader", "vae_name"): "qwen_image_vae.safetensors",
}


# MOSS-Image and the Qwen-Image 2.1 Turbo checkpoint, optional like Krea 2
STILL_FILES = {
    ("UNETLoader", "unet_name"): ["moss_image_sft_int8_convrot.safetensors", "qwen_image_2.1_turbo_int8_convrot.safetensors"],
    ("CLIPLoader", "clip_name"): ["qwen3.5_9b_w4a8_gptq.safetensors"],
    ("VAELoader", "vae_name"): ["flux2-vae_small.safetensors"],
    ("LoraLoaderModelOnly", "lora_name"): ["moss_image_sft_8steps_dmd_lora.safetensors"],
}


# FLUX.2 klein 4B, optional too
KLEIN_FILES = {
    ("UNETLoader", "unet_name"): ["flux-2-klein-4b.safetensors"],
    ("CLIPLoader", "clip_name"): ["qwen_3_4b.safetensors"],
    ("VAELoader", "vae_name"): ["flux2-vae.safetensors"],
}


def with_klein(info: dict[str, Any]) -> dict[str, Any]:
    """A copy of an object_info with the FLUX.2 klein files listed too."""
    out = json.loads(json.dumps(info))
    for (cls, inp), files in KLEIN_FILES.items():
        _set_choices(out, cls, inp, files)
    return out


def with_still_models(info: dict[str, Any]) -> dict[str, Any]:
    """A copy of an object_info with the MOSS-Image and Qwen Turbo files listed too."""
    out = json.loads(json.dumps(info))
    for (cls, inp), files in STILL_FILES.items():
        _set_choices(out, cls, inp, files)
    return out


def with_builtin_models(info: dict[str, Any]) -> dict[str, Any]:
    """Include optional model files on a copy, preserving the server's nodes and modes."""
    out = with_klein(with_still_models(with_motion_models(info)))
    for (cls, inp), filename in KREA_FILES.items():
        _set_choices(out, cls, inp, [filename])
    return out


_PALETTE = [
    (255, 77, 141), (245, 194, 107), (108, 92, 231), (0, 184, 148),
    (9, 132, 227), (253, 121, 168), (225, 112, 85), (39, 60, 117),
]

# colour words in a prompt steer the fake picture, so "icy blue twin-tails"
# and "bright red bob" look different in the demo
_COLOUR_WORDS = {
    "platinum": (232, 228, 240), "silver": (200, 204, 216), "white": (240, 240, 245), "blonde": (240, 214, 150),
    "gold": (245, 194, 107), "golden": (245, 194, 107), "yellow": (250, 220, 90), "orange": (255, 150, 60),
    "red": (235, 64, 72), "crimson": (190, 30, 60), "auburn": (165, 72, 42), "copper": (190, 110, 60),
    "pink": (255, 120, 180), "rose": (255, 77, 141), "magenta": (220, 60, 200), "purple": (140, 80, 220),
    "violet": (150, 100, 240), "lavender": (190, 160, 240), "pastel": (240, 190, 230), "blue": (80, 150, 255),
    "icy": (150, 215, 255), "cyan": (60, 220, 240), "teal": (0, 170, 160), "green": (60, 200, 120),
    "black": (30, 26, 36), "dark": (40, 30, 56), "neon": (255, 60, 170), "sunset": (255, 120, 90),
    "night": (30, 30, 80), "dusk": (120, 70, 140), "storm": (70, 80, 120),
}
_PERSON_WORDS = ("idol", "portrait", "girl", "woman", "man", "boy", "person", "singer", "dancer", "rapper",
                 "member", "vocalist", "leader", "face", "headshot", "maknae", "figure")


_GARMENT = r"(?:dress|gown|coat|cloak|cape|jacket|shirt|robe|vestido|abrigo|capa|chaqueta|camisa|t[uú]nica)"
_ES_COLOURS = {"rojo": "red", "roja": "red", "azul": "blue", "verde": "green", "negro": "black", "negra": "black", "blanco": "white", "blanca": "white",
               "amarillo": "yellow", "amarilla": "yellow", "morado": "purple", "naranja": "orange", "rosa": "pink", "gris": "silver"}


def _garment_colour(prompt: str) -> Optional[tuple[int, int, int]]:
    """The colour a prompt gives to what a person wears ("red dress", "vestido rojo"), the last one said."""
    low, found = prompt.lower(), []
    for m in [*re.finditer(rf"\b(\w+)\s+(?={_GARMENT}\b)", low), *re.finditer(rf"\b{_GARMENT}\s+(\w+)", low)]:
        word = _ES_COLOURS.get(m.group(1), m.group(1))
        if word in _COLOUR_WORDS:
            found.append((m.start(), _COLOUR_WORDS[word]))
    return max(found)[1] if found else None


def _prompt_colours(prompt: str, rng: "random.Random") -> list[tuple[int, int, int]]:
    words = [w.strip(",.;:!?()").lower() for w in prompt.split()]
    found = [_COLOUR_WORDS[w] for w in words if w in _COLOUR_WORDS]
    base = [_PALETTE[rng.randrange(len(_PALETTE))] for _ in range(3)]
    return (found + base)[:4] if found else base


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def render_fake_image(seed: int, prompt_text: str, width: int = 512, height: int = 512, frame: int = 0,
                      reference: Optional[Image.Image] = None, denoise: float = 1.0) -> Image.Image:
    """Pure, deterministic: same args -> byte-identical pixels. A stage-lit
    procedural scene (gradient, bokeh, light beams, a silhouette when the
    prompt describes a person) in colours taken from the prompt, with a
    small "demo backend" label so nobody mistakes it for a model's output."""
    import numpy as np
    from PIL import ImageFilter

    rng = random.Random(seed)
    colours = _prompt_colours(prompt_text, rng)
    top, bottom = _mix(colours[0], (12, 8, 20), 0.55), _mix(colours[1 % len(colours)], (8, 6, 14), 0.75)
    t = np.linspace(0.0, 1.0, height)[:, None, None]
    grad = (np.array(top)[None, None, :] * (1 - t) + np.array(bottom)[None, None, :] * t)
    arr = np.repeat(grad, width, axis=1).astype(np.uint8)
    img = Image.fromarray(arr, "RGB").convert("RGBA")

    # light beams from the top
    beams = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    bd = ImageDraw.Draw(beams)
    for _ in range(3):
        cx = rng.uniform(0.1, 0.9) * width
        spread = rng.uniform(0.12, 0.3) * width
        col = colours[rng.randrange(len(colours))]
        bd.polygon([(cx - 6, 0), (cx + 6, 0), (cx + spread, height), (cx - spread, height)], fill=col + (38,))
    img.alpha_composite(beams.filter(ImageFilter.GaussianBlur(max(2, width // 60))))

    # bokeh (drifts with the frame index for animations)
    bokeh = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    kd = ImageDraw.Draw(bokeh)
    for _ in range(26):
        x = rng.uniform(0, 1) * width + frame * rng.uniform(-6, 6)
        y = rng.uniform(0, 0.75) * height + frame * rng.uniform(-3, 3)
        r = rng.uniform(0.01, 0.06) * min(width, height)
        col = colours[rng.randrange(len(colours))]
        kd.ellipse([x - r, y - r, x + r, y + r], fill=_mix(col, (255, 255, 255), 0.35) + (int(rng.uniform(40, 110)),))
    img.alpha_composite(bokeh.filter(ImageFilter.GaussianBlur(max(1, width // 180))))

    low = prompt_text.lower()
    if any(w in low for w in _PERSON_WORDS) and "cover" not in low:
        fig = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        fd = ImageDraw.Draw(fig)
        unit = min(width, height)
        cx = width * (0.5 + rng.uniform(-0.1, 0.1)) + frame * 1.5
        cy = height * 0.40
        hw, hh = unit * 0.085, unit * 0.108  # head half-width / half-height
        hair = colours[0] + (255,)
        worn = _garment_colour(prompt_text)
        body = (worn or (18, 13, 26)) + (255,)
        long_hair = rng.random() < 0.6
        # hair mass behind the head (long hair falls to the shoulders)
        if long_hair:
            fd.rounded_rectangle([cx - hw * 1.45, cy - hh * 1.1, cx + hw * 1.45, cy + hh * 2.1], radius=int(hw * 1.2), fill=hair)
        # shoulders and neck
        fd.rounded_rectangle([cx - unit * 0.24, cy + hh * 1.65, cx + unit * 0.24, height + unit * 0.2],
                             radius=int(unit * 0.11), fill=body)
        fd.rectangle([cx - hw * 0.45, cy + hh * 0.6, cx + hw * 0.45, cy + hh * 1.9], fill=body)
        # head, then the hair cap and fringe over it
        fd.ellipse([cx - hw, cy - hh, cx + hw, cy + hh], fill=body)
        fd.chord([cx - hw * 1.18, cy - hh * 1.25, cx + hw * 1.18, cy + hh * 0.55], 180, 360, fill=hair)
        fd.chord([cx - hw * 1.05, cy - hh * 0.95, cx + hw * 0.55, cy - hh * 0.05], 150, 330, fill=hair)
        rim = fig.filter(ImageFilter.GaussianBlur(max(2, width // 80)))
        glow = Image.new("RGBA", (width, height), _mix(colours[-1], (255, 255, 255), 0.55) + (0,))
        glow.putalpha(rim.split()[3].point(lambda a: int(a * 0.6)))
        img.alpha_composite(glow)
        img.alpha_composite(fig)
    else:
        # abstract key visual: concentric light rings and a horizon glow
        shapes = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shapes)
        cx, cy = width * rng.uniform(0.35, 0.65), height * rng.uniform(0.35, 0.55)
        for k in range(5):
            r = min(width, height) * (0.12 + 0.09 * k)
            col = colours[k % len(colours)]
            sd.ellipse([cx - r, cy - r, cx + r, cy + r], outline=_mix(col, (255, 255, 255), 0.3) + (150 - k * 22,),
                       width=max(2, width // 160))
        sd.rectangle([0, int(height * 0.72), width, height], fill=_mix(colours[0], (0, 0, 0), 0.6) + (120,))
        img.alpha_composite(shapes.filter(ImageFilter.GaussianBlur(1)))

    out = img.convert("RGB")
    if reference is not None and denoise < 0.999:
        ref = reference.convert("RGB").resize((width, height))
        out = Image.blend(ref, out, max(0.0, min(1.0, float(denoise))))
    draw = ImageDraw.Draw(out)
    label = f"demo backend  seed {seed}  {prompt_text[:48]}"
    font = ImageFont.load_default()
    draw.rectangle([0, height - 16, width, height], fill=(0, 0, 0))
    draw.text((6, height - 14), label, fill=(200, 200, 200), font=font)
    return out


def render_fake_frames(seed: int, prompt_text: str, width: int, height: int, frames: int,
                       reference: Optional[Image.Image] = None) -> list[Image.Image]:
    return [render_fake_image(seed, prompt_text, width, height, frame=i, reference=reference, denoise=0.55) for i in range(frames)]


_NOTE_HZ = {
    "C": 261.63, "C#": 277.18, "DB": 277.18, "D": 293.66, "D#": 311.13, "EB": 311.13,
    "E": 329.63, "F": 349.23, "F#": 369.99, "GB": 369.99, "G": 392.00, "G#": 415.30,
    "AB": 415.30, "A": 440.00, "A#": 466.16, "BB": 466.16, "B": 493.88,
}


def _key_root_hz(key: str) -> float:
    letter = (key or "C").split()[0].strip().upper()
    return _NOTE_HZ.get(letter, 220.0) / 2  # a bass-register root, one octave down


def render_fake_song(seed: int, tags: str, lyrics: str, bpm: float, duration_s: float,
                     key: str = "C major", sr: int = 32000) -> bytes:
    """A deterministic synthesised track with a real, analysable rhythm: a
    kick on every beat and a filtered-noise snare on the off-beats (so a
    "half-time 140 bpm" brief reads back as such), a sustained bass/pad
    tone at the key's root, and a sparse melodic line derived from the
    lyrics' line lengths. Not music - a fixture with a real tempo and
    downbeat structure, so the app's own beat tracker
    (`studio_analyze_audio`) recovers the same BPM. Returns 16-bit mono
    WAV bytes; same seed/tags/lyrics/bpm/duration/key -> byte-identical.
    """
    import io

    import numpy as np

    rng = random.Random(seed)
    bpm = max(40.0, float(bpm or 120))
    duration_s = max(1.0, float(duration_s or 30))
    n = int(sr * duration_s)
    audio = np.zeros(n, dtype=np.float64)
    beat_s = 60.0 / bpm
    root_hz = _key_root_hz(key)

    detune = 1.0 + ((sum(map(ord, tags[:32])) % 7) - 3) * 0.0015
    t = np.arange(n) / sr
    audio += 0.10 * np.sin(2 * np.pi * root_hz * detune * t) + 0.05 * np.sin(2 * np.pi * root_hz * 2 * detune * t)

    beat_i = 0
    pos_s = 0.0
    while pos_s < duration_s:
        i0 = int(pos_s * sr)
        if beat_i % 2 == 0:
            dur = min(0.18, duration_s - pos_s)
            k = np.arange(int(sr * dur))
            env = np.exp(-k / (sr * 0.045))
            freq = 90.0 * np.exp(-k / (sr * 0.02)) + 45.0
            audio[i0:i0 + len(k)] += 0.85 * env * np.sin(2 * np.pi * np.cumsum(freq) / sr)
        else:
            dur = min(0.12, duration_s - pos_s)
            k = np.arange(int(sr * dur))
            env = np.exp(-k / (sr * 0.035))
            noise = np.array([rng.uniform(-1.0, 1.0) for _ in k])
            audio[i0:i0 + len(k)] += 0.5 * env * noise
        pos_s += beat_s
        beat_i += 1

    lines = [ln for ln in (lyrics or "").splitlines() if ln.strip() and not ln.strip().startswith("[")]
    for i, line in enumerate(lines[:24]):
        note_s = i * beat_s * 2
        if note_s >= duration_s:
            break
        step = (len(line) * (i + 1)) % 12
        freq = root_hz * 2 * (2 ** (step / 12))
        dur = min(beat_s * 1.8, duration_s - note_s)
        k = np.arange(max(1, int(sr * dur)))
        env = np.exp(-k / (sr * 0.4))
        i0 = int(note_s * sr)
        audio[i0:i0 + len(k)] += 0.12 * env * np.sin(2 * np.pi * freq * k / sr)

    peak = float(np.max(np.abs(audio))) or 1.0
    pcm = np.clip(audio / peak * 0.9, -1.0, 1.0)
    samples = (pcm * 32767).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sr)
        wav_file.writeframes(samples.tobytes())
    return buf.getvalue()


def _installed_choices(node_info: dict[str, Any], input_name: str) -> list[str]:
    entry = (node_info.get("input", {}).get("required") or {}).get(input_name) or []
    if entry and entry[0] == "COMBO" and len(entry) > 1 and isinstance(entry[1], dict):
        return list(entry[1].get("options") or [])
    return list(entry[0]) if entry and isinstance(entry[0], list) else []


def _first(workflow: dict, class_type: str) -> Optional[dict]:
    for node in workflow.values():
        if node.get("class_type") == class_type:
            return node
    return None


def _all(workflow: dict, class_type: str) -> list[dict]:
    return [n for n in workflow.values() if n.get("class_type") == class_type]


class FakeComfyServer:
    """Owns state; `.app` is the ASGI app, `.run_in_thread()` starts it."""

    def __init__(self, storage_dir: Path):
        self.storage_dir = Path(storage_dir)
        self.output_dir = self.storage_dir / "output"
        self.input_dir = self.storage_dir / "input"
        self.lora_dir = self.storage_dir / "loras"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.input_dir.mkdir(parents=True, exist_ok=True)
        self.history: dict[str, dict[str, Any]] = {}
        self.prompts_seen: list[dict[str, Any]] = []
        self.vram_free_bytes = 20_000_000_000
        self.vram_total_bytes = 24_000_000_000
        self.frees: list[dict] = []  # /free requests received
        # tests: the model files "installed" in ComfyUI/models/upscale_models and models/background_removal
        self.upscale_models: list[str] = list(UPSCALE_MODEL_FILES)
        self.bg_removal_models: list[str] = list(BG_REMOVAL_FILES)
        self.devices_override: Optional[list[dict]] = None  # tests: a custom /system_stats device list
        self.motion_models = False  # tests: list the Wan 14B / Animate / S2V files as installed
        self.still_models = False  # tests: list the MOSS-Image and Qwen Turbo files as installed
        self.klein = False  # tests: list the FLUX.2 klein files as installed
        self.history_delay_s = 0.0  # tests: how long a prompt "renders" before /history shows it
        self._ready_at: dict[str, float] = {}
        self._server = None
        self._thread: Optional[threading.Thread] = None
        self.port: Optional[int] = None
        self.app = self._build_app()

    # ------------------------------------------------------------------
    def _object_info(self, node: Optional[str] = None) -> dict[str, Any]:
        full = with_motion_models(real_object_info()) if self.motion_models else real_object_info()
        if self.still_models:
            full = with_still_models(full)
        if self.klein:
            full = with_klein(full)
        loras = sorted(p.relative_to(self.lora_dir).as_posix() for p in self.lora_dir.rglob("*.safetensors")) \
            if self.lora_dir.is_dir() else []
        if loras and "LoraLoaderModelOnly" in full:
            # the demo trainer drops its LoRAs here, like ComfyUI's models/loras
            node_info = json.loads(json.dumps(full["LoraLoaderModelOnly"]))
            node_info["input"]["required"]["lora_name"][0] = loras
            full = {**full, "LoraLoaderModelOnly": node_info}
        for class_type, input_name, installed in (("UpscaleModelLoader", "model_name", self.upscale_models),
                                                  ("LoadBackgroundRemovalModel", "bg_removal_name", self.bg_removal_models)):
            if class_type in full and installed != _installed_choices(full[class_type], input_name):
                node_info = json.loads(json.dumps(full[class_type]))
                _replace_choices(node_info, input_name, installed)
                full = {**full, class_type: node_info}
        if node:
            if node not in full:
                raise HTTPException(status_code=404, detail=f"unknown node class {node}")
            return {node: full[node]}
        return full

    def _find_reference(self, workflow: dict[str, Any]) -> Optional[Image.Image]:
        load = _first(workflow, "LoadImage")
        if load is None:
            return None
        ref_path = self.input_dir / Path(str(load["inputs"].get("image", ""))).name
        if not ref_path.is_file():
            return None
        with Image.open(ref_path) as im:
            return im.convert("RGB")

    def _reference_alpha(self, workflow: dict[str, Any]) -> Image.Image:
        """The LoadImage file's alpha channel (fully opaque when it has none)."""
        load = _first(workflow, "LoadImage")
        ref_path = self.input_dir / Path(str(load["inputs"].get("image", ""))).name
        with Image.open(ref_path) as im:
            return im.convert("RGBA").getchannel("A")

    def _positive_prompt_text(self, workflow: dict[str, Any], ksampler_inputs: dict[str, Any]) -> str:
        """The CLIPTextEncode the sampler's `positive` links to (works for
        SDXL/SD15/SVD/Flux/Kontext/Wan alike - they all wire a plain
        CLIPTextEncode into KSampler.positive); ACE-Step's own
        TextEncodeAceStepAudio1.5 is read directly by the audio path
        instead, since it carries tags/lyrics, not a "text" field."""
        pos = ksampler_inputs.get("positive")
        if isinstance(pos, list) and pos and pos[0] in workflow:
            node = workflow[pos[0]]
            if node.get("class_type") == "CLIPTextEncode":
                return str(node.get("inputs", {}).get("text", ""))
            if node.get("class_type") == "TextEncodeQwenImage21":
                return str(node.get("inputs", {}).get("prompt", ""))
        texts = _all(workflow, "CLIPTextEncode")
        if texts:
            return str(texts[0]["inputs"].get("text", ""))
        qwen = _all(workflow, "TextEncodeQwenImage21")
        return str(qwen[0]["inputs"].get("prompt", "")) if qwen else ""

    def _process_prompt(self, prompt_id: str, workflow: dict[str, Any]) -> None:
        object_info = self._object_info()
        missing = sorted({n.get("class_type") for n in workflow.values() if n.get("class_type") not in object_info})
        if missing:
            raise HTTPException(status_code=400, detail={"error": f"unknown node types: {missing}"})
        # the real server validates every input before queueing (required
        # inputs incl. dynamic-combo children, combo choices, number ranges);
        # doing the same here makes a template bug fail in the cloud first
        problems = validate_values(workflow, object_info)
        if problems:
            raise HTTPException(status_code=400, detail={"error": "prompt_outputs_failed_validation",
                                                         "node_errors": problems[:20]})
        self.prompts_seen.append(workflow)

        audio_node = _first(workflow, "SaveAudioMP3") or _first(workflow, "SaveAudio")
        anim_node = _first(workflow, "SaveAnimatedWEBP")
        wan_save = _first(workflow, "SaveVideo")
        # SaveImageAdvanced (what the Qwen-Image 2.1 templates use) writes
        # the same {"images": [{"filename", "subfolder", "type"}]} outputs
        # shape as SaveImage - see docs/ARCHITECTURE.md "Models" - so it
        # renders through the exact same path.
        save_node = _first(workflow, "SaveImage") or _first(workflow, "SaveImageAdvanced")

        outputs: dict[str, Any] = {}
        if _first(workflow, "ImageUpscaleWithModel") is not None and _first(workflow, "LoadVideo") is not None:
            node_id = self._render_bigger_clip(prompt_id, workflow, outputs)
        elif _first(workflow, "ImageUpscaleWithModel") is not None and save_node is not None:
            node_id = self._render_upscale(prompt_id, workflow, save_node, outputs)
        elif _first(workflow, "JoinImageWithAlpha") is not None and save_node is not None:
            node_id = self._render_cutout(prompt_id, workflow, save_node, outputs)
        elif audio_node is not None:
            node_id = self._render_audio(prompt_id, workflow, audio_node, outputs)
        elif wan_save is not None:
            node_id = self._render_wan_video(prompt_id, workflow, wan_save, outputs)
        elif anim_node is not None:
            node_id = self._render_svd_video(prompt_id, workflow, anim_node, outputs)
        elif save_node is not None:
            node_id = self._render_image(prompt_id, workflow, save_node, outputs)
        else:
            raise HTTPException(status_code=400, detail={"error": "no recognised output node "
                                "(SaveImage/SaveImageAdvanced/SaveAnimatedWEBP/SaveVideo/SaveAudioMP3/SaveAudio)"})
        assert node_id in outputs

        self.history[prompt_id] = {"prompt": workflow, "outputs": outputs,
                                   "status": {"status_str": "success", "completed": True, "messages": []}}

    # -- one rendering path per output kind ----------------------------
    def _render_image(self, prompt_id: str, workflow: dict[str, Any], save_node: dict, outputs: dict) -> str:
        ksampler = _first(workflow, "KSampler")
        k_inputs = (ksampler or {}).get("inputs", {})
        noise = (_first(workflow, "RandomNoise") or {}).get("inputs", {})  # a custom sampler keeps its seed there
        seed = int(k_inputs.get("seed", noise.get("noise_seed", 0)))
        denoise = float(k_inputs.get("denoise", 1.0))
        prompt_text = self._positive_prompt_text(workflow, k_inputs)
        reference = self._find_reference(workflow)
        empty_latent = (_first(workflow, "EmptyLatentImage") or _first(workflow, "EmptySD3LatentImage")
                        or _first(workflow, "EmptyFlux2LatentImage") or {})
        if reference is not None and not empty_latent:
            width, height = reference.size
        else:
            width = int(empty_latent.get("inputs", {}).get("width", 512))
            height = int(empty_latent.get("inputs", {}).get("height", 512))
        upscale = _first(workflow, "LatentUpscale")
        if upscale is not None:
            width = int(upscale["inputs"].get("width", width))
            height = int(upscale["inputs"].get("height", height))
        img = render_fake_image(seed, prompt_text, width, height, reference=reference, denoise=denoise)
        filename = f"{prompt_id}.png"
        img.save(self.output_dir / filename)
        node_id = [k for k, v in workflow.items() if v is save_node][0]
        outputs[node_id] = {"images": [{"filename": filename, "subfolder": "", "type": "output"}]}
        return node_id

    def _render_upscale(self, prompt_id: str, workflow: dict[str, Any], save_node: dict, outputs: dict) -> str:
        """Apply the model's native factor, followed by ImageScaleBy."""
        reference = self._find_reference(workflow)
        if reference is None:
            raise HTTPException(status_code=400, detail={"error": "upscale graph without a readable LoadImage"})
        scale_by = float((_first(workflow, "ImageScaleBy") or {}).get("inputs", {}).get("scale_by", 1.0))
        name = (_first(workflow, "UpscaleModelLoader") or {}).get("inputs", {}).get("model_name", "")
        native = 2 if Path(name).stem == "2x_Text2HD_v.1-RealPLKSR" else 4
        size = (max(1, round(reference.width * native * scale_by)), max(1, round(reference.height * native * scale_by)))
        out = reference.resize(size, Image.LANCZOS)
        join = _first(workflow, "JoinImageWithAlpha")
        if join is not None:
            # LoadImage's MASK (output 1) is 1 - alpha and JoinImageWithAlpha
            # resizes it and computes alpha = 1 - mask: the source alpha comes
            # back at the new size. Anything else wired in is not modelled.
            link = join["inputs"].get("alpha")
            load = _first(workflow, "LoadImage")
            if isinstance(link, list) and len(link) == 2 and workflow.get(link[0]) is load and link[1] == 1:
                out = out.convert("RGBA")
                out.putalpha(self._reference_alpha(workflow).resize(size, Image.BILINEAR))
        filename = f"{prompt_id}.png"
        out.save(self.output_dir / filename)
        node_id = [k for k, v in workflow.items() if v is save_node][0]
        outputs[node_id] = {"images": [{"filename": filename, "subfolder": "", "type": "output"}]}
        return node_id

    def _render_bigger_clip(self, prompt_id: str, workflow: dict[str, Any], outputs: dict) -> str:
        """LoadVideo -> upscale model -> ImageScale -> PreviewImage: every frame of the clip, at the size asked for."""
        import subprocess
        from ..backend import ffmpeg_path
        source = self.input_dir / Path(str(_first(workflow, "LoadVideo")["inputs"]["file"])).name
        size = _first(workflow, "ImageScale")["inputs"]
        subprocess.run([ffmpeg_path() or "ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-fps_mode", "passthrough",
                        "-vf", f"scale={size['width']}:{size['height']}", str(self.output_dir / f"{prompt_id}_%05d.png")], check=True)
        node_id = [k for k, v in workflow.items() if v.get("class_type") == "PreviewImage"][0]
        outputs[node_id] = {"images": [{"filename": f.name, "subfolder": "", "type": "output"} for f in sorted(self.output_dir.glob(f"{prompt_id}_*.png"))]}
        return node_id

    def _render_cutout(self, prompt_id: str, workflow: dict[str, Any], save_node: dict, outputs: dict) -> str:
        """RemoveBackground -> [InvertMask ...] -> JoinImageWithAlpha: the
        model's foreground mask is an ellipse in the middle (1 = foreground);
        JoinImageWithAlpha computes alpha = 1 - mask, so the result follows
        the wiring - with the InvertMask the subject is opaque, without it
        the subject is transparent and the background opaque."""
        reference = self._find_reference(workflow)
        if reference is None:
            raise HTTPException(status_code=400, detail={"error": "cutout graph without a readable LoadImage"})
        join = _first(workflow, "JoinImageWithAlpha")
        inverted = 0
        link = join["inputs"].get("alpha")
        while isinstance(link, list) and link and link[0] in workflow and workflow[link[0]].get("class_type") == "InvertMask":
            inverted += 1
            link = workflow[link[0]]["inputs"].get("mask")
        w, h = reference.size
        mask = Image.new("L", (w, h), 0)
        if not getattr(self, "cutout_empty", False):  # tests set it for a scene with no subject
            ImageDraw.Draw(mask).ellipse([w * 0.25, h * 0.2, w * 0.75, h * 0.9], fill=255)  # the foreground
        if inverted % 2:
            mask = mask.point(lambda v: 255 - v)
        alpha = mask.point(lambda v: 255 - v)  # JoinImageWithAlpha: alpha = 1 - mask
        rgba = reference.convert("RGBA")
        rgba.putalpha(alpha)
        filename = f"{prompt_id}.png"
        rgba.save(self.output_dir / filename)
        node_id = [k for k, v in workflow.items() if v is save_node][0]
        outputs[node_id] = {"images": [{"filename": filename, "subfolder": "", "type": "output"}]}
        return node_id

    def _render_svd_video(self, prompt_id: str, workflow: dict[str, Any], anim_node: dict, outputs: dict) -> str:
        ksampler = _first(workflow, "KSampler")
        k_inputs = (ksampler or {}).get("inputs", {})
        seed = int(k_inputs.get("seed", 0))
        prompt_text = self._positive_prompt_text(workflow, k_inputs)
        reference = self._find_reference(workflow)
        svd = _first(workflow, "SVD_img2vid_Conditioning") or {}
        width = int(svd.get("inputs", {}).get("width", 512)) // 2
        height = int(svd.get("inputs", {}).get("height", 512)) // 2
        n_frames = int(svd.get("inputs", {}).get("video_frames", 14))
        fps = int(anim_node.get("inputs", {}).get("fps", 7))
        frames = render_fake_frames(seed, prompt_text or "animated idol portrait", width, height, n_frames, reference)
        filename = f"{prompt_id}.webp"
        path = self.output_dir / filename
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=max(1, 1000 // max(1, fps)), loop=0)
        node_id = [k for k, v in workflow.items() if v is anim_node][0]
        outputs[node_id] = {"images": [{"filename": filename, "subfolder": "", "type": "output"}], "animated": [True]}
        return node_id

    def _render_wan_video(self, prompt_id: str, workflow: dict[str, Any], save_node: dict, outputs: dict) -> str:
        """Wan 2.2 TI2V: image (or text) to video. Fake output is a short
        animated WEBP, same as SVD - `engine._import_comfy_output` already
        detects the RIFF/WEBP signature and conforms it to mp4."""
        ksampler = _first(workflow, "KSampler")
        k_inputs = (ksampler or {}).get("inputs", {})
        seed = int(k_inputs.get("seed", 0))
        prompt_text = self._positive_prompt_text(workflow, k_inputs)
        reference = self._find_reference(workflow)
        vace = _first(workflow, "WanVaceToVideo") or _first(workflow, "BerniniConditioning")
        if vace is not None:
            return self._render_vace(prompt_id, workflow, vace, save_node, outputs)
        latent = _first(workflow, "Wan22ImageToVideoLatent") or {}
        width = int(latent.get("inputs", {}).get("width", 1280)) // 4
        height = int(latent.get("inputs", {}).get("height", 704)) // 4
        length = int(latent.get("inputs", {}).get("length", 121))
        create_video = _first(workflow, "CreateVideo") or {}
        fps = int(create_video.get("inputs", {}).get("fps", 24))
        # The importer encodes every WebP frame at the recipe's fps. Fewer
        # fixture frames would silently create a short clip and a held tail.
        n_frames = max(2, min(481, length))
        frames = render_fake_frames(seed, prompt_text or "night street scene", max(64, width), max(64, height), n_frames, reference)
        filename = f"{prompt_id}.webp"
        path = self.output_dir / filename
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=max(1, 1000 // max(1, fps)), loop=0)
        node_id = [k for k, v in workflow.items() if v is save_node][0]
        outputs[node_id] = {"images": [{"filename": filename, "subfolder": "", "type": "output"}], "animated": [True]}
        return node_id

    def _render_vace(self, prompt_id: str, workflow: dict[str, Any], vace: dict, save_node: dict, outputs: dict) -> str:
        """Wan VACE (a retake) or Bernini-R (a clip edit): a real mp4 of
        exactly `length` frames at the requested size, so the splice back
        into the clip can be checked."""
        import subprocess
        from ..backend import ffmpeg_path
        inp = vace.get("inputs", {})
        w, h, n = int(inp.get("width", 832)) // 4 // 2 * 2, int(inp.get("height", 480)) // 4 // 2 * 2, int(inp.get("length", 81))
        fps = int((_first(workflow, "CreateVideo") or {}).get("inputs", {}).get("fps", 16))
        frames = bytearray()
        for i in range(n):
            frames += bytes([(40 + 7 * i) % 256, 200, 90]) * (w * h)
        filename = f"{prompt_id}.mp4"
        subprocess.run([ffmpeg_path() or "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                        "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(self.output_dir / filename)],
                       input=bytes(frames), check=True)
        node_id = [k for k, v in workflow.items() if v is save_node][0]
        outputs[node_id] = {"images": [{"filename": filename, "subfolder": "", "type": "output"}], "animated": [True]}
        return node_id

    def _render_audio(self, prompt_id: str, workflow: dict[str, Any], save_node: dict, outputs: dict) -> str:
        """ACE-Step: a song with vocals and lyrics. Fake output is a real,
        analysable WAV (see `render_fake_song`) - a real beat so
        `studio_analyze_audio` (tempo, sections) works on it, not silence
        or noise."""
        text_node = _first(workflow, "TextEncodeAceStepAudio1.5") or {}
        t_inputs = text_node.get("inputs", {})
        ksampler = _first(workflow, "KSampler") or {}
        seed = int(t_inputs.get("seed", ksampler.get("inputs", {}).get("seed", 0)))
        tags = str(t_inputs.get("tags", ""))
        lyrics = str(t_inputs.get("lyrics", ""))
        bpm = float(t_inputs.get("bpm", 120))
        key = str(t_inputs.get("keyscale", "C major"))
        empty_audio = _first(workflow, "EmptyAceStep1.5LatentAudio") or {}
        duration_s = float(t_inputs.get("duration", empty_audio.get("inputs", {}).get("seconds", 30)))
        data = render_fake_song(seed, tags, lyrics, bpm, duration_s, key)
        filename = f"{prompt_id}.wav"
        (self.output_dir / filename).write_bytes(data)
        node_id = [k for k, v in workflow.items() if v is save_node][0]
        outputs[node_id] = {"audio": [{"filename": filename, "subfolder": "", "type": "output"}]}
        return node_id

    # ------------------------------------------------------------------
    def _build_app(self) -> FastAPI:
        app = FastAPI(title="fake-comfyui")

        @app.get("/system_stats")
        def system_stats():
            return {
                "system": {"os": "linux", "comfyui_version": "fake-0.0"},
                "devices": self.devices_override if self.devices_override is not None else
                [{"name": "fake-gpu", "type": "cuda", "vram_total": self.vram_total_bytes, "vram_free": self.vram_free_bytes}],
            }

        @app.get("/object_info")
        def object_info_all():
            return self._object_info()

        @app.get("/object_info/{node}")
        def object_info_one(node: str):
            return self._object_info(node)

        @app.post("/upload/image")
        async def upload_image(image: UploadFile, overwrite: str = "true"):
            data = await image.read()
            dest = self.input_dir / Path(image.filename or "upload.png").name
            dest.write_bytes(data)
            return {"name": image.filename, "subfolder": "", "type": "input"}

        @app.post("/prompt")
        async def queue_prompt(request: Request):
            body = await request.json()
            workflow = body.get("prompt") or {}
            prompt_id = str(uuid.uuid4())
            self._process_prompt(prompt_id, workflow)
            if self.history_delay_s:
                self._ready_at[prompt_id] = time.monotonic() + self.history_delay_s
            return {"prompt_id": prompt_id, "number": len(self.history)}

        @app.get("/history/{prompt_id}")
        def history_one(prompt_id: str):
            entry = self.history.get(prompt_id)
            if entry and time.monotonic() < self._ready_at.get(prompt_id, 0.0):
                return {}
            return {prompt_id: entry} if entry else {}

        @app.get("/history")
        def history_all():
            return self.history

        @app.get("/view")
        def view(filename: str, subfolder: str = "", type: str = "output"):
            base = (self.output_dir if type == "output" else self.input_dir).resolve()
            path = (base / subfolder / filename).resolve()
            if base not in path.parents or not path.is_file():
                raise HTTPException(status_code=404, detail="file not found")
            return FileResponse(path)

        @app.post("/free")
        async def free(request: Request):
            self.frees.append(await request.json() if await request.body() else {})
            return JSONResponse({"ok": True})

        @app.post("/interrupt")
        def interrupt():
            return JSONResponse({"ok": True})

        return app

    # ------------------------------------------------------------------
    def run_in_thread(self, port: int = 0, host: str = "127.0.0.1") -> int:
        import socket

        import uvicorn

        if port == 0:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind((host, 0))
            port = sock.getsockname()[1]
            sock.close()

        # loop="asyncio": uvicorn's default "auto" installs uvloop process-wide
        # (asyncio.set_event_loop_policy) the moment this thread starts, which
        # breaks subprocess spawning (e.g. an MCP stdio client) anywhere else
        # in the process afterwards - uvloop's policy has no legacy child
        # watcher, which is exactly what `loop.subprocess_exec` needs.
        config = uvicorn.Config(self.app, host=host, port=port, log_level="warning", loop="asyncio")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 10.0
        while not getattr(self._server, "started", False) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.port = port
        return port

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5.0)
