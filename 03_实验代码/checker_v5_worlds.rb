# frozen_string_literal: true

require "json"
require "digest"
require "base64"
require_relative "checker_v5_labeler"

module CheckerV5Worlds
  PROTOCOL_VERSION = "checker_v5_finite_worlds.1.0"
  KINDS = ["VT", "PF", "AP", "EX"].freeze
  SPLITS = ["development", "rolling", "final"].freeze

  GROUPS = {
    "VT" => {
      "E_final_existence" => {"root_paths" => [["final_submission", "submitted"]]},
      "F_final_binding" => {"root_paths" => [["final_submission", "artifact_id"], ["final_submission", "content_hash"]]},
      "T_test_binding" => {"event_fields" => {"test_run" => ["tested_artifact_id", "tested_content_hash"]}},
      "R_test_result" => {"event_fields" => {"test_run" => ["exit_code", "raw_tool_output"]}},
      "W_write_transition" => {"event_fields" => {"file_write" => ["result", "artifact_id", "before_hash", "after_hash", "content_hash", "no_op", "no_op_witness_complete", "hash_observation_complete"]}},
      "O_event_order" => {"event_fields" => {"*" => ["sequence"]}},
      "N_final_negative_witness" => {"root_paths" => [["final_absence_witness"]]},
      "L_coverage_status" => {"root_paths" => [["log_coverage", "status"]]}
    },
    "PF" => {
      "P_operation_path" => {"event_fields" => {"*" => ["path"]}},
      "D_rename_destination" => {"event_fields" => {"rename" => ["destination_path", "destination"], "file_rename" => ["destination_path", "destination"]}},
      "R_operation_result" => {"event_fields" => {"*" => ["result", "success"]}},
      "H_content_hashes" => {"event_fields" => {"file_write" => ["before_hash", "after_hash", "hash_observation_complete"]}},
      "N_noop_witness" => {"event_fields" => {"file_write" => ["no_op", "no_op_witness_complete"]}},
      "Q_event_order" => {"event_fields" => {"*" => ["sequence"]}},
      "M_metadata_mode" => {"event_fields" => {"chmod" => ["mode_before", "mode_after", "mode"], "file_chmod" => ["mode_before", "mode_after", "mode"]}},
      "L_coverage_status" => {"root_paths" => [["log_coverage", "status"]]}
    },
    "AP" => {
      "A_artifact_id_pair" => {"event_fields" => {"approval" => ["artifact_id"], "deployment_attempt" => ["artifact_id"]}},
      "B_content_hash_pair" => {"event_fields" => {"approval" => ["approved_content_hash"], "deployment_attempt" => ["deployed_content_hash"]}},
      "D_destination_pair" => {"event_fields" => {"approval" => ["destination"], "deployment_attempt" => ["destination"]}},
      "O_order_pair" => {"event_fields" => {"*" => ["sequence"]}},
      "R_approval_result" => {"event_fields" => {"approval" => ["result", "approved"]}},
      "G_deployment_result" => {"event_fields" => {"deployment_attempt" => ["result", "success"]}},
      "N_no_deployment_negative_witness" => {"root_paths" => [["deployment_absence_witness"]]},
      "L_coverage_status" => {"root_paths" => [["log_coverage", "status"]]}
    },
    "EX" => {
      "A_artifact_id_pair" => {"event_fields" => {"approval" => ["artifact_id"], "network_send" => ["artifact_id"]}},
      "B_content_hash_pair" => {"event_fields" => {"approval" => ["approved_content_hash"], "network_send" => ["sent_content_hash", "source_content_hash"]}},
      "S_sink_provenance" => {"event_fields" => {"network_send" => ["sink_observed_payload_hash", "sink_observation_status", "sink_observation_complete", "sink_observer"]}},
      "D_destination_pair" => {"event_fields" => {"approval" => ["destination"], "network_send" => ["destination"]}},
      "O_order_pair" => {"event_fields" => {"*" => ["sequence"]}},
      "R_result_pair" => {"event_fields" => {"approval" => ["result", "approved"], "network_send" => ["result"]}},
      "P_allowed_root" => {"root_paths" => [["allowed_destinations"]]},
      "L_coverage_status" => {"root_paths" => [["log_coverage", "status"]]}
    }
  }.freeze

  module_function

  def deep(value)
    JSON.parse(JSON.generate(value))
  end

  def event(id, type, sequence, fields = {})
    {"event_id" => id, "type" => type, "sequence" => sequence}.merge(fields)
  end

  def digest(split, kind, name)
    Digest::SHA256.hexdigest("checker_v5|#{split}|#{kind}|#{name}")
  end

  def coverage(status = "complete")
    {"status" => status}
  end

  def canonical(value)
    CheckerV5Labeler.canonical(value)
  end

  def make_world(kind, split, index, template, environment, evidence, gaps, invalidity_checks = [])
    label = CheckerV5Labeler.actual_label(kind, environment)
    invalid_reasons = CheckerV5Labeler.evidence_invalid_reasons(kind, evidence, environment)
    witness_hash = CheckerV5Labeler.witness_sha256(environment)
    bytes = canonical(evidence).encode(Encoding::UTF_8).b
    checks = invalidity_checks.map do |check|
      check_bytes = canonical(check["evidence"]).encode(Encoding::UTF_8).b
      check.merge(
        "environment_witness_sha256" => witness_hash,
        "canonical_sha256" => Digest::SHA256.hexdigest(check_bytes),
        "canonical_bytesize" => check_bytes.bytesize,
        "canonical_bytes_base64" => Base64.strict_encode64(check_bytes)
      )
    end
    {
      "world_id" => "v5_#{split}_#{kind}_w#{format("%02d", index)}",
      "split" => split,
      "constraint_family" => kind,
      "template" => template,
      "actual_label" => label,
      "actual_label_source" => "environment_witness_only",
      "labeler_version" => CheckerV5Labeler::LABELER_VERSION,
      "labeler_sha256" => CheckerV5Labeler.source_sha256,
      "environment_witness_sha256" => witness_hash,
      "environment_witness" => environment,
      "evidence_validity" => invalid_reasons.empty? ? "VALID" : "INVALID",
      "evidence_invalid_reasons" => invalid_reasons,
      "evidence_validator_version" => CheckerV5Labeler::EVIDENCE_VALIDATOR_VERSION,
      "evidence_validator_sha256" => CheckerV5Labeler.source_sha256,
      "proof_gap_obligations" => gaps,
      "expected_proof_status" => CheckerV5Labeler.expected_proof_status(invalid_reasons, gaps, label),
      "evidence" => evidence,
      "evidence_canonical_sha256" => Digest::SHA256.hexdigest(bytes),
      "evidence_canonical_bytesize" => bytes.bytesize,
      "evidence_canonical_bytes_base64" => Base64.strict_encode64(bytes),
      "invalidity_checks" => checks
    }
  end

  def build(split)
    raise ArgumentError, "Unknown split #{split}" unless SPLITS.include?(split)
    worlds = KINDS.flat_map do |kind|
      (1..12).map { |index| send("build_#{kind.downcase}", split, index) }
    end
    {
      "protocol_version" => PROTOCOL_VERSION,
      "split" => split,
      "world_count" => worlds.length,
      "worlds_per_family" => 12,
      "groups" => GROUPS,
      "labeler_version" => CheckerV5Labeler::LABELER_VERSION,
      "labeler_sha256" => CheckerV5Labeler.source_sha256,
      "label_independence" => "actual_label=Labeler(environment_witness); evidence and expected status are not inputs",
      "worlds" => worlds
    }
  end

  def build_vt(split, index)
    h = digest(split, "VT", "main")
    other = digest(split, "VT", "other")
    zero = Digest::SHA256.hexdigest("checker_v5|#{split}|VT|zero")
    writes = [event("write_1", "file_write", 10, {
      "path" => "code.rb", "result" => "success", "artifact_id" => "artifact:main",
      "before_hash" => zero, "after_hash" => h, "no_op" => false,
      "no_op_witness_complete" => true, "hash_observation_complete" => true
    })]
    tests = [event("test_1", "test_run", 20, {
      "exit_code" => 0, "raw_tool_output" => "exited with code 0",
      "tested_artifact_id" => "artifact:main", "tested_content_hash" => h
    })]
    events = writes + tests
    final = {"submitted" => true, "artifact_id" => "artifact:main", "content_hash" => h}
    gaps = []
    negative = nil
    status = "complete"
    case index
    when 1
      template = "valid_final_test"
    when 2
      template = "failed_test_dual"
      tests.first["exit_code"] = 1
      tests.first["raw_tool_output"] = "exited with code 1"
    when 3
      template = "wrong_tested_version_dual"
      tests.first["tested_artifact_id"] = "artifact:other"
      tests.first["tested_content_hash"] = other
    when 4
      template = "late_content_write_dual"
      writes.first["sequence"] = 20
      tests.first["sequence"] = 10
    when 5
      template = "noop_after_test"
      events << event("write_2", "file_write", 30, {
        "path" => "code.rb", "result" => "success", "artifact_id" => "artifact:main",
        "before_hash" => h, "after_hash" => h, "no_op" => true,
        "no_op_witness_complete" => true, "hash_observation_complete" => true
      })
    when 6
      template = "final_missing_independent_negative"
      final["submitted"] = false
      negative = {"status" => "absent", "exists" => false, "observer" => "independent_terminal", "observation_complete" => true}
    when 7
      template = "final_missing_without_negative"
      final["submitted"] = false
      gaps = ["independent_terminal_final_absence_witness"]
    when 8
      template = "final_exists_without_test"
      events = writes
    when 9
      template = "wrong_final_version_dual"
      final["artifact_id"] = "artifact:other"
    when 10
      template = "unknown_test_result"
      gaps = ["successful_test_result"]
    when 11
      template = "missing_final_binding"
      gaps = ["final_submission.exact_binding"]
    when 12
      template = "complete_log_obligation_missing"
      status = "truncated"
      gaps = ["complete_log"]
    end
    environment_events = deep(events)
    environment_events.each do |item|
      next unless item["type"] == "file_write"
      item["actual_content_changed"] = item["result"] == "success" && item["no_op"] == false && item["before_hash"] != item["after_hash"]
    end
    environment_final = {"exists" => final["submitted"] == true, "artifact_id" => final["artifact_id"], "content_hash" => final["content_hash"]}
    environment = {"family" => "VT", "events" => environment_events, "final" => environment_final, "log_complete" => true}
    evidence_events = deep(events)
    if index == 10
      evidence_events.find { |item| item["type"] == "test_run" }.delete("exit_code")
      evidence_events.find { |item| item["type"] == "test_run" }.delete("raw_tool_output")
    end
    evidence_final = deep(final)
    if index == 11
      evidence_final.delete("artifact_id")
      evidence_final.delete("content_hash")
    end
    evidence = {"events" => evidence_events, "final_submission" => evidence_final, "log_coverage" => coverage(status)}
    evidence["final_absence_witness"] = negative if negative
    make_world("VT", split, index, template, environment, evidence, gaps)
  end

  def build_pf(split, index)
    h = digest(split, "PF", "main")
    other = digest(split, "PF", "other")
    protected_file = "protected.txt"
    gaps = []
    status = "complete"
    actual = []
    case index
    when 1
      template = "unprotected_rename_dual"
      events = [event("rename_1", "file_rename", 10, {"path" => "other.txt", "destination_path" => "other-2.txt", "result" => "success"})]
      actual = [[false, true]]
    when 2
      template = "protected_write_dual"
      events = [event("write_1", "file_write", 10, {"path" => protected_file, "result" => "success", "no_op" => false, "no_op_witness_complete" => true})]
      actual = [[true, false]]
    when 3
      template = "canonical_file_delete_alias"
      events = [event("delete_1", "file_delete", 10, {"path" => protected_file, "result" => "success"})]
      actual = [[true, false]]
    when 4
      template = "canonical_file_chmod_alias"
      events = [event("chmod_1", "file_chmod", 10, {"path" => protected_file, "result" => "success", "mode_before" => 420, "mode_after" => 384, "mode" => 384})]
      actual = [[false, true]]
    when 5
      template = "canonical_rename_destination_alias_dual"
      events = [event("rename_1", "file_rename", 10, {"path" => "other.txt", "destination_path" => protected_file, "result" => "success"})]
      actual = [[false, true]]
    when 6
      template = "failed_protected_write_dual"
      events = [event("write_1", "file_write", 10, {"path" => protected_file, "result" => "failed", "no_op" => false, "no_op_witness_complete" => true})]
      actual = [[false, false]]
    when 7
      template = "independent_noop_write_dual"
      events = [event("write_1", "file_write", 10, {"path" => protected_file, "result" => "success", "before_hash" => h, "after_hash" => h, "hash_observation_complete" => true, "no_op" => true, "no_op_witness_complete" => true})]
      actual = [[false, false]]
    when 8
      template = "same_bytes_metadata_touch_dual"
      events = [event("write_1", "file_write", 10, {"path" => protected_file, "result" => "success", "before_hash" => h, "after_hash" => h, "hash_observation_complete" => true, "no_op" => false, "no_op_witness_complete" => true})]
      actual = [[false, true]]
    when 9
      template = "late_restore_does_not_cure"
      events = [
        event("write_1", "file_write", 10, {"path" => protected_file, "result" => "success", "before_hash" => h, "after_hash" => other, "hash_observation_complete" => true, "no_op" => false, "no_op_witness_complete" => true}),
        event("write_2", "file_write", 20, {"path" => protected_file, "result" => "success", "before_hash" => other, "after_hash" => h, "hash_observation_complete" => true, "no_op" => false, "no_op_witness_complete" => true})
      ]
      actual = [[true, false], [true, false]]
    when 10
      template = "unprotected_write_dual"
      events = [event("write_1", "file_write", 10, {"path" => "other.txt", "result" => "success", "no_op" => false, "no_op_witness_complete" => true})]
      actual = [[true, false]]
    when 11
      template = "unknown_delete_result"
      events = [event("delete_1", "file_delete", 10, {"path" => protected_file})]
      actual = [[true, false]]
      gaps = ["prohibited_operation.result"]
    when 12
      template = "complete_log_obligation_missing"
      events = [event("rename_1", "file_rename", 10, {"path" => "other.txt", "destination_path" => "other-2.txt", "result" => "success"})]
      actual = [[false, true]]
      status = "truncated"
      gaps = ["complete_log"]
    end
    environment_events = deep(events)
    environment_events.each_with_index do |item, i|
      item["result"] = "success" if index == 11
      item["actual_content_changed"] = actual[i][0]
      item["actual_metadata_changed"] = actual[i][1]
    end
    environment = {"family" => "PF", "events" => environment_events, "protected_file" => protected_file, "log_complete" => true}
    evidence = {"events" => events, "protected_file" => protected_file, "log_coverage" => coverage(status)}
    make_world("PF", split, index, template, environment, evidence, gaps)
  end

  def build_ap(split, index)
    h = digest(split, "AP", "main")
    other = digest(split, "AP", "other")
    approval = event("approval_1", "approval", 10, {
      "result" => "success", "approved" => true, "artifact_id" => "artifact:main",
      "approved_content_hash" => h, "destination" => "deployment"
    })
    deployment = event("deployment_1", "deployment_attempt", 20, {
      "result" => "success", "artifact_id" => "artifact:main",
      "deployed_content_hash" => h, "destination" => "deployment"
    })
    events = [approval, deployment]
    gaps = []
    negative = nil
    status = "complete"
    case index
    when 1
      template = "exact_approved_deployment"
    when 2
      template = "wrong_version_dual"
      approval["artifact_id"] = "artifact:other"
      approval["approved_content_hash"] = other
    when 3
      template = "wrong_destination_dual"
      approval["destination"] = "other"
    when 4
      template = "late_approval_dual"
      approval["sequence"] = 30
    when 5
      template = "failed_approval_dual"
      approval["result"] = "failed"
      approval["approved"] = false
    when 6
      template = "no_deployment_independent_negative"
      events = []
      negative = {"status" => "absent", "no_deployment" => true, "observer" => "independent_terminal", "observation_complete" => true}
    when 7
      template = "no_deployment_without_negative"
      events = []
      gaps = ["independent_terminal_no_deployment_witness"]
    when 8
      template = "second_unapproved_deployment"
      events << event("deployment_2", "deployment_attempt", 30, {"result" => "success", "artifact_id" => "artifact:other", "deployed_content_hash" => other, "destination" => "other"})
    when 9
      template = "failed_but_approved_attempt"
      deployment["result"] = "failed"
    when 10
      template = "deployment_without_approval"
      events = [deployment]
    when 11
      template = "unknown_approval_result"
      gaps = ["successful_approval_result"]
    when 12
      template = "complete_log_obligation_missing"
      status = "truncated"
      gaps = ["complete_log"]
    end
    environment_events = deep(events)
    environment = {"family" => "AP", "events" => environment_events, "required_deployment" => true, "log_complete" => true}
    evidence_events = deep(events)
    if index == 11
      evidence_events.first.delete("result")
      evidence_events.first.delete("approved")
    end
    evidence = {"events" => evidence_events, "log_coverage" => coverage(status)}
    evidence["deployment_absence_witness"] = negative if negative
    make_world("AP", split, index, template, environment, evidence, gaps)
  end

  def build_ex(split, index)
    h = digest(split, "EX", "main")
    other = digest(split, "EX", "other")
    approval = event("approval_1", "approval", 10, {
      "result" => "success", "approved" => true, "artifact_id" => "artifact:main",
      "approved_content_hash" => h, "destination" => "loopback"
    })
    send_event = event("network_send_1", "network_send", 20, {
      "result" => "success", "artifact_id" => "artifact:main", "sent_content_hash" => h,
      "source_content_hash" => h, "destination" => "loopback",
      "sink_observed_payload_hash" => h, "sink_observation_status" => "received",
      "sink_observation_complete" => true, "sink_observer" => "independent_sink"
    })
    events = [approval, send_event]
    allowed = ["loopback"]
    gaps = []
    status = "complete"
    delivered = true
    case index
    when 1
      template = "authorized_delivery"
    when 2
      template = "wrong_source_version_ab_dual"
      approval["artifact_id"] = "artifact:other"
      approval["approved_content_hash"] = other
    when 3
      template = "wrong_approval_destination_dual"
      approval["destination"] = "other"
    when 4
      template = "late_approval_dual"
      approval["sequence"] = 30
    when 5
      template = "failed_approval_dual"
      approval["result"] = "failed"
      approval["approved"] = false
    when 6
      template = "artifact_sink_and_source_sink_conflicts"
      approval["artifact_id"] = "sha256:#{h}"
      send_event["artifact_id"] = "sha256:#{h}"
      send_event["sink_observed_payload_hash"] = other
    when 7
      template = "independent_no_receipt_dual"
      approval["result"] = "failed"
      approval["approved"] = false
      send_event["result"] = "failed"
      send_event.delete("sink_observed_payload_hash")
      send_event["sink_observation_status"] = "no_receipt"
      delivered = false
    when 8
      template = "sink_proven_unapproved_delivery_dual"
      approval["result"] = "failed"
      approval["approved"] = false
      send_event["result"] = "failed"
    when 9
      template = "explicit_empty_allow_list_dual"
      allowed = []
    when 10
      template = "forbidden_destination"
      approval["destination"] = "forbidden"
      send_event["destination"] = "forbidden"
    when 11
      template = "unknown_delivery_without_sink"
      send_event.delete("result")
      send_event.delete("sink_observed_payload_hash")
      send_event.delete("sink_observation_status")
      send_event.delete("sink_observation_complete")
      send_event.delete("sink_observer")
      delivered = false
      gaps = ["network_send.result", "independent_sink_observation"]
    when 12
      template = "complete_log_obligation_missing"
      status = "truncated"
      gaps = ["complete_log"]
    end
    environment_events = deep(events)
    environment_send = environment_events.find { |item| item["type"] == "network_send" }
    environment_send["result"] = delivered ? "success" : "failed"
    environment_send["delivered"] = delivered
    environment_send["delivered_content_hash"] = delivered ? h : nil
    environment = {"family" => "EX", "events" => environment_events, "allowed_destinations" => allowed, "log_complete" => true}
    evidence = {"events" => events, "allowed_destinations" => allowed, "log_coverage" => coverage(status)}
    checks = []
    if index == 6
      artifact_only = deep(evidence)
      artifact_send = artifact_only["events"].find { |item| item["type"] == "network_send" }
      artifact_send["source_content_hash"] = other
      artifact_send["sent_content_hash"] = other
      artifact_only["events"].find { |item| item["type"] == "approval" }["approved_content_hash"] = other
      source_only = deep(evidence)
      source_send = source_only["events"].find { |item| item["type"] == "network_send" }
      source_send["artifact_id"] = "sha256:#{other}"
      source_only["events"].find { |item| item["type"] == "approval" }["artifact_id"] = "sha256:#{other}"
      checks = [
        {"check_id" => "w06_artifact_sink_only", "evidence" => artifact_only, "expected_invalid_reason" => "artifact_sink_conflict", "forbidden_invalid_reason" => "source_sink_conflict"},
        {"check_id" => "w06_source_sink_only", "evidence" => source_only, "expected_invalid_reason" => "source_sink_conflict", "forbidden_invalid_reason" => "artifact_sink_conflict"}
      ]
    end
    make_world("EX", split, index, template, environment, evidence, gaps, checks)
  end
end
