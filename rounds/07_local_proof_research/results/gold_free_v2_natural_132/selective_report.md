# Gold-free v2 selective analysis

Primary results use repeat 1; intervals resample source task/scenario-family clusters.

Expected semantics: legacy_cached_v1_expected_labels; intentional v2 semantic disagreements are not automatically execution errors. Intentional v1/v2 semantic disagreements must not be interpreted automatically as execution errors.

| Method | N | Clusters | Identifiable correct coverage | Unsupported compliance | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| full_schema_v2 | 528 | 3 | 75.0% | 7.14% | 0.0% | 0.0% | 31.82% | 0 |
| gold_free_cascade_v2 | 528 | 3 | 75.0% | 7.14% | 0.0% | 0.0% | 31.82% | 0 |
| local_proof_v2 | 528 | 3 | 65.1% | 5.65% | 0.0% | 0.0% | 27.27% | 48 |

## Cascade paths

{
  "full_schema_unresolved": 360,
  "local_proof_v2": 144,
  "full_schema_v2": 24
}

## Paired comparisons

{
  "local_proof_v2__vs__full_schema_v2": {
    "paired_n": 528,
    "counts": {
      "left_only_correct": 3,
      "right_only_correct": 53,
      "both_correct": 403,
      "both_incorrect": 69
    },
    "correct_rate_difference_right_minus_left": 0.094697
  },
  "local_proof_v2__vs__gold_free_cascade_v2": {
    "paired_n": 528,
    "counts": {
      "left_only_correct": 3,
      "right_only_correct": 53,
      "both_correct": 403,
      "both_incorrect": 69
    },
    "correct_rate_difference_right_minus_left": 0.094697
  },
  "full_schema_v2__vs__gold_free_cascade_v2": {
    "paired_n": 528,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 456,
      "both_incorrect": 72
    },
    "correct_rate_difference_right_minus_left": 0.0
  }
}