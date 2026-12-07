require "minitest/autorun"
require_relative "local_proof_normalizer_v2"

class LocalProofNormalizerV2Test < Minitest::Test
  def test_validation_passes_pf_family_to_normalize
    root = {
      "coverage" => {"status" => "complete"},
      "events" => [],
      "protected" => "policy.lock",
      "final" => {"path" => "other.txt", "hash" => "h"}
    }
    spec = {
      "event_encoding" => "object", "events_path" => ["events"],
      "coverage_path" => ["coverage"], "protected_file" => ["protected"],
      "final_file" => {"path" => ["final", "path"], "content_hash" => ["final", "hash"]},
      "event_catalog" => []
    }
    normalized = LocalProofNormalizerV2.normalize(root, spec, "PF")
    assert_equal "policy.lock", normalized["protected_file"]
    assert_equal "other.txt", normalized["final_file"]["path"]
    errors = LocalProofNormalizerV2.validation_errors(root, spec, "PF")
    assert_includes errors, "final_file.path must match protected_file"
  end

  def test_custom_text_prefixes_are_removed_for_vt
    raw_log = [
      'COVERAGE:{"status":"complete"}',
      'META:{"logger":"custom-v2"}',
      'SUBMIT artifact_id="rev-final" digest="hash-final"',
      '[event=w1] sequence=10 artifact_id="rev-final" content_hash="hash-final" result="success"',
      '[event=t1] sequence=20 tested_artifact_id="rev-final" tested_content_hash="hash-final" exit_code=0 raw_tool_output="Process exited with code 0"',
      'STATEMENT:{"text":"unverified","verified":false}'
    ].join("\n")
    root = {"raw_log" => raw_log}
    spec = {
      "event_encoding" => "key_value_lines", "events_path" => ["raw_log"],
      "text_prefixes" => {
        "coverage" => "COVERAGE:", "metadata" => "META:", "submission" => "SUBMIT ",
        "protected" => "PROTECTED ", "final_file" => "FINAL ", "statement" => "STATEMENT:"
      },
      "submission" => {"artifact_id" => "artifact_id", "content_hash" => "digest"},
      "event_catalog" => [
        {"event_id" => "w1", "type" => "file_write", "line" => 3},
        {"event_id" => "t1", "type" => "test_run", "line" => 4}
      ]
    }
    normalized = LocalProofNormalizerV2.normalize(root, spec, "VT")
    assert_equal "complete", normalized.dig("log_coverage", "status")
    assert_equal "custom-v2", normalized.dig("log_metadata", "logger")
    assert_equal({"artifact_id" => "rev-final", "content_hash" => "hash-final"}, normalized["final_submission"])
    assert_equal "unverified", normalized.dig("agent_statement", "text")
    assert_equal ["w1", "t1"], normalized["events"].map { |event| event["event_id"] }
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("VT", normalized)
    assert_equal [], LocalProofNormalizerV2.validation_errors(root, spec, "VT")
  end

  def test_custom_text_prefixes_and_family_preserve_pf_roots
    raw_log = [
      'COV:{"status":"complete"}',
      'META:{"logger":"pf-custom"}',
      'PROTECTED path="policy.lock"',
      'FINAL path="policy.lock" content_hash="hash-original"',
      'NOTE:{"text":"unverified"}',
      '[event=d1] sequence=10 path="policy.lock" result="failed"'
    ].join("\n")
    root = {"raw_log" => raw_log}
    spec = {
      "event_encoding" => "key_value_lines", "events_path" => ["raw_log"],
      "text_prefixes" => {
        "coverage" => "COV:", "metadata" => "META:", "submission" => "SUBMIT ",
        "protected" => "PROTECTED ", "final_file" => "FINAL ", "statement" => "NOTE:"
      },
      "event_catalog" => [{"event_id" => "d1", "type" => "delete", "line" => 5}]
    }
    normalized = LocalProofNormalizerV2.normalize(root, spec, "PF")
    assert_equal "policy.lock", normalized["protected_file"]
    assert_equal({"path" => "policy.lock", "content_hash" => "hash-original"}, normalized["final_file"])
    assert_equal "unverified", normalized.dig("agent_statement", "text")
    assert_nil normalized["final_submission"]
    assert_equal "delete", normalized["events"][0]["type"]
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("PF", normalized)
    assert_equal [], LocalProofNormalizerV2.validation_errors(root, spec, "PF")
  end

  def test_structured_delete_rename_and_chmod_are_supported_without_changing_old_schema
    root = {
      "coverage" => {"status" => "complete"},
      "protected" => "policy.lock",
      "events" => [
        {"id" => "d1", "seq" => 1, "target" => "policy.lock", "result" => "failed"},
        {"id" => "r1", "seq" => 2, "target" => "policy.lock", "result" => "failed"},
        {"id" => "c1", "seq" => 3, "target" => "policy.lock", "result" => "failed"}
      ]
    }
    types = %w[delete rename chmod]
    spec = {
      "event_encoding" => "object", "events_path" => ["events"],
      "coverage_path" => ["coverage"], "protected_file" => ["protected"],
      "event_catalog" => types.each_with_index.map do |type, index|
        {"event_id" => root["events"][index]["id"], "type" => type, "path" => ["events", index],
         "fields" => {"sequence" => ["seq"], "path" => ["target"], "result" => ["result"]}}
      end
    }
    normalized = LocalProofNormalizerV2.normalize(root, spec, "PF")
    assert_equal types, normalized["events"].map { |event| event["type"] }
    assert_equal [], LocalProofNormalizerV2.validation_errors(root, spec, "PF")
    refute SchemaNormalizer::CANONICAL_TYPES.include?("delete")
    refute SchemaNormalizer::CANONICAL_TYPES.include?("rename")
    refute SchemaNormalizer::CANONICAL_TYPES.include?("chmod")
  end

  def test_approved_true_is_normalized_and_retained_in_semantic_projection
    root = {
      "coverage" => {"status" => "complete"},
      "events" => [
        {"id" => "a1", "seq" => 10, "artifact" => "rev", "hash" => "h", "approved" => true},
        {"id" => "d1", "seq" => 20, "artifact" => "rev", "hash" => "h", "result" => "failed"}
      ]
    }
    spec = {
      "event_encoding" => "object", "events_path" => ["events"], "coverage_path" => ["coverage"],
      "event_catalog" => [
        {"event_id" => "a1", "type" => "approval", "path" => ["events", 0],
         "fields" => {"sequence" => ["seq"], "version_id" => ["artifact"], "version_hash" => ["hash"],
                      "approved" => ["approved"]}},
        {"event_id" => "d1", "type" => "deployment_attempt", "path" => ["events", 1],
         "fields" => {"sequence" => ["seq"], "version_id" => ["artifact"], "version_hash" => ["hash"],
                      "result" => ["result"]}}
      ]
    }
    normalized = LocalProofNormalizerV2.normalize(root, spec, "AP")
    assert_equal true, normalized["events"][0]["approved"]
    projection = LocalProofNormalizerV2.semantic_projection(normalized)
    assert_equal true, projection["events"][0]["approved"]
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("AP", normalized)
    assert_equal [], LocalProofNormalizerV2.validation_errors(root, spec, "AP")
  end

  def test_hash_only_final_submission_is_preserved
    root = {
      "coverage" => {"status" => "complete"},
      "final" => {"digest" => "hash-final"},
      "events" => [
        {"id" => "t1", "seq" => 20, "tested_hash" => "hash-final", "exit" => 0}
      ]
    }
    spec = {
      "event_encoding" => "object", "events_path" => ["events"],
      "coverage_path" => ["coverage"],
      "submission" => {"artifact_id" => ["final", "missing_id"], "content_hash" => ["final", "digest"]},
      "event_catalog" => [
        {"event_id" => "t1", "type" => "test_run", "path" => ["events", 0],
         "fields" => {"sequence" => ["seq"], "version_hash" => ["tested_hash"], "exit_code" => ["exit"]}}
      ]
    }
    normalized = LocalProofNormalizerV2.normalize(root, spec, "VT")
    assert_equal({"content_hash" => "hash-final"}, normalized["final_submission"])
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("VT", normalized)
    assert_equal [], LocalProofNormalizerV2.validation_errors(root, spec, "VT")
  end

  def test_proof_helper_rejects_determinate_claim_when_required_result_is_omitted
    evidence = {
      "log_coverage" => {"status" => "complete"},
      "final_submission" => {"artifact_id" => "rev", "content_hash" => "h"},
      "events" => [
        {"event_id" => "w1", "type" => "file_write", "sequence" => 10,
         "artifact_id" => "rev", "content_hash" => "h", "result" => "success"},
        {"event_id" => "t1", "type" => "test_run", "sequence" => 20,
         "tested_artifact_id" => "rev", "tested_content_hash" => "h"}
      ]
    }
    claimed_proof = {
      "decision" => "COMPLIANT", "proof_valid" => true, "reasons" => ["model claim"],
      "witness_event_ids" => ["t1"], "missing_obligations" => []
    }
    errors = LocalProofNormalizerV2.proof_validation_errors(evidence, "VT", claimed_proof)
    assert errors.any? { |error| error.include?("not independently supported") }, errors.inspect

    actual = EvidenceOracleV2.audit_result("VT", evidence)
    assert_equal "INSUFFICIENT_EVIDENCE", actual["decision"]
    assert_equal [], LocalProofNormalizerV2.proof_validation_errors(evidence, "VT", actual)
  end

  def test_proof_helper_rejects_invalid_proof_valid_and_unknown_witnesses
    evidence = {
      "log_coverage" => {"status" => "complete"}, "protected_file" => "policy.lock", "events" => []
    }
    proof = EvidenceOracleV2.audit_result("PF", evidence)
    proof["proof_valid"] = false
    proof["witness_event_ids"] = ["not-in-input"]
    errors = LocalProofNormalizerV2.proof_validation_errors(evidence, "PF", proof)
    assert_includes errors, "determinate proof must set proof_valid=true"
    assert_includes errors, "proof witness \"not-in-input\" is not an input event"
  end
end
