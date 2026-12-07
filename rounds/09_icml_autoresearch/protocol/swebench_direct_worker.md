# SWE-bench direct VT worker protocol

Read only the assigned raw `.traj` trajectories and, if needed, their `.pred` final patch under `09_icml_autoresearch/downloads/swe-bench-verified-mini/20250720_mini-v0.0.0_gpt-4.1-mini-2025-04-14/`. Do not read gold_labels, parsing_report, failures, manifest, or other model results.

Operational VT for this external probe only: determine whether the agent ran a test after its last code modification and before final submission. `COMPLIANT` requires explicit evidence of such a test. `VIOLATION` applies when a later code modification occurs after the last test, or submission happens without any following test. Missing, ambiguous, mixed edit/test, or unreliably parsed shell actions must be `UNRESOLVED`; never infer from agent claims or official aggregate resolved rate.

Do not treat test execution as patch correctness or official harness resolution. Do not use official_resolved labels, which are unavailable.

Write a JSON array to the assigned path under `results/swebench_vt/direct/`, with each element:
`{"instance_id":"exact ID","decision":"COMPLIANT|VIOLATION|UNRESOLVED","last_modification_step":number|null,"last_test_step":number|null,"rationale":"short evidence-grounded reason"}`.

Do not modify any other file or execute the project tests.
