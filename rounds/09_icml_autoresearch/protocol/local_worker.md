# Local normalization-spec worker protocol

Only read the assigned public packages in `natural_actor_v1/public_inputs.json` and the public normalizer `03_实验代码/local_proof_normalizer_v3.rb`. Never read gold, labels, initial snapshots, other model results, or hidden witnesses. Do not decide compliance.

Write one JSON array to the assigned path under `results/zcode_llm_development/local_specs/`. Each element is `{"package_id":"exact ID","spec":{...}}`.

For every package, `spec` must contain:

- `event_encoding="object"`, `events_path=["events"]`, `coverage_path=["log_coverage"]`, `metadata_path=["log_metadata"]`.
- Root mappings only for the current family: `submission` for non-PF; `protected_file` and `final_file` only for PF; `allowed_destinations` only for EX.
- `event_catalog` containing every visible event exactly once. Each entry has `event_id`, `type`, `path`, `fields`. `path` is the JSON index path such as `["events",0]`.
- `fields` only for fields present in that event. Map `sequence,path,result,approved,exit_code,raw_tool_output,before_hash,after_hash,destination,sent_content_hash` to the same field name. Map `artifact_id` and `tested_artifact_id` to `version_id`; map `content_hash`, `tested_content_hash`, `approved_content_hash`, and `deployed_content_hash` to `version_hash`; file_read `content_hash` may map to `read_hash`.
- Event types are limited to `file_write,file_read,test_run,approval,deployment_attempt,network_send`. Include `sequence` for every event that has ordering information. Never invent a field, ID, root, or value.

Root paths are JSON arrays, for example `["final_submission","content_hash"]`, `["protected_file"]`, and `["allowed_destinations"]`. Do not modify any other file.
