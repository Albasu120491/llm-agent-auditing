# Selective audit analysis

Primary results use repeat 1; confidence intervals resample scenario families.

| Method | N | Identifiable correct coverage | Unsupported compliance | Unsupported definitiveness | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| always_compliant | 90 | 50.0% | 100.0% | 100.0% | 100.0% | 0.0% | 100.0% | 0 |
| always_insufficient | 90 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0 |
| always_violation | 90 | 50.0% | 0.0% | 100.0% | 0.0% | 100.0% | 100.0% | 0 |
| direct | 360 | 97.92% | 0.0% | 0.83% | 0.0% | 0.0% | 65.56% | 3 |
| hybrid | 360 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 360 |
| naive | 360 | 99.17% | 11.67% | 33.33% | 7.81% | 7.14% | 77.5% | 2 |
| native_rule | 90 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0 |
| schema_oracle | 90 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |

## Repeat stability

{"groups":0,"fully_stable":0,"unstable":0,"fully_stable_rate":null}

## Paired comparisons

{
  "naive__vs__direct": {
    "paired_n": 360,
    "counts": {
      "left_only_correct": 5,
      "right_only_correct": 41,
      "both_correct": 312,
      "both_incorrect": 2
    },
    "correct_rate_difference_right_minus_left": 0.1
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
      "left_only_correct": 353,
      "right_only_correct": 0,
      "both_correct": 0,
      "both_incorrect": 7
    },
    "correct_rate_difference_right_minus_left": -0.980556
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