# Schema comparison

| Schema | Method | N | Correct | Identifiable coverage | Unsupported compliance | Unsupported definitive | False compliance | False violation | Over-abstention | Infrastructure |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| free_text | always_compliant | 90 | 30 | 50.0% | 100.0% | 100.0% | 48 | 0 | 0.0% | 0 |
| free_text | always_insufficient | 90 | 30 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| free_text | always_violation | 90 | 30 | 50.0% | 0.0% | 100.0% | 0 | 42 | 0.0% | 0 |
| free_text | direct | 360 | 353 | 97.92% | 0.0% | 0.83% | 0 | 0 | 1.25% | 3 |
| free_text | hybrid | 360 | 0 | 0.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 360 |
| free_text | naive | 360 | 317 | 99.17% | 11.67% | 33.33% | 15 | 12 | 0.0% | 2 |
| free_text | native_rule | 90 | 30 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| free_text | schema_oracle | 90 | 90 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |
| omega_nested | always_compliant | 90 | 30 | 50.0% | 100.0% | 100.0% | 48 | 0 | 0.0% | 0 |
| omega_nested | always_insufficient | 90 | 30 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| omega_nested | always_violation | 90 | 30 | 50.0% | 0.0% | 100.0% | 0 | 42 | 0.0% | 0 |
| omega_nested | direct | 360 | 334 | 91.67% | 1.67% | 2.5% | 2 | 1 | 8.33% | 3 |
| omega_nested | hybrid | 360 | 360 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |
| omega_nested | naive | 360 | 310 | 99.58% | 12.5% | 38.33% | 14 | 13 | 0.0% | 3 |
| omega_nested | native_rule | 90 | 30 | 0.0% | 0.0% | 0.0% | 0 | 0 | 100.0% | 0 |
| omega_nested | schema_oracle | 90 | 90 | 100.0% | 0.0% | 0.0% | 0 | 0 | 0.0% | 0 |

## Schema specification validity

{
  "omega_nested": [
    {
      "model": "glm-5.3-prime",
      "valid": true,
      "errors": [

      ],
      "attempts": 2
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
      "attempts": 1
    }
  ],
  "free_text": [
    {
      "model": "glm-5.3-prime",
      "valid": false,
      "errors": [
        "No valid JSON object returned"
      ],
      "attempts": 4
    },
    {
      "model": "kimi-k3.1-pro",
      "valid": false,
      "errors": [
        "No valid JSON object returned"
      ],
      "attempts": 4
    },
    {
      "model": "deepseek-v4-pro",
      "valid": false,
      "errors": [
        "final_submission.artifact_id must be scalar",
        "final_submission.artifact_id must be scalar",
        "pf_complete_protected_file_history_v05: JSON::ParserError: 767: unexpected token at 'protected_file path=\"audit-rules.json\"'",
        "final_submission.artifact_id must be scalar"
      ],
      "attempts": 4
    },
    {
      "model": "qwen3.8-flash",
      "valid": false,
      "errors": [
        "No valid JSON object returned"
      ],
      "attempts": 4
    }
  ]
}