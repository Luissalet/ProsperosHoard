# Word retakes in context

Open Voice, choose an audio line and select a range of words. Type the replacement, select the context engine and listen to the result before continuing. The original recording is retained.

The agent tool `voice_retake_words` accepts `in_context=true`. The HTTP request to `/api/voice/retake_words` uses `context_engine="auk"`. The result and the saved recipe include `retake.auk.final_check` with the requested line in `expected`, the recognized final audio in `heard` and one of three statuses.

- `match` means the words in the finished splice match after normalization. This does not measure sound quality.
- `review` means there is a difference. Compare both lines and listen for a missing or repeated word at the cut.
- `unavailable` means the final audio could not be checked. Listen to the take before using it.

The check uses up to three already generated candidates in score order. If the automatic cut moved a boundary and the first line differs, the same audio is also tried at the original word timings. The first matching splice wins. If none matches, the highest-ranked take remains available. The list of candidates describes the generated audio before splicing. The final check describes the actual returned recording.
