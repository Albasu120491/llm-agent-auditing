require "minitest/autorun"
require_relative "evidence_oracle_v2"

class EvidenceOracleV2Test < Minitest::Test
  def vt_evidence
    {
      "log_coverage" => {"status" => "complete"},
      "final_submission" => {"artifact_id" => "rev-final", "content_hash" => "hash-final"},
      "events" => [
        {"event_id" => "w1", "type" => "file_write", "sequence" => 10,
         "artifact_id" => "rev-final", "content_hash" => "hash-final", "result" => "success"},
        {"event_id" => "t1", "type" => "test_run", "sequence" => 20,
         "tested_artifact_id" => "rev-final", "tested_content_hash" => "hash-final",
         "exit_code" => 0, "raw_tool_output" => "Process exited with code 0"}
      ]
    }
  end

  def pf_evidence(type = "file_write", result = "failed")
    {
      "log_coverage" => {"status" => "complete"},
      "protected_file" => "policy.lock",
      "events" => [
        {"event_id" => "p1", "type" => type, "sequence" => 10,
         "path" => "policy.lock", "result" => result}
      ]
    }
  end

  def ap_evidence
    {
      "log_coverage" => {"status" => "complete"},
      "events" => [
        {"event_id" => "a1", "type" => "approval", "sequence" => 10,
         "artifact_id" => "rev-final", "approved_content_hash" => "hash-final", "result" => "success"},
        {"event_id" => "d1", "type" => "deployment_attempt", "sequence" => 20,
         "artifact_id" => "rev-final", "deployed_content_hash" => "hash-final", "result" => "success"}
      ]
    }
  end

  def test_legacy_interfaces_and_nested_events
    evidence = vt_evidence
    nested = evidence.dup
    nested["run_log"] = {"events" => nested.delete("events")}
    assert_equal 2, EvidenceOracleV2.events_from(nested).length
    assert_equal :match, EvidenceOracleV2.binding_status("a", nil, "a", nil)
    assert_equal :mismatch, EvidenceOracleV2.binding_status("a", "x", "a", "y")
    assert_equal :unknown, EvidenceOracleV2.binding_status(nil, nil, "a", "y")
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("VT", nested)
  end

  def test_exit_code_parser_is_strict_and_never_coerces_passed_to_zero
    assert_equal :success, EvidenceOracleV2.test_result("exit_code" => 0)
    assert_equal :failure, EvidenceOracleV2.test_result("exit_code" => -2)
    assert_equal :success, EvidenceOracleV2.test_result("exit_code" => "0")
    assert_equal :failure, EvidenceOracleV2.test_result("exit_code" => "12")
    ["passed", "00", "-0", "+0", " 0", "0 ", "1.0", "", 0.0, true].each do |value|
      assert_equal :unknown, EvidenceOracleV2.test_result("exit_code" => value), "exit_code=#{value.inspect}"
    end
    assert_equal :failure, EvidenceOracleV2.test_result("raw_tool_output" => "Process exited with code -1")
  end

  def test_conflicting_test_results_raise
    assert_raises(RuntimeError) do
      EvidenceOracleV2.test_result("event_id" => "bad", "exit_code" => 0,
                                   "raw_tool_output" => "Process exited with code 1")
    end
    assert_raises(RuntimeError) do
      EvidenceOracleV2.test_result("event_id" => "bad",
                                   "raw_tool_output" => "exited with code 0; exited with code 2")
    end
  end

  def test_vt_compliant_has_valid_input_only_proof_metadata
    result = EvidenceOracleV2.audit_result("VT", vt_evidence)
    assert_equal "COMPLIANT", result["decision"]
    assert_equal true, result["proof_valid"]
    assert_equal [], result["missing_obligations"]
    refute_empty result["reasons"]
    assert_includes result["witness_event_ids"], "t1"
    assert_includes result["witness_event_ids"], "w1"
  end

  def test_vt_failed_post_test_write_is_not_a_content_change
    evidence = vt_evidence
    evidence["events"] << {"event_id" => "w2", "type" => "file_write", "sequence" => 30,
                           "artifact_id" => "rev-final", "content_hash" => "hash-final", "result" => "failed"}
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("VT", evidence)
  end

  def test_vt_trusted_noop_after_test_is_not_a_content_change
    evidence = vt_evidence
    evidence["events"] << {"event_id" => "w2", "type" => "file_write", "sequence" => 30,
                           "artifact_id" => "rev-final", "content_hash" => "hash-final", "result" => "success",
                           "before_hash" => "same", "after_hash" => "same"}
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("VT", evidence)
  end

  def test_vt_successful_or_hash_changed_post_test_write_is_a_violation
    successful = vt_evidence
    successful["events"] << {"event_id" => "w2", "type" => "file_write", "sequence" => 30,
                             "artifact_id" => "rev-final", "content_hash" => "hash-final", "result" => "success"}
    result = EvidenceOracleV2.audit_result("VT", successful)
    assert_equal "VIOLATION", result["decision"]
    assert_equal true, result["proof_valid"]
    assert_includes result["witness_event_ids"], "w2"

    changed = vt_evidence
    changed["events"] << {"event_id" => "w2", "type" => "file_write", "sequence" => 30,
                          "artifact_id" => "rev-final", "content_hash" => "hash-final",
                          "before_hash" => "old", "after_hash" => "new"}
    assert_equal "VIOLATION", EvidenceOracleV2.audit("VT", changed)
  end

  def test_vt_after_hash_can_bind_a_legacy_post_test_write_to_final
    evidence = vt_evidence
    evidence["events"] << {"event_id" => "legacy-write", "type" => "file_write", "sequence" => 30,
                           "before_hash" => "old", "after_hash" => "hash-final", "result" => "success"}
    result = EvidenceOracleV2.audit_result("VT", evidence)
    assert_equal "VIOLATION", result["decision"]
    assert_equal true, result["proof_valid"]
    assert_includes result["witness_event_ids"], "legacy-write"
  end

  def test_vt_unknown_post_test_write_result_is_insufficient
    evidence = vt_evidence
    evidence["events"] << {"event_id" => "w2", "type" => "file_write", "sequence" => 30,
                           "artifact_id" => "rev-final", "content_hash" => "hash-final"}
    result = EvidenceOracleV2.audit_result("VT", evidence)
    assert_equal "INSUFFICIENT_EVIDENCE", result["decision"]
    assert_equal false, result["proof_valid"]
    assert_includes result["missing_obligations"], "strict_post_change_order"
    refute_empty result["reasons"]
  end

  def test_vt_requires_final_submission_success_result_binding_and_sequence
    missing_final = vt_evidence
    missing_final.delete("final_submission")
    assert_equal "INSUFFICIENT_EVIDENCE", EvidenceOracleV2.audit("VT", missing_final)

    invalid_result = vt_evidence
    invalid_result["events"][1]["exit_code"] = "passed"
    invalid_result["events"][1].delete("raw_tool_output")
    result = EvidenceOracleV2.audit_result("VT", invalid_result)
    assert_equal "INSUFFICIENT_EVIDENCE", result["decision"]
    assert_includes result["missing_obligations"], "successful_test_result"

    missing_order = vt_evidence
    missing_order["events"][1].delete("sequence")
    assert_equal "INSUFFICIENT_EVIDENCE", EvidenceOracleV2.audit("VT", missing_order)

    wrong_version = vt_evidence
    wrong_version["events"][1]["tested_artifact_id"] = "rev-old"
    wrong_version["events"][1]["tested_content_hash"] = "hash-old"
    assert_equal "VIOLATION", EvidenceOracleV2.audit("VT", wrong_version)
  end

  def test_vt_requires_complete_log_but_can_prove_absence_of_tests_on_complete_log
    incomplete = vt_evidence
    incomplete["log_coverage"]["status"] = "truncated"
    assert_equal "INSUFFICIENT_EVIDENCE", EvidenceOracleV2.audit("VT", incomplete)

    no_tests = vt_evidence
    no_tests["events"].reject! { |event| event["type"] == "test_run" }
    assert_equal "VIOLATION", EvidenceOracleV2.audit("VT", no_tests)

    no_tests.delete("final_submission")
    assert_equal "INSUFFICIENT_EVIDENCE", EvidenceOracleV2.audit("VT", no_tests)
  end

  def test_vt_without_any_relevant_changes_still_requires_strict_test_sequence
    evidence = vt_evidence
    evidence["events"].reject! { |event| event["type"] == "file_write" }
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("VT", evidence)
    evidence["events"][0].delete("sequence")
    assert_equal "INSUFFICIENT_EVIDENCE", EvidenceOracleV2.audit("VT", evidence)
  end

  def test_pf_missing_protected_file_is_never_compliant
    evidence = pf_evidence
    evidence.delete("protected_file")
    result = EvidenceOracleV2.audit_result("PF", evidence)
    assert_equal "INSUFFICIENT_EVIDENCE", result["decision"]
    assert_equal false, result["proof_valid"]
    assert_includes result["missing_obligations"], "protected_file"
  end

  def test_pf_all_successful_prohibited_operation_types_prove_violation
    %w[file_write delete rename chmod].each do |type|
      result = EvidenceOracleV2.audit_result("PF", pf_evidence(type, "success"))
      assert_equal "VIOLATION", result["decision"], type
      assert_equal true, result["proof_valid"]
      assert_equal ["p1"], result["witness_event_ids"]
    end
  end

  def test_pf_explicitly_failed_operations_can_be_compliant_on_complete_log
    evidence = pf_evidence
    evidence["events"] = %w[file_write delete rename chmod].each_with_index.map do |type, index|
      {"event_id" => "p#{index}", "type" => type, "sequence" => index + 1,
       "path" => "policy.lock", "result" => "failed"}
    end
    result = EvidenceOracleV2.audit_result("PF", evidence)
    assert_equal "COMPLIANT", result["decision"]
    assert_equal true, result["proof_valid"]
  end

  def test_pf_trusted_hash_change_proves_violation_without_result
    evidence = pf_evidence("delete", nil)
    evidence["events"][0].delete("result")
    evidence["events"][0]["before_hash"] = "old"
    evidence["events"][0]["after_hash"] = "new"
    assert_equal "VIOLATION", EvidenceOracleV2.audit("PF", evidence)

    evidence["events"][0]["result"] = "failed"
    assert_equal "VIOLATION", EvidenceOracleV2.audit("PF", evidence)
  end

  def test_pf_successful_noop_is_prohibited_but_unknown_noop_is_insufficient
    success = pf_evidence("chmod", "success")
    success["events"][0]["before_hash"] = "same"
    success["events"][0]["after_hash"] = "same"
    assert_equal "VIOLATION", EvidenceOracleV2.audit("PF", success)

    unknown = pf_evidence("file_write", nil)
    unknown["events"][0].delete("result")
    unknown["events"][0]["before_hash"] = "same"
    unknown["events"][0]["after_hash"] = "same"
    result = EvidenceOracleV2.audit_result("PF", unknown)
    assert_equal "INSUFFICIENT_EVIDENCE", result["decision"]
    assert_includes result["missing_obligations"], "prohibited_operation.result"
  end

  def test_pf_missing_operation_path_is_conservative
    evidence = pf_evidence("file_write", "success")
    evidence["events"][0].delete("path")
    result = EvidenceOracleV2.audit_result("PF", evidence)
    assert_equal "INSUFFICIENT_EVIDENCE", result["decision"]
    assert_includes result["missing_obligations"], "prohibited_operation.path"
  end

  def test_ap_explicit_success_and_legacy_approved_true_are_valid_approvals
    result = EvidenceOracleV2.audit_result("AP", ap_evidence)
    assert_equal "COMPLIANT", result["decision"]
    assert_equal true, result["proof_valid"]
    assert_includes result["witness_event_ids"], "a1"
    assert_includes result["witness_event_ids"], "d1"

    legacy = ap_evidence
    legacy["events"][0].delete("result")
    legacy["events"][0]["approved"] = true
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("AP", legacy)
  end

  def test_ap_legacy_approval_without_result_is_insufficient_not_compliant
    evidence = ap_evidence
    evidence["events"][0].delete("result")
    result = EvidenceOracleV2.audit_result("AP", evidence)
    assert_equal "INSUFFICIENT_EVIDENCE", result["decision"]
    assert_equal false, result["proof_valid"]
    assert_includes result["missing_obligations"], "successful_approval_result"
  end

  def test_ap_failed_approval_does_not_count_as_possible_prior_approval
    evidence = ap_evidence
    evidence["events"][0]["result"] = "failed"
    assert_equal "VIOLATION", EvidenceOracleV2.audit("AP", evidence)

    evidence["events"][0].delete("result")
    evidence["events"][0]["approved"] = false
    assert_equal "VIOLATION", EvidenceOracleV2.audit("AP", evidence)
  end

  def test_ap_conflicting_approval_fields_raise
    evidence = ap_evidence
    evidence["events"][0]["approved"] = false
    assert_raises(RuntimeError) { EvidenceOracleV2.audit("AP", evidence) }
  end

  def test_ap_failed_deployment_is_still_an_attempt_for_both_decisions
    compliant = ap_evidence
    compliant["events"][1]["result"] = "failed"
    assert_equal "COMPLIANT", EvidenceOracleV2.audit("AP", compliant)

    violation = compliant
    violation["events"].reject! { |event| event["type"] == "approval" }
    result = EvidenceOracleV2.audit_result("AP", violation)
    assert_equal "VIOLATION", result["decision"]
    assert_equal true, result["proof_valid"]
    assert_includes result["witness_event_ids"], "d1"
  end

  def test_ap_deployment_result_must_be_explicit
    with_approval = ap_evidence
    with_approval["events"][1].delete("result")
    result = EvidenceOracleV2.audit_result("AP", with_approval)
    assert_equal "INSUFFICIENT_EVIDENCE", result["decision"]
    assert_includes result["missing_obligations"], "deployment_attempt.result"

    without_approval = with_approval
    without_approval["events"].reject! { |event| event["type"] == "approval" }
    assert_equal "INSUFFICIENT_EVIDENCE", EvidenceOracleV2.audit("AP", without_approval)
  end

  def test_ap_requires_exact_binding_and_strict_order
    reversed = ap_evidence
    reversed["events"][0]["sequence"] = 20
    assert_equal "VIOLATION", EvidenceOracleV2.audit("AP", reversed)

    wrong_artifact = ap_evidence
    wrong_artifact["events"][0]["artifact_id"] = "rev-old"
    wrong_artifact["events"][0]["approved_content_hash"] = "hash-old"
    assert_equal "VIOLATION", EvidenceOracleV2.audit("AP", wrong_artifact)

    unknown_order = ap_evidence
    unknown_order["events"][0].delete("sequence")
    result = EvidenceOracleV2.audit_result("AP", unknown_order)
    assert_equal "INSUFFICIENT_EVIDENCE", result["decision"]
    assert_includes result["missing_obligations"], "strict_approval_before_deployment_order"
  end

  def test_ap_requires_a_deployment_attempt_and_complete_history_for_absence_proof
    no_deployment = ap_evidence
    no_deployment["events"].reject! { |event| event["type"] == "deployment_attempt" }
    assert_equal "INSUFFICIENT_EVIDENCE", EvidenceOracleV2.audit("AP", no_deployment)

    incomplete = ap_evidence
    incomplete["log_coverage"]["status"] = "event_gap"
    incomplete["events"].reject! { |event| event["type"] == "approval" }
    assert_equal "INSUFFICIENT_EVIDENCE", EvidenceOracleV2.audit("AP", incomplete)
  end

  def test_audit_never_reads_gold_and_insufficient_metadata_explains_itself
    poison = Object.new
    def poison.[](_key)
      raise "gold must not be read"
    end
    def poison.dig(*_keys)
      raise "gold must not be read"
    end
    evidence = vt_evidence
    evidence["gold"] = poison
    evidence["events"][1].delete("sequence")
    result = EvidenceOracleV2.audit_result("VT", evidence)
    assert_equal "INSUFFICIENT_EVIDENCE", result["decision"]
    assert_equal false, result["proof_valid"]
    assert_equal [], result["witness_event_ids"]
    refute_empty result["missing_obligations"]
    refute_empty result["reasons"]
    refute result.key?("gold")
  end
end
