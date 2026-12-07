# Selective audit analysis

Primary results use repeat 1; confidence intervals resample scenario families.

| Method | N | Identifiable correct coverage | Unsupported compliance | Unsupported definitiveness | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| local_proof | 528 | 91.67% | 0.6% | 0.6% | 0.0% | 0.0% | 34.28% | 48 |
| native_rule | 132 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 36.36% | 0 |
| schema_oracle | 132 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 36.36% | 0 |

## Repeat stability

{"groups":0,"fully_stable":0,"unstable":0,"fully_stable_rate":null}

## Paired comparisons

{
  "naive__vs__direct": {
    "paired_n": 0,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 0,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": null
  },
  "naive__vs__counterfactual": {
    "paired_n": 0,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 0,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": null
  },
  "direct__vs__counterfactual": {
    "paired_n": 0,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 0,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": null
  },
  "direct__vs__hybrid": {
    "paired_n": 0,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 0,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": null
  },
  "counterfactual__vs__hybrid": {
    "paired_n": 0,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 0,
      "both_correct": 0,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": null
  }
}