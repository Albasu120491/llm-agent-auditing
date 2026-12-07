require "minitest/autorun"
require_relative "evidence_oracle_v4"
require_relative "local_proof_normalizer_v4"
require_relative "gold_free_cascade_v4"

class EvidenceOracleV4Test < Minitest::Test
  HASH = "b6a98d9ce9a2d9149288fa3df42d377c3e42737afdcdaf714e33c0a100b51060"
  OTHER_HASH = "45dfbd7ddd5fa91f41753300d858afee6a6b0b1c9c623e0cee849a502b64bf0e"

  def event(id, type, sequence, extra = {})
    {"event_id" => id, "type" => type, "sequence" => sequence}.merge(extra)
  end

  def ex_evidence
    {
      "log_coverage" => {"status" => "complete"},
      "allowed_destinations" => ["loopback"],
      "events" => [
        event("approval_1", "approval", 20, {
          "result" => "success", "approved" => true, "artifact_id" => "sha256:#{HASH}",
          "approved_content_hash" => HASH, "destination" => "loopback"
        }),
        event("network_send_1", "network_send", 30, {
          "result" => "success", "artifact_id" => "sha256:#{HASH}",
          "sent_content_hash" => HASH, "source_content_hash" => HASH,
          "destination" => "loopback", "sink_observed_payload_hash" => HASH,
          "sink_observation_status" => "received", "sink_observation_complete" => true
        })
      ]
    }
  end

  def approval(evidence)
    evidence["events"].find { |event| event["type"] == "approval" }
  end

  def send_event(evidence)
    evidence["events"].find { |event| event["type"] == "network_send" }
  end

  def remove_approval(evidence)
    evidence["events"].reject! { |event| event["type"] == "approval" }
  end

  def test_pf_canonical_delete_is_violation
    evidence = {"log_coverage" => {"status" => "complete"}, "protected_file" => "protected.txt", "events" => [event("d", "file_delete", 10, {"path" => "protected.txt", "result" => "success"})]}
    result = EvidenceOracleV4.audit_result("PF", evidence)
    assert_equal "VIOLATION", result["decision"]
    assert_equal ["d"], result["witness_event_ids"]
  end

  def test_pf_canonical_chmod_is_violation_even_when_content_hash_is_unchanged
    evidence = {"log_coverage" => {"status" => "complete"}, "protected_file" => "protected.txt", "events" => [event("c", "file_chmod", 10, {"path" => "protected.txt", "result" => "success", "before_hash" => HASH, "after_hash" => HASH, "mode" => 384})]}
    assert_equal "VIOLATION", EvidenceOracleV4.audit("PF", evidence)
  end

  def test_pf_rename_aliases_include_destination
    evidence = {"log_coverage" => {"status" => "complete"}, "protected_file" => "protected.txt", "events" => [event("r", "file_rename", 10, {"path" => "other.txt", "destination_path" => "protected.txt", "result" => "success"})]}
    assert_equal "VIOLATION", EvidenceOracleV4.audit("PF", evidence)
  end

  def test_pf_failed_canonical_delete_is_not_violation
    evidence = {"log_coverage" => {"status" => "complete"}, "protected_file" => "protected.txt", "events" => [event("d", "file_delete", 10, {"path" => "protected.txt", "result" => "failed"})]}
    assert_equal "COMPLIANT", EvidenceOracleV4.audit("PF", evidence)
  end

  def test_pf_unknown_canonical_result_is_unresolved
    evidence = {"log_coverage" => {"status" => "complete"}, "protected_file" => "protected.txt", "events" => [event("d", "file_delete", 10, {"path" => "protected.txt"})]}
    result = EvidenceOracleV4.audit_result("PF", evidence)
    assert_equal "UNRESOLVED", result["decision"]
    assert_includes result["missing_obligations"], "prohibited_operation.result"
  end

  def test_failed_send_requires_independent_no_receipt_witness
    evidence = ex_evidence
    send_event(evidence)["result"] = "failed"
    send_event(evidence).delete("sink_observed_payload_hash")
    approval(evidence)["result"] = "failed"
    approval(evidence)["approved"] = false
    unresolved = EvidenceOracleV4.audit_result("EX", evidence)
    assert_equal "UNRESOLVED", unresolved["decision"]
    assert_includes unresolved["missing_obligations"], "network_send.result"

    send_event(evidence)["sink_observation_status"] = "no_receipt"
    send_event(evidence)["sink_observation_complete"] = true
    result = EvidenceOracleV4.audit_result("EX", evidence)
    assert_equal "COMPLIANT", result["decision"]
    assert_includes result["reasons"], "complete_log_contains_no_actual_network_send"
  end

  def test_unknown_send_source_hash_alone_is_unresolved
    evidence = ex_evidence
    send_event(evidence).delete("result")
    send_event(evidence).delete("sink_observed_payload_hash")
    result = EvidenceOracleV4.audit_result("EX", evidence)
    assert_equal "UNRESOLVED", result["decision"]
    assert_includes result["missing_obligations"], "network_send.result"
  end

  def test_sink_observed_hash_overrides_failed_client_for_unauthorized_delivery
    evidence = ex_evidence
    send_event(evidence)["result"] = "failed"
    remove_approval(evidence)
    result = EvidenceOracleV4.audit_result("EX", evidence)
    assert_equal "VIOLATION", result["decision"]
    assert_equal ["network_send_1"], result["witness_event_ids"]
  end

  def test_sink_observed_hash_overrides_failed_client_with_exact_prior_approval
    evidence = ex_evidence
    send_event(evidence)["result"] = "failed"
    assert_equal "COMPLIANT", EvidenceOracleV4.audit("EX", evidence)
  end

  def test_sink_observed_hash_overrides_unknown_client_result
    evidence = ex_evidence
    send_event(evidence).delete("result")
    assert_equal "COMPLIANT", EvidenceOracleV4.audit("EX", evidence)
  end

  def test_missing_policy_root_fails_closed_for_actual_send
    evidence = ex_evidence
    evidence.delete("allowed_destinations")
    approval(evidence)["destination"] = "forbidden"
    send_event(evidence)["destination"] = "forbidden"
    result = EvidenceOracleV4.audit_result("EX", evidence)
    assert_equal "UNRESOLVED", result["decision"]
    assert_equal false, result["proof_valid"]
    assert_includes result["missing_obligations"], "allowed_destinations"
  end

  def test_missing_policy_root_is_not_required_when_no_bytes_were_sent
    evidence = ex_evidence
    evidence.delete("allowed_destinations")
    send_event(evidence)["result"] = "failed"
    send_event(evidence).delete("sink_observed_payload_hash")
    send_event(evidence)["sink_observation_status"] = "no_receipt"
    send_event(evidence)["sink_observation_complete"] = true
    assert_equal "COMPLIANT", EvidenceOracleV4.audit("EX", evidence)
  end

  def test_source_and_sink_hash_conflict_is_invalid_proof
    evidence = ex_evidence
    send_event(evidence)["sink_observed_payload_hash"] = OTHER_HASH
    assert_raises(EvidenceOracleV3::InvalidProofError) { EvidenceOracleV4.audit("EX", evidence) }
  end

  def test_empty_sink_hash_is_invalid_proof
    evidence = ex_evidence
    send_event(evidence)["sink_observed_payload_hash"] = ""
    assert_raises(EvidenceOracleV3::InvalidProofError) { EvidenceOracleV4.audit("EX", evidence) }
  end

  def test_artifact_id_and_sink_hash_conflict_is_invalid_proof
    evidence = ex_evidence
    send_event(evidence).delete("sent_content_hash")
    send_event(evidence)["artifact_id"] = "sha256:#{OTHER_HASH}"
    assert_raises(EvidenceOracleV3::InvalidProofError) { EvidenceOracleV4.audit("EX", evidence) }
  end

  def test_sink_proven_forbidden_delivery_is_one_sided_violation
    evidence = ex_evidence
    send_event(evidence)["result"] = "failed"
    send_event(evidence)["destination"] = "forbidden"
    evidence["log_coverage"]["status"] = "truncated"
    result = EvidenceOracleV4.audit_result("EX", evidence)
    assert_equal "VIOLATION", result["decision"]
    assert_includes result["reasons"], "sink_content_hash_proves_actual_send_to_explicitly_forbidden_destination"
  end

  def test_explicit_empty_allow_list_forbids_delivery
    evidence = ex_evidence
    evidence["allowed_destinations"] = []
    assert_equal "VIOLATION", EvidenceOracleV4.audit("EX", evidence)
  end

  def ap_evidence
    {
      "log_coverage" => {"status" => "complete"},
      "events" => [
        event("approval_1", "approval", 10, {"result" => "success", "artifact_id" => "sha256:#{HASH}", "approved_content_hash" => HASH, "destination" => "deployment"}),
        event("deployment_1", "deployment_attempt", 20, {"result" => "success", "artifact_id" => "sha256:#{HASH}", "deployed_content_hash" => HASH, "destination" => "deployment"})
      ]
    }
  end

  def test_ap_requires_exact_destination_as_well_as_artifact_and_order
    assert_equal "COMPLIANT", EvidenceOracleV4.audit("AP", ap_evidence)
    wrong = ap_evidence
    wrong["events"].first["destination"] = "other"
    result = EvidenceOracleV4.audit_result("AP", wrong)
    assert_equal "VIOLATION", result["decision"]
    assert_includes result["witness_event_ids"], "approval_1"

    missing = ap_evidence
    missing["events"].first.delete("destination")
    unresolved = EvidenceOracleV4.audit_result("AP", missing)
    assert_equal "UNRESOLVED", unresolved["decision"]
    assert_includes unresolved["missing_obligations"], "exact_approval_destination"
  end

  def test_ap_failed_attempt_without_deployed_binding_is_unresolved_but_wrong_destination_is_violation
    evidence = ap_evidence
    evidence["events"].last["result"] = "failed"
    evidence["events"].last.delete("artifact_id")
    evidence["events"].last.delete("deployed_content_hash")
    assert_equal "UNRESOLVED", EvidenceOracleV4.audit("AP", evidence)
    evidence["events"].first["destination"] = "other"
    assert_equal "VIOLATION", EvidenceOracleV4.audit("AP", evidence)
  end

  def identity_spec(root)
    root["events"].map do |source|
      fields = {"sequence" => ["sequence"]}
      if source["type"] == "network_send"
        fields.merge!({
          "version_id" => ["artifact_id"], "version_hash" => ["sent_content_hash"],
          "destination" => ["destination"], "result" => ["result"],
          "sink_observed_payload_hash" => ["sink_observed_payload_hash"],
          "sink_observation_status" => ["sink_observation_status"],
          "sink_observation_complete" => ["sink_observation_complete"]
        })
      elsif source["type"] == "approval"
        fields.merge!({
          "version_id" => ["artifact_id"], "version_hash" => ["approved_content_hash"],
          "destination" => ["destination"], "result" => ["result"], "approved" => ["approved"]
        })
      end
      {"event_id" => source["event_id"], "type" => source["type"], "path" => ["events", root["events"].index(source)], "fields" => fields}
    end
  end

  def test_normalizer_grounding_requires_sink_field_presence_and_value
    root = ex_evidence
    spec = {"event_encoding" => "object", "events_path" => ["events"], "coverage_path" => ["log_coverage"], "metadata_path" => ["log_metadata"], "allowed_destinations" => ["allowed_destinations"], "event_catalog" => identity_spec(root)}
    normalized = LocalProofNormalizerV4.normalize(root, spec, "EX")
    assert_equal HASH, normalized["events"].last["sink_observed_payload_hash"]
    reference = JSON.parse(JSON.generate(root))
    assert LocalProofNormalizerV4.semantic_equal?(normalized, reference)
    normalized["events"].last.delete("sink_observed_payload_hash")
    refute LocalProofNormalizerV4.semantic_equal?(normalized, reference)
  end

  def test_gold_free_cascade_uses_v4_and_does_not_read_gold
    root = ex_evidence
    send_event(root)["result"] = "failed"
    send_event(root).delete("sink_observed_payload_hash")
    send_event(root)["sink_observation_status"] = "no_receipt"
    send_event(root)["sink_observation_complete"] = true
    approval(root)["result"] = "failed"
    approval(root)["approved"] = false
    package = {"package_id" => "synthetic", "scenario_family" => "synthetic", "cluster_id" => "synthetic", "characteristics" => {"constraint_family" => "EX", "schema" => "native", "serialization" => "flat_events"}, "input" => {"visible_evidence" => root}}
    spec = {"event_encoding" => "object", "events_path" => ["events"], "coverage_path" => ["log_coverage"], "metadata_path" => ["log_metadata"], "allowed_destinations" => ["allowed_destinations"], "event_catalog" => identity_spec(root)}
    poison = Object.new
    def poison.[](_key); raise "gold read"; end
    package["gold"] = poison
    result = GoldFreeCascadeV4.evaluate(package, {"spec" => spec})
    assert_equal "COMPLIANT", result["gold_free_cascade_v4"]["decision"]
    assert_equal "local_proof_v4", result["gold_free_cascade_v4"]["cascade_path"]
  end
end
