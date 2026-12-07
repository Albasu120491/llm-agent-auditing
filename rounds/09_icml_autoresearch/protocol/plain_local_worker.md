# Plain local-spec worker protocol

Read only the assigned packages in `09_icml_autoresearch/runs/ordinary_development_rebuild_v3/rebuild_20261122T032938895624Z_81510da47235/input/packages.json` and public `local_proof_normalizer_v3.rb`. Never read gold or other results. Follow `local_worker.md` exactly: produce normalization specs without deciding compliance, including every visible event exactly once, all applicable root mappings and actual fields. Output a JSON array to the assigned path under `results/plain_llm_development/local_specs/`. Do not run an oracle or modify other files.
