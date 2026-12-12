# FlashHead Lite

En Generación → Espacios, añade un nodo de vídeo. Conecta un retrato frontal con la cara centrada a Inicio y una pista de voz a Audio. Elige FlashHead Lite y fija el inicio y la duración del tramo. Ejecuta el nodo y abre el vídeo en el proyecto. El archivo conserva la voz del tramo en mono. El encuadre es cuadrado y los bordes se recortan. Este motor no interpreta instrucciones de texto, cámara ni pose.

## Local installation

The optional worker uses one CUDA GPU assigned through the normal reservation system. It runs offline and exits after each job. Generation must be enabled. The automatic engine selection is unchanged.

Create `portrait.json` in the generation data directory. Use absolute paths to a trusted Python executable, a runtime directory and a model directory.

```json
{"python":"D:/media/venv/Scripts/python.exe","runtime":"D:/media/portrait","models":"D:/models/portrait"}
```

* Use [SoulX-FlashHead](https://github.com/Soul-AILab/SoulX-FlashHead/tree/8ca0f753181ec972eb6eff8455638f0878a74317) under `runtime/upstream`. Keep the inference configuration at 512 × 512 and 25 fps. On a single GPU without xFuser, guard the two xFuser imports in `src/modules/flash_head_model.py` with `if dist.is_initialized()`. Move the facecrop import in `src/pipeline/flash_head_pipeline.py` inside the optional crop branch before calling process_image. Both paths are relative to `flash_head`.
* Use the upstream inference dependencies, CUDA PyTorch, PyAV with libx264 and ffmpeg. The worker prepends an optional `runtime/packages` to the Python path. The tested versions include diffusers 0.36.0, transformers 4.57.3, tokenizers 0.22.1, huggingface-hub 0.36.0, accelerate 1.12.0, loguru, pyloudnorm and PyAV 18.1.0.
* Place [Model_Lite and VAE_LTX](https://huggingface.co/Soul-AILab/SoulX-FlashHead-1_3B/tree/74d81686a7bd750b276ec1ade295bc4077c5868a) under `models/SoulX-FlashHead-1_3B` and [the speech encoder](https://huggingface.co/facebook/wav2vec2-base-960h/tree/22aad52d435eb6dbaf354bdad9b0da84ce7d6156) under `models/wav2vec2-base-960h`. Each folder needs its config.json and safetensors weights. Use each component under its applicable terms.

## API and MCP

Use `studio_spaces` with the video node's `sing_engine` set to `flashhead`. The generate operation also accepts `template="flashhead_lite"`, an empty prompt, `reference_asset_id`, `audio_asset_id`, `audio_start_s`, `audio_seconds` and an optional unsigned 32-bit seed. Both assets must belong to this project. A job returns one H.264/AAC video. The recipe records the actual duration if the track ends earlier. The video rounds up to the nearest complete frame.
