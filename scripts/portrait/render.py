"""Single GPU portrait worker. Runs in the optional media environment, offline."""
from pathlib import Path
import math
import os
import sys

def main():
    runtime, models, image, audio, folder = map(Path, sys.argv[1:6])
    seed = int(sys.argv[6])
    source = runtime / "upstream"
    sys.path[:0] = [str(runtime / "packages"), str(source)]
    os.chdir(source)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", FLASHHEAD_LOSSY_ACCEL="0")
    import av
    import numpy as np
    import torch
    from flash_head.src.pipeline import flash_head_pipeline
    from flash_head.inference import get_pipeline, get_base_data, get_infer_params, get_audio_embedding, run_pipeline

    flash_head_pipeline.COMPILE_MODEL = flash_head_pipeline.COMPILE_VAE = False
    torch.manual_seed(seed)
    with torch.inference_mode():
        pipe = get_pipeline(1, str(models / "SoulX-FlashHead-1_3B"), "lite", str(models / "wav2vec2-base-960h"))
        get_base_data(pipe, str(image), seed, False)
        params = get_infer_params()
        rate, fps = params["sample_rate"], params["tgt_fps"]
        frames, motion = params["frame_num"], params["motion_frames_num"]
        step = frames - motion
        chunk = step * rate // fps
        sound = np.fromfile(audio, dtype="<i2").astype("float32") / 32768
        total = math.ceil(len(sound) * fps / rate)
        history = np.zeros(params["cached_audio_duration"] * rate, dtype="float32")
        end = len(history) * fps // rate
        with av.open(str(folder / "silent.mp4"), "w") as out:
            stream = out.add_stream("libx264", rate=fps)
            stream.width = stream.height = 512
            stream.pix_fmt = "yuv420p"
            stream.options = {"crf": "16", "preset": "veryfast"}
            for i, start in enumerate(range(0, len(sound), chunk)):
                part = sound[start:start + chunk]
                history = np.concatenate((history[chunk:], np.pad(part, (0, chunk - len(part)))))
                embedding = get_audio_embedding(pipe, history, end - frames, end)
                pixels = run_pipeline(pipe, embedding)[motion:][:total - i * step]
                if not torch.isfinite(pixels).all():
                    raise ValueError("Non-finite pixels in portrait")
                for rgb in pixels.to(torch.uint8).cpu().numpy():
                    for packet in stream.encode(av.VideoFrame.from_ndarray(rgb, format="rgb24")):
                        out.mux(packet)
                print("frames", min(total, (i + 1) * step), total, flush=True)
            for packet in stream.encode():
                out.mux(packet)
        print("peak_mib", torch.cuda.max_memory_reserved() // 2**20, flush=True)

if __name__ == "__main__":
    main()
