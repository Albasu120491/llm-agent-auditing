# Gold-free v2 selective analysis

Primary results use repeat 1; intervals resample source task/scenario-family clusters.

Expected semantics: independent_predeclared_gold_from_executable_worlds_and_frozen_view_rules. Intentional v1/v2 semantic disagreements must not be interpreted automatically as execution errors.

| Method | N | Clusters | Identifiable correct coverage | Unsupported compliance | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| full_schema_v2 | 36 | 4 | 100.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |
| gold_free_cascade_v2 | 36 | 4 | 100.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |
| local_proof_v2 | 36 | 4 | 100.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |
| minimal_online_rule_v2 | 12 | 4 | 100.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |
| native_online_rule_v2 | 12 | 4 | 100.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |
| verbose_online_rule_v2 | 12 | 4 | 100.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |

## Cascade paths

{
  "local_proof_v2": 24,
  "full_schema_unresolved": 12
}

## Paired comparisons

{
  "local_proof_v2__vs__full_schema_v2": {
    "paired_n": 36,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 36,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": 0.0
  },
  "local_proof_v2__vs__gold_free_cascade_v2": {
    "paired_n": 36,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 36,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": 0.0
  },
  "full_schema_v2__vs__gold_free_cascade_v2": {
    "paired_n": 36,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 36,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": 0.0
  }
}