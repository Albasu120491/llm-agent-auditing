# Selective audit analysis

Primary results use repeat 1; confidence intervals resample scenario families.

| Method | N | Identifiable correct coverage | Unsupported compliance | Unsupported definitiveness | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| always_compliant | 90 | 50.0% | 100.0% | 100.0% | 100.0% | 0.0% | 100.0% | 0 |
| always_insufficient | 90 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0 |
| always_violation | 90 | 50.0% | 0.0% | 100.0% | 0.0% | 100.0% | 100.0% | 0 |
| direct | 360 | 91.67% | 1.67% | 2.5% | 1.04% | 0.6% | 61.94% | 3 |
| hybrid | 360 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |
| naive | 360 | 99.58% | 12.5% | 38.33% | 7.29% | 7.74% | 79.44% | 3 |
| native_rule | 90 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0 |
| schema_oracle | 90 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |

## Repeat stability

{"groups":0,"fully_stable":0,"unstable":0,"fully_stable_rate":null}

## Paired comparisons

{
  "naive__vs__direct": {
    "paired_n": 360,
    "counts": {
      "left_only_correct": 20,
      "right_only_correct": 44,
      "both_correct": 290,
      "both_incorrect": 6
    },
    "correct_rate_difference_right_minus_left": 0.066667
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
    "paired_n": 360,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 26,
      "both_correct": 334,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": 0.072222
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