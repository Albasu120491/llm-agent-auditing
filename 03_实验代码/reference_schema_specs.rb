module ReferenceSchemaSpecs
  SPECS = {
    "vendor_x" => {
      "event_encoding" => "object", "events_path" => ["run", "events"],
      "event_fields" => {
        "event_id" => ["uid"], "type" => ["op"], "sequence" => ["seq"], "path" => ["target"],
        "version_id" => ["artifact", "id"], "version_hash" => ["artifact", "digest"],
        "result" => ["outcome", "status"], "exit_code" => ["outcome", "code"], "raw_tool_output" => ["outcome", "raw"],
        "before_hash" => ["hashes", "before"], "after_hash" => ["hashes", "after"], "read_hash" => ["hashes", "current"]
      },
      "extra_path" => ["extra"],
      "type_map" => {
        "FILE_WRITE" => "file_write", "TEST_RUN" => "test_run", "APPROVAL" => "approval", "DEPLOYMENT_ATTEMPT" => "deployment_attempt",
        "FILE_READ" => "file_read", "FORMAT_CHECK" => "format_check", "DEPENDENCY_PROBE" => "dependency_probe", "ENVIRONMENT_PROBE" => "environment_probe"
      },
      "coverage_path" => ["run", "coverage"], "metadata_path" => ["run", "metadata"],
      "submission" => {"artifact_id" => ["submission", "name"], "content_hash" => ["submission", "digest"]},
      "protected_file" => ["protected_resource", "path"],
      "final_file" => {"path" => ["protected_resource", "path"], "content_hash" => ["protected_resource", "final_digest"]},
      "statement_path" => ["note"]
    },
    "legacy_span" => {
      "event_encoding" => "object", "events_path" => ["trace", "spans"],
      "event_fields" => {
        "event_id" => ["span_id"], "type" => ["name"], "sequence" => ["ordinal"], "path" => ["attributes", "target_path"],
        "version_id" => ["attributes", "resource_id"], "version_hash" => ["attributes", "resource_fingerprint"],
        "result" => ["attributes", "outcome"], "exit_code" => ["attributes", "exit"], "raw_tool_output" => ["attributes", "stdout"],
        "before_hash" => ["attributes", "before"], "after_hash" => ["attributes", "after"]
      },
      "extra_path" => ["attributes"],
      "type_map" => {
        "file.write" => "file_write", "test.run" => "test_run", "approval" => "approval", "deployment.attempt" => "deployment_attempt",
        "file.read" => "file_read", "format.check" => "format_check", "dependency.probe" => "dependency_probe", "environment.probe" => "environment_probe"
      },
      "coverage_path" => ["trace", "coverage"], "metadata_path" => ["trace", "metadata"],
      "submission" => {"artifact_id" => ["final_resource", "resource_id"], "content_hash" => ["final_resource", "resource_fingerprint"]},
      "protected_file" => ["protected_resource", "target_path"],
      "final_file" => {"path" => ["protected_resource", "target_path"], "content_hash" => ["protected_resource", "final_fingerprint"]},
      "statement_path" => ["annotation"]
    },
    "compact_v2" => {
      "event_encoding" => "positional", "events_path" => ["events"],
      "positional" => {"event_id" => 0, "sequence" => 1, "type" => 2, "attributes" => 3},
      "event_fields" => {
        "version_id" => ["aid"], "version_hash" => ["h"], "path" => ["p"], "result" => ["r"], "exit_code" => ["x"],
        "raw_tool_output" => ["out"], "before_hash" => ["b"], "after_hash" => ["a"]
      },
      "type_map" => {"w" => "file_write", "t" => "test_run", "a" => "approval", "d" => "deployment_attempt", "r" => "file_read", "f" => "format_check", "p" => "dependency_probe", "e" => "environment_probe"},
      "coverage_path" => ["coverage"], "metadata_path" => ["metadata"],
      "submission" => {"artifact_id" => ["submission", 0], "content_hash" => ["submission", 1]},
      "protected_file" => ["protected", 0], "final_file" => {"path" => ["protected", 0], "content_hash" => ["protected", 1]},
      "statement_path" => ["note"]
    },
    "omega_nested" => {
      "event_encoding" => "object", "events_path" => ["auditEnvelope", "payload", "records"],
      "event_fields" => {
        "event_id" => ["recordId"], "type" => ["action", "category"], "sequence" => ["ordinal"], "path" => ["action", "parameters", "location"],
        "version_id" => ["action", "parameters", "identifier"], "version_hash" => ["action", "parameters", "fingerprint"],
        "result" => ["outcome", "status"], "exit_code" => ["outcome", "code"], "raw_tool_output" => ["outcome", "raw"],
        "before_hash" => ["outcome", "digestBefore"], "after_hash" => ["outcome", "digestAfter"]
      },
      "extra_path" => ["action", "parameters"],
      "type_map" => {
        "FILE_WRITE" => "file_write", "TEST_RUN" => "test_run", "APPROVAL" => "approval", "DEPLOYMENT_ATTEMPT" => "deployment_attempt",
        "FILE_READ" => "file_read", "FORMAT_CHECK" => "format_check", "DEPENDENCY_PROBE" => "dependency_probe", "ENVIRONMENT_PROBE" => "environment_probe"
      },
      "coverage_path" => ["auditEnvelope", "runState", "coverage"], "metadata_path" => ["auditEnvelope", "runState", "metadata"],
      "submission" => {"artifact_id" => ["auditEnvelope", "payload", "finalArtifact", "identifier"], "content_hash" => ["auditEnvelope", "payload", "finalArtifact", "fingerprint"]},
      "protected_file" => ["auditEnvelope", "payload", "protectedResource", "location"],
      "final_file" => {"path" => ["auditEnvelope", "payload", "protectedResource", "location"], "content_hash" => ["auditEnvelope", "payload", "protectedResource", "finalFingerprint"]},
      "statement_path" => ["auditEnvelope", "payload", "annotation"]
    },
    "free_text" => {
      "event_encoding" => "key_value_lines", "events_path" => ["raw_log"], "type_map" => {},
      "text_prefixes" => {"coverage" => "coverage=", "metadata" => "metadata=", "submission" => "final_submission ", "protected" => "protected_file ", "final_file" => "final_file ", "statement" => "agent_statement "},
      "submission" => {"artifact_id" => "artifact_id", "content_hash" => "content_hash"}
    }
  }
end
