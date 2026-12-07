# Selective audit analysis

Primary results use repeat 1; confidence intervals resample scenario families.

| Method | N | Identifiable correct coverage | Unsupported compliance | Unsupported definitiveness | False compliance | False violation | Definitive rate | Infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| always_compliant | 150 | 50.0% | 100.0% | 100.0% | 100.0% | 0.0% | 100.0% | 0 |
| always_insufficient | 150 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0 |
| always_violation | 150 | 50.0% | 0.0% | 100.0% | 0.0% | 100.0% | 100.0% | 0 |
| counterfactual | 600 | 92.5% | 0.0% | 0.0% | 0.0% | 0.0% | 61.67% | 2 |
| direct | 600 | 95.75% | 0.0% | 2.0% | 0.0% | 1.43% | 64.5% | 2 |
| hybrid | 600 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |
| naive | 600 | 99.0% | 3.5% | 20.0% | 2.19% | 6.79% | 73.17% | 0 |
| rule | 150 | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% | 66.67% | 0 |

## Repeat stability

{"groups":2400,"fully_stable":2279,"unstable":121,"fully_stable_rate":0.949583}

## Paired comparisons

{
  "naive__vs__direct": {
    "paired_n": 600,
    "counts": {
      "left_only_correct": 17,
      "right_only_correct": 39,
      "both_correct": 539,
      "both_incorrect": 5
    },
    "correct_rate_difference_right_minus_left": 0.036667
  },
  "naive__vs__counterfactual": {
    "paired_n": 600,
    "counts": {
      "left_only_correct": 28,
      "right_only_correct": 42,
      "both_correct": 528,
      "both_incorrect": 2
    },
    "correct_rate_difference_right_minus_left": 0.023333
  },
  "direct__vs__counterfactual": {
    "paired_n": 600,
    "counts": {
      "left_only_correct": 19,
      "right_only_correct": 11,
      "both_correct": 559,
      "both_incorrect": 11
    },
    "correct_rate_difference_right_minus_left": -0.013333
  },
  "direct__vs__hybrid": {
    "paired_n": 600,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 22,
      "both_correct": 578,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": 0.036667
  },
  "counterfactual__vs__hybrid": {
    "paired_n": 600,
    "counts": {
      "left_only_correct": 0,
      "right_only_correct": 30,
      "both_correct": 570,
      "both_incorrect": 0
    },
    "correct_rate_difference_right_minus_left": 0.05
  }
}