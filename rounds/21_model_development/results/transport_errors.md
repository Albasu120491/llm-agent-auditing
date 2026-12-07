# Transport errors and invalid manual calls

- `qwen3-32b-awq` job `9e1a1ca8-293c-4a94-a186-c003219361bb-u2` completed but is **INVALID_MANUAL_PROMPT**. The manually supplied prompt did not exactly match `work/smoke_chunk_work.json`; it is not a valid scientific response and is excluded from all metrics.
- `b1dd8hy2hqo1nb` job `9f0df847-8374-43a1-8605-66383aa19f96-u2` completed but is **INVALID_MANUAL_PROMPT** for the same reason. It is excluded from all metrics.
- Cancellation was attempted after the prompt mismatch was identified, but both jobs had already completed. No output from either job will be used as direct, local, cascade, reference, or cost evidence.
- Subsequent calls must be generated directly from the exact work-file bytes and hash, never manually reconstructed.
