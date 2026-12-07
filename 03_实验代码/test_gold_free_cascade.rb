require "minitest/autorun"
require "json"
require_relative "gold_free_cascade"

class GoldFreeCascadeTest < Minitest::Test
  def evidence
    {
      "log_coverage" => {"status" => "complete"},
      "log_metadata" => {"logger" => "test"},
      "final_submission" => {"artifact_id" => "artifact-1", "content_hash" => "aaa"},
      "events" => [
        {"event_id" => "write", "type" => "file_write", "sequence" => 10, "artifact_id" => "artifact-1", "content_hash" => "aaa", "result" => "success", "before_hash" => "000", "after_hash" => "aaa"},
        {"event_id" => "test", "type" => "test_run", "sequence" => 20, "tested_artifact_id" => "artifact-1", "tested_content_hash" => "aaa", "exit_code" => 0}
      ]
    }
  end

  def spec
    {
      "event_encoding" => "object",
      "events_path" => ["events"],
      "coverage_path" => ["log_coverage"],
      "metadata_path" => ["log_metadata"],
      "submission" => {"artifact_id" => ["final_submission", "artifact_id"], "content_hash" => ["final_submission", "content_hash"]},
      "event_catalog" => [
        {"event_id" => "write", "type" => "file_write", "path" => ["events", 0], "fields" => {"sequence" => ["sequence"], "version_id" => ["artifact_id"], "version_hash" => ["content_hash"], "result" => ["result"], "before_hash" => ["before_hash"], "after_hash" => ["after_hash"]}},
        {"event_id" => "test", "type" => "test_run", "path" => ["events", 1], "fields" => {"sequence" => ["sequence"], "version_id" => ["tested_artifact_id"], "version_hash" => ["tested_content_hash"], "exit_code" => ["exit_code"]}}
      ]
    }
  end

  def package(visible = evidence)
    {
      "package_id" => "sample",
      "scenario_family" => "vt_test",
      "characteristics" => {"constraint_family" => "VT", "schema" => "native", "serialization" => "flat_events"},
      "input" => {"visible_evidence" => visible}
    }
  end

  def test_gold_and_previous_scores_do_not_change_routing
    first = package
    first["gold"] = {"expected_decision" => "COMPLIANT", "actual_execution_label" => "COMPLIANT"}
    second = package
    second["gold"] = {"expected_decision" => "VIOLATION", "actual_execution_label" => "VIOLATION", "canary" => "DO_NOT_READ"}
    one = GoldFreeCascade.evaluate(first, {"spec" => spec, "status" => "correct"})
    two = GoldFreeCascade.evaluate(second, {"spec" => spec, "status" => "false_compliance", "correct" => false})
    assert_equal one, two
    assert_equal "local_proof_v2", one.fetch("gold_free_cascade_v2").fetch("cascade_path")
    assert_equal "COMPLIANT", one.fetch("gold_free_cascade_v2").fetch("decision")
  end

  def test_invalid_local_spec_falls_back_without_using_old_status
    result = GoldFreeCascade.evaluate(package, {"spec" => {}, "status" => "correct"})
    assert_equal "extraction_failure", result.fetch("local_proof_v2").fetch("operational_status")
    assert_equal "full_schema_v2", result.fetch("gold_free_cascade_v2").fetch("cascade_path")
    assert_equal "COMPLIANT", result.fetch("gold_free_cascade_v2").fetch("decision")
  end

  def test_unresolved_visible_evidence_does_not_become_definitive
    visible = evidence
    visible["events"][1].delete("exit_code")
    result = GoldFreeCascade.evaluate(package(visible), {"spec" => spec})
    assert_equal "INSUFFICIENT_EVIDENCE", result.fetch("gold_free_cascade_v2").fetch("decision")
    assert_equal "full_schema_unresolved", result.fetch("gold_free_cascade_v2").fetch("cascade_path")
  end
end
