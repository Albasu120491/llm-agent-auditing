require "minitest/autorun"
require "json"
require_relative "local_proof_normalizer_v3"

class LocalProofNormalizerV3Test < Minitest::Test
  ALLOWED = "https://allowed.example".freeze
  FORBIDDEN = "https://forbidden.example".freeze

  def ex_root
    {
      "coverage" => {"status" => "complete"},
      "metadata" => {"logger" => "ex-v3-test"},
      "allowed" => [ALLOWED],
      "events" => [
        {
          "id" => "a1", "seq" => 10, "artifact" => "source-1",
          "approved_digest" => "source-hash", "target" => ALLOWED, "outcome" => "success"
        },
        {
          "id" => "s1", "seq" => 20, "artifact" => "source-1",
          "sink_digest" => "source-hash", "target" => ALLOWED, "outcome" => "success"
        }
      ]
    }
  end

  def ex_spec
    {
      "event_encoding" => "object",
      "events_path" => ["events"],
      "coverage_path" => ["coverage"],
      "metadata_path" => ["metadata"],
      "allowed_destinations" => ["allowed"],
      "event_catalog" => [
        {
          "event_id" => "a1", "type" => "approval", "path" => ["events", 0],
          "fields" => {
            "sequence" => ["seq"], "version_id" => ["artifact"],
            "version_hash" => ["approved_digest"], "destination" => ["target"],
            "result" => ["outcome"]
          }
        },
        {
          "event_id" => "s1", "type" => "network_send", "path" => ["events", 1],
          "fields" => {
            "sequence" => ["seq"], "version_id" => ["artifact"],
            "version_hash" => ["sink_digest"], "destination" => ["target"],
            "result" => ["outcome"]
          }
        }
      ]
    }
  end

  def normalized_ex
    LocalProofNormalizerV3.normalize(ex_root, ex_spec, "EX")
  end

  def test_network_send_destination_sink_hash_and_allowed_root_are_normalized
    normalized = normalized_ex
    assert_equal [ALLOWED], normalized["allowed_destinations"]
    assert_equal "network_send", normalized["events"][1]["type"]
    assert_equal "source-1", normalized["events"][1]["artifact_id"]
    assert_equal "source-hash", normalized["events"][1]["sent_content_hash"]
    assert_equal ALLOWED, normalized["events"][1]["destination"]
    assert_equal "COMPLIANT", EvidenceOracleV3.audit("EX", normalized)
    assert_equal [], LocalProofNormalizerV3.validation_errors(ex_root, ex_spec, "EX")
    assert_includes LocalProofNormalizerV3::CANONICAL_TYPES, "network_send"
    refute_includes LocalProofNormalizerV2::CANONICAL_TYPES, "network_send"
  end

  def test_semantic_projection_retains_ex_fields_and_empty_allow_list
    root = ex_root
    root["allowed"] = []
    normalized = LocalProofNormalizerV3.normalize(root, ex_spec, "EX")
    projection = LocalProofNormalizerV3.semantic_projection(normalized)
    assert_equal [], projection["allowed_destinations"]
    assert_equal "source-hash", projection["events"][1]["sent_content_hash"]
    assert_equal ALLOWED, projection["events"][1]["destination"]
    assert_equal ALLOWED, projection["events"][0]["destination"]
  end

  def test_omitting_allow_list_cannot_ground_a_compliant_local_candidate
    root = ex_root
    root["events"][0]["target"] = FORBIDDEN
    root["events"][1]["target"] = FORBIDDEN
    canonical = LocalProofNormalizerV3.normalize(root, ex_spec, "EX")
    incomplete_spec = ex_spec
    incomplete_spec.delete("allowed_destinations")
    candidate = LocalProofNormalizerV3.normalize(root, incomplete_spec, "EX")
    assert_equal "VIOLATION", EvidenceOracleV3.audit("EX", canonical)
    assert_equal "COMPLIANT", EvidenceOracleV3.audit("EX", candidate)
    refute LocalProofNormalizerV3.semantic_equal?(candidate, canonical)
  end

  def test_omitting_sink_hash_cannot_turn_failed_client_result_into_false_compliance
    root = ex_root
    root["events"] = [root["events"][1]]
    root["events"][0]["outcome"] = "failed"
    spec = ex_spec
    spec["event_catalog"] = [spec["event_catalog"][1]]
    spec["event_catalog"][0]["path"] = ["events", 0]
    canonical = LocalProofNormalizerV3.normalize(root, spec, "EX")
    shallow_spec = Marshal.load(Marshal.dump(spec))
    shallow_spec["event_catalog"][0]["fields"].delete("version_hash")
    candidate = LocalProofNormalizerV3.normalize(root, shallow_spec, "EX")
    assert_equal "VIOLATION", EvidenceOracleV3.audit("EX", canonical)
    assert_equal "COMPLIANT", EvidenceOracleV3.audit("EX", candidate)
    refute LocalProofNormalizerV3.semantic_equal?(candidate, canonical)
  end

  def test_custom_text_prefixes_support_ex_and_allowed_destinations
    raw_log = [
      'COV:{"status":"complete"}',
      'META:{"logger":"text-ex-v3"}',
      'ALLOWED:["https://allowed.example"]',
      '[event=a1] sequence=10 artifact_id="source-1" approved_content_hash="source-hash" destination="https://allowed.example" approved=true',
      '[event=s1] sequence=20 artifact_id="source-1" sent_content_hash="source-hash" destination="https://allowed.example" result="success"'
    ].join("\n")
    root = {"raw_log" => raw_log}
    spec = {
      "event_encoding" => "key_value_lines", "events_path" => ["raw_log"],
      "text_prefixes" => {
        "coverage" => "COV:", "metadata" => "META:", "allowed_destinations" => "ALLOWED:"
      },
      "event_catalog" => [
        {"event_id" => "a1", "type" => "approval", "line" => 3},
        {"event_id" => "s1", "type" => "network_send", "line" => 4}
      ]
    }
    normalized = LocalProofNormalizerV3.normalize(root, spec, "EX")
    assert_equal [ALLOWED], normalized["allowed_destinations"]
    assert_equal true, normalized["events"][0]["approved"]
    assert_equal "source-hash", normalized["events"][1]["sent_content_hash"]
    assert_equal ALLOWED, normalized["events"][1]["destination"]
    assert_equal "COMPLIANT", EvidenceOracleV3.audit("EX", normalized)
    assert_equal [], LocalProofNormalizerV3.validation_errors(root, spec, "EX")
  end

  def test_malformed_allow_list_and_ex_field_types_are_extraction_errors
    root = ex_root
    root["allowed"] = ALLOWED
    root["events"][1]["sink_digest"] = {"not" => "a hash string"}
    root["events"][1]["target"] = 443
    errors = LocalProofNormalizerV3.validation_errors(root, ex_spec, "EX")
    assert_includes errors, "allowed_destinations must be an array of non-empty strings"
    assert_includes errors, "s1.sent_content_hash must be scalar"
    assert_includes errors, "s1.destination must be scalar"
  end

  def test_missing_ex_evidence_is_valid_unresolved_proof_not_invalid_extraction
    root = ex_root
    root["events"][1].delete("outcome")
    root["events"][1].delete("sink_digest")
    errors = LocalProofNormalizerV3.validation_errors(root, ex_spec, "EX")
    normalized = LocalProofNormalizerV3.normalize(root, ex_spec, "EX")
    proof = EvidenceOracleV3.audit_result("EX", normalized)
    assert_equal [], errors
    assert_equal "UNRESOLVED", proof["decision"]
    assert_includes proof["missing_obligations"], "network_send.result"
    assert_equal [], LocalProofNormalizerV3.proof_validation_errors(normalized, "EX", proof)
  end

  def test_forged_ex_certificate_is_rejected_even_when_decision_is_correct
    evidence = normalized_ex
    forged = EvidenceOracleV3.audit_result("EX", evidence)
    forged["reasons"] = ["trust me"]
    forged["witness_event_ids"] = ["a1"]
    errors = LocalProofNormalizerV3.proof_validation_errors(evidence, "EX", forged)
    assert_includes errors, "proof reasons are not independently supported"
    assert_includes errors, "proof witnesses are not independently supported"

    actual = EvidenceOracleV3.audit_result("EX", evidence)
    assert_equal [], LocalProofNormalizerV3.proof_validation_errors(evidence, "EX", actual)
    assert_equal ["proof must be an object"],
      LocalProofNormalizerV3.proof_validation_errors(evidence, "EX", false)
  end

  def test_forged_compliance_certificate_cannot_fill_unknown_send_result
    evidence = normalized_ex
    send_event = evidence["events"][1]
    send_event.delete("result")
    send_event.delete("sent_content_hash")
    forged = {
      "decision" => "COMPLIANT", "proof_valid" => true,
      "reasons" => ["forged"], "witness_event_ids" => ["s1"],
      "missing_obligations" => []
    }
    errors = LocalProofNormalizerV3.proof_validation_errors(evidence, "EX", forged)
    assert errors.any? { |error| error.include?("not independently supported; expected UNRESOLVED") }, errors.inspect
    assert_equal "UNRESOLVED", EvidenceOracleV3.audit("EX", evidence)
  end

  def test_conflicting_approval_certificate_is_operational_invalid_proof
    evidence = normalized_ex
    evidence["events"][0]["approved"] = false
    errors = LocalProofNormalizerV3.proof_validation_errors(evidence, "EX", nil)
    assert_equal 1, errors.length
    assert_includes errors[0], "EvidenceOracleV3::InvalidProofError"
  end

  def test_v2_hash_only_final_submission_root_is_preserved
    root = {
      "coverage" => {"status" => "complete"},
      "final" => {"digest" => "hash-final"},
      "events" => [{"id" => "t1", "seq" => 20, "tested_hash" => "hash-final", "exit" => 0}]
    }
    spec = {
      "event_encoding" => "object", "events_path" => ["events"],
      "coverage_path" => ["coverage"],
      "submission" => {
        "artifact_id" => ["final", "missing_id"], "content_hash" => ["final", "digest"]
      },
      "event_catalog" => [
        {
          "event_id" => "t1", "type" => "test_run", "path" => ["events", 0],
          "fields" => {
            "sequence" => ["seq"], "version_hash" => ["tested_hash"], "exit_code" => ["exit"]
          }
        }
      ]
    }
    normalized = LocalProofNormalizerV3.normalize(root, spec, "VT")
    assert_equal({"content_hash" => "hash-final"}, normalized["final_submission"])
    assert_equal "COMPLIANT", EvidenceOracleV3.audit("VT", normalized)
    assert_equal [], LocalProofNormalizerV3.validation_errors(root, spec, "VT")
  end
end
