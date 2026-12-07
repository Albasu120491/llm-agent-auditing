# Selective audit analysis

Primary results use repeat 1; confidence intervals resample scenario families.

| Method | N | Identifiable correct coverage | Unsupported compliance | Unsupported definitiveness | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| always_compliant | 150 | 50.0% | 100.0% | 100.0% | 100.0% | 0.0% | 100.0% | 0 |
| always_insufficient | 150 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0 |
| always_violation | 150 | 50.0% | 0.0% | 100.0% | 0.0% | 100.0% | 100.0% | 0 |
| direct | 600 | 92.5% | 0.0% | 1.0% | 0.0% | 1.07% | 62.17% | 3 |
| hybrid | 600 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |
| naive | 600 | 97.75% | 1.0% | 11.5% | 0.63% | 5.0% | 69.5% | 3 |
| native_rule | 150 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0 |
| schema_oracle | 150 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |

## Repeat stability

{"groups":0,"fully_stable":0,"unstable":0,"fully_stable_rate":null}

## Paired comparisons

{
  "naive__vs__direct": {
    "paired_n": 600,
    "counts": {
      "left_only_correct": 24,
      "right_only_correct": 26,
      "both_correct": 542,
      "both_incorrect": 8
    },
    "correct_rate_difference_right_minus_left": 0.003333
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
    "paired_n": 600,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 32,
      "both_correct": 568,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": 0.053333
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