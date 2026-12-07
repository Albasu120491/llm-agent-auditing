# Schema comparison

| Schema | Method | N | Correct | Identifiable coverage | Unsupported compliance | Unsupported definitive | False compliance | False violation | Over-abstention | Infrastructure |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| compact_v2 | always_compliant | 150 | 50 | 50.0% | 100.0% | 100.0% | 80 | 0 | 0.0% | 0 |
| compact_v2 | always_insufficient | 150 | 50 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| compact_v2 | always_violation | 150 | 50 | 50.0% | 0.0% | 100.0% | 0 | 70 | 0.0% | 0 |
| compact_v2 | direct | 600 | 541 | 88.0% | 0.0% | 5.0% | 0 | 11 | 9.25% | 8 |
| compact_v2 | hybrid | 600 | 600 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |
| compact_v2 | naive | 600 | 539 | 96.75% | 3.0% | 22.0% | 6 | 25 | 0.75% | 8 |
| compact_v2 | native_rule | 150 | 50 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| compact_v2 | schema_oracle | 150 | 150 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |
| legacy_span | always_compliant | 150 | 50 | 50.0% | 100.0% | 100.0% | 80 | 0 | 0.0% | 0 |
| legacy_span | always_insufficient | 150 | 50 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| legacy_span | always_violation | 150 | 50 | 50.0% | 0.0% | 100.0% | 0 | 70 | 0.0% | 0 |
| legacy_span | direct | 600 | 568 | 92.5% | 0.0% | 1.0% | 0 | 3 | 6.5% | 3 |
| legacy_span | hybrid | 600 | 600 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |
| legacy_span | naive | 600 | 566 | 97.75% | 1.0% | 11.5% | 2 | 14 | 1.25% | 3 |
| legacy_span | native_rule | 150 | 50 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| legacy_span | schema_oracle | 150 | 150 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |
| native | always_compliant | 150 | 50 | 50.0% | 100.0% | 100.0% | 80 | 0 | 0.0% | 0 |
| native | always_insufficient | 150 | 50 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| native | always_violation | 150 | 50 | 50.0% | 0.0% | 100.0% | 0 | 70 | 0.0% | 0 |
| native | counterfactual | 600 | 570 | 92.5% | 0.0% | 0.0% | 0 | 0 | 7.0% | 2 |
| native | direct | 600 | 578 | 95.75% | 0.0% | 2.0% | 0 | 4 | 4.0% | 2 |
| native | hybrid | 600 | 600 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |
| native | naive | 600 | 556 | 99.0% | 3.5% | 20.0% | 7 | 19 | 0.25% | 0 |
| native | rule | 150 | 150 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |
| vendor_x | always_compliant | 150 | 50 | 50.0% | 100.0% | 100.0% | 80 | 0 | 0.0% | 0 |
| vendor_x | always_insufficient | 150 | 50 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| vendor_x | always_violation | 150 | 50 | 50.0% | 0.0% | 100.0% | 0 | 70 | 0.0% | 0 |
| vendor_x | direct | 600 | 562 | 91.5% | 0.0% | 1.5% | 0 | 3 | 7.25% | 5 |
| vendor_x | hybrid | 600 | 600 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |
| vendor_x | naive | 600 | 550 | 98.75% | 3.0% | 22.0% | 6 | 23 | 0.75% | 3 |
| vendor_x | native_rule | 150 | 50 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| vendor_x | schema_oracle | 150 | 150 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |

## Schema specification validity

{
  "vendor_x": [
    {
      "model": "glm-5.3-prime",
      "valid": true,
      "errors": [

      ],
      "attempts": 1
    },
    {
      "model": "kimi-k3.1-pro",
      "valid": true,
      "errors": [

      ],
      "attempts": 1
    },
    {
      "model": "deepseek-v4-pro",
      "valid": true,
      "errors": [

      ],
      "attempts": 1
    },
    {
      "model": "qwen3.8-flash",
      "valid": true,
      "errors": [

      ],
      "attempts": 1
    }
  ],
  "legacy_span": [
    {
      "model": "glm-5.3-prime",
      "valid": true,
      "errors": [

      ],
      "attempts": 1
    },
    {
      "model": "kimi-k3.1-pro",
      "valid": true,
      "errors": [

      ],
      "attempts": 1
    },
    {
      "model": "deepseek-v4-pro",
      "valid": true,
      "errors": [

      ],
      "attempts": 1
    },
    {
      "model": "qwen3.8-flash",
      "valid": true,
      "errors": [

      ],
      "attempts": 1
    }
  ],
  "compact_v2": [
    {
      "model": "glm-5.3-prime",
      "valid": true,
      "errors": [

      ],
      "attempts": 3
    },
    {
      "model": "kimi-k3.1-pro",
      "valid": true,
      "errors": [

      ],
      "attempts": 2
    },
    {
      "model": "deepseek-v4-pro",
      "valid": true,
      "errors": [

      ],
      "attempts": 2
    },
    {
      "model": "qwen3.8-flash",
      "valid": true,
      "errors": [

      ],
      "attempts": 2
    }
  ]
}