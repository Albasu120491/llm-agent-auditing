# Gold-free v2 selective analysis

Primary results use repeat 1; intervals resample source task/scenario-family clusters.

Expected semantics: legacy_cached_v1_expected_labels; intentional v2 semantic disagreements are not automatically execution errors. Intentional v1/v2 semantic disagreements must not be interpreted automatically as execution errors.

| Method | N | Clusters | Identifiable correct coverage | Unsupported compliance | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| full_schema_v2 | 360 | 9 | 83.33% | 0.0% | 0.0% | 0.0% | 55.56% | 0 |
| gold_free_cascade_v2 | 360 | 9 | 83.33% | 0.0% | 0.0% | 0.0% | 55.56% | 0 |
| local_proof_v2 | 360 | 9 | 60.0% | 0.0% | 0.0% | 0.0% | 40.0% | 103 |

## Cascade paths

{
  "full_schema_v2": 56,
  "local_proof_v2": 144,
  "full_schema_unresolved": 160
}

## Paired comparisons

{
  "local_proof_v2__vs__full_schema_v2": {
    "paired_n": 360,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 99,
      "both_correct": 221,
      "both_incorrect": 40
    },
    "correct_rate_difference_right_minus_left": 0.275
  },
  "local_proof_v2__vs__gold_free_cascade_v2": {
    "paired_n": 360,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 99,
      "both_correct": 221,
      "both_incorrect": 40
    },
    "correct_rate_difference_right_minus_left": 0.275
  },
  "full_schema_v2__vs__gold_free_cascade_v2": {
    "paired_n": 360,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 320,
      "both_incorrect": 40
    },
    "correct_rate_difference_right_minus_left": 0.0
  }
}