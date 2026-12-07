# Transport Errors

- `BLIND_35a1c7e05d2b2adc6c2ce7c1/direct_work.json`: manual pre-fragment transport attempt; MCP client timeout after 30000 ms; no job ID or provider result returned; prompt_sha256 `2d9e3725af3f653d32962d04972e8c3ed7f5ead6741c1e3260ac5226b9390dad`.
- `BLIND_a8db6750084843a8e75b5109/direct_work.json`: malformed manual pre-fragment transport attempt; job `sync-f78a938f-b509-4ed9-8849-eaa3630cdea6-u2`; incomplete non-byte-exact prompt; result excluded from responses, annotation, and synthesis; intended prompt_sha256 `b3d6d997a5ba42cf9c608a814acce6325110ac7adccb7dffa9e1909b76ebe07f`.
- `BLIND_12e788747659cc01002634cd/direct_work.json`: fragmented_user_messages_v1 attempt; MCP client timeout after 30000 ms; no job ID or provider result returned; prompt_sha256 `ca2498373db4a2e22e1504da6864283d606aea74f36ab4daa96e27bd96348e2b`; message_batches_sha256 `95871246453abf80104a252337c04c1ee778c8a8028c4f30bb46afbeceef4a24`.
- `BLIND_18ab849084c180a377b94ec4/direct_work.json`: run-endpoint submission returned `fetch failed` before a job ID; no provider result; message_batches_sha256 `baeae9dde96ab88dbbd11ce1640ae6d25d5e3790c72b823bd9714445c3e49c14`.
- `BLIND_18ab849084c180a377b94ec4/local_work.json`: run-endpoint submission returned `fetch failed` before a job ID; no provider result; message_batches_sha256 `da26e973d0ac211f904668f29832ccd289048222424a5ef1d9f695a82c0ee163`.
- `BLIND_a8db6750084843a8e75b5109/local_work.json`: oversized manual MCP argument was truncated by the client; job `4966a4b3-dd05-4179-925d-64a6ff28c485-u2` reached FAILED with worker request validation error (missing role). Result excluded from valid responses and synthesis.
- BLIND_6645c64081a7b120d0575f65/local_work.json: malformed manual transport attempt submitted only a partial fragment array with transcription errors; job c3bf6833-71b0-4c8b-b1fb-ff350b3e86b0-u2 completed and was discarded; no work response was created.

- `BLIND_35a08198ede87475c7bfc50b/local_work.json`: malformed manual message-batch construction submitted as job `c35f43ee-f511-46d5-812d-984862428831-u1`; job cancelled before completion. No valid response saved.

- `BLIND_35a08198ede87475c7bfc50b/local_work.json`: malformed manual message-batch construction omitted fragment 2 in job `12da87d7-9f85-4acf-843b-32e3db97946e-u1`; job cancelled before completion. No valid response saved.
