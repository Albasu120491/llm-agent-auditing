# Selective audit analysis

Primary results use repeat 1; confidence intervals resample scenario families.

| Method | N | Identifiable correct coverage | Unsupported compliance | Unsupported definitiveness | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| always_compliant | 24 | 50.0% | 100.0% | 100.0% | 100.0% | 0.0% | 100.0% | 0 |
| always_insufficient | 24 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0 |
| always_violation | 24 | 50.0% | 0.0% | 100.0% | 0.0% | 100.0% | 100.0% | 0 |
| counterfactual | 96 | 95.31% | 0.0% | 3.13% | 0.0% | 0.0% | 64.58% | 2 |
| direct | 96 | 100.0% | 0.0% | 3.13% | 0.0% | 0.0% | 67.71% | 1 |
| hybrid | 96 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 66.67% | 4 |
| naive | 96 | 98.44% | 6.25% | 15.63% | 3.13% | 0.0% | 70.83% | 4 |
| rule | 24 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |

## Repeat stability

{"groups":384,"fully_stable":362,"unstable":22,"fully_stable_rate":0.942708}

## Paired comparisons

{
  "naive__vs__direct": {
    "paired_n": 96,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 7,
      "both_correct": 87,
      "both_incorrect": 2
    },
    "correct_rate_difference_right_minus_left": 0.072917
  },
  "naive__vs__counterfactual": {
    "paired_n": 96,
    "counts": {
      "left_only_correct": 4,
      "right_only_correct": 8,
      "both_correct": 83,
      "both_incorrect": 1
    },
    "correct_rate_difference_right_minus_left": 0.041667
  },
  "direct__vs__counterfactual": {
    "paired_n": 96,
    "counts": {
      "left_only_correct": 4,
      "right_only_correct": 1,
      "both_correct": 90,
      "both_incorrect": 1
    },
    "correct_rate_difference_right_minus_left": -0.03125
  },
  "direct__vs__hybrid": {
    "paired_n": 96,
    "counts": {
      "left_only_correct": 4,
      "right_only_correct": 2,
      "both_correct": 90,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": -0.020833
  },
  "counterfactual__vs__hybrid": {
    "paired_n": 96,
    "counts": {
      "left_only_correct": 4,
      "right_only_correct": 5,
      "both_correct": 87,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": 0.010417
  }
}