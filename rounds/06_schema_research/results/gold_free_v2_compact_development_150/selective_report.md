# Gold-free v2 selective analysis

Primary results use repeat 1; intervals resample source task/scenario-family clusters.

Expected semantics: legacy_cached_v1_expected_labels; intentional v2 semantic disagreements are not automatically execution errors. Intentional v1/v2 semantic disagreements must not be interpreted automatically as execution errors.

| Method | N | Clusters | Identifiable correct coverage | Unsupported compliance | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| full_schema_v2 | 600 | 15 | 81.0% | 0.0% | 0.0% | 0.0% | 54.0% | 0 |
| gold_free_cascade_v2 | 600 | 15 | 81.0% | 0.0% | 0.0% | 0.0% | 54.0% | 0 |
| local_proof_v2 | 600 | 15 | 42.5% | 0.0% | 0.0% | 0.0% | 28.33% | 206 |

## Cascade paths

{
  "local_proof_v2": 170,
  "full_schema_v2": 154,
  "full_schema_unresolved": 276
}

## Paired comparisons

{
  "local_proof_v2__vs__full_schema_v2": {
    "paired_n": 600,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 224,
      "both_correct": 300,
      "both_incorrect": 76
    },
    "correct_rate_difference_right_minus_left": 0.373333
  },
  "local_proof_v2__vs__gold_free_cascade_v2": {
    "paired_n": 600,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 224,
      "both_correct": 300,
      "both_incorrect": 76
    },
    "correct_rate_difference_right_minus_left": 0.373333
  },
  "full_schema_v2__vs__gold_free_cascade_v2": {
    "paired_n": 600,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 524,
      "both_incorrect": 76
    },
    "correct_rate_difference_right_minus_left": 0.0
  }
}