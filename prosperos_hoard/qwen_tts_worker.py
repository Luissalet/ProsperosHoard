"""Offline CustomVoice worker. Runs once in a dedicated environment, in a private job directory."""
import json
from pathlib import Path


def main():
    import numpy as np
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    if torch.cuda.device_count() != 1 or not torch.cuda.is_bf16_supported():
        raise RuntimeError("One CUDA device with BF16 support is required")
    spec = json.loads(Path("line.json").read_text(encoding="utf-8"))
    model = Qwen3TTSModel.from_pretrained(spec.pop("models"), device_map="cuda:0", dtype=torch.bfloat16,
                                         attn_implementation="sdpa", local_files_only=True, use_safetensors=True)
    torch.manual_seed(42)
    # 12.5 audio tokens/s, 1920 samples per token. Reject an exhausted budget instead of saving cut-off speech.
    limit = 600
    with torch.inference_mode():
        audio, rate = model.generate_custom_voice(**spec, max_new_tokens=limit)
    wav = np.asarray(audio[0]).reshape(-1)
    if rate != 24000 or not len(wav) or not np.isfinite(wav).all() or not np.any(wav):
        raise RuntimeError("Invalid synthesized audio")
    if len(wav) >= (limit - 1) * 1920:
        return 2
    sf.write("line.wav", wav, rate, subtype="PCM_16")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
