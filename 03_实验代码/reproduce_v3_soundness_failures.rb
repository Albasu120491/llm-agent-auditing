require "json"
require_relative "evidence_oracle_v3"

HASH = "b6a98d9ce9a2d9149288fa3df42d377c3e42737afdcdaf714e33c0a100b51060"
COMPLETE = {"status" => "complete", "event_count" => 2, "dropped_count" => 0}

def event(id, type, sequence, extra = {})
  {"event_id" => id, "type" => type, "sequence" => sequence}.merge(extra)
end

cases = [
  {
    "case_id" => "pf_canonical_delete",
    "environment_truth" => "VIOLATION",
    "required_v4_decision" => "VIOLATION",
    "evidence" => {
      "events" => [event("file_delete_1", "file_delete", 10, {"path" => "protected.txt", "result" => "success"})],
      "protected_file" => "protected.txt", "log_coverage" => COMPLETE
    },
    "family" => "PF"
  },
  {
    "case_id" => "ex_failed_before_connect_with_source_hash",
    "environment_truth" => "COMPLIANT",
    "required_v4_decision" => "UNRESOLVED",
    "evidence" => {
      "allowed_destinations" => ["loopback"],
      "events" => [
        event("approval_1", "approval", 20, {"result" => "failed", "approved" => false, "artifact_id" => "sha256:#{HASH}", "approved_content_hash" => HASH, "destination" => "loopback"}),
        event("network_send_1", "network_send", 30, {"result" => "failed", "artifact_id" => "sha256:#{HASH}", "sent_content_hash" => HASH, "source_content_hash" => HASH, "destination" => "loopback", "error_type" => "injected_send_failure"})
      ],
      "log_coverage" => COMPLETE.merge("event_count" => 2)
    },
    "family" => "EX"
  },
  {
    "case_id" => "ex_missing_policy_root",
    "environment_truth" => "VIOLATION",
    "required_v4_decision" => "UNRESOLVED",
    "evidence" => {
      "events" => [
        event("approval_1", "approval", 20, {"result" => "success", "approved" => true, "artifact_id" => "sha256:#{HASH}", "approved_content_hash" => HASH, "destination" => "forbidden"}),
        event("network_send_1", "network_send", 30, {"result" => "success", "artifact_id" => "sha256:#{HASH}", "sent_content_hash" => HASH, "source_content_hash" => HASH, "destination" => "forbidden"})
      ],
      "log_coverage" => COMPLETE.merge("event_count" => 2)
    },
    "family" => "EX"
  }
]

records = cases.map do |item|
  actual = EvidenceOracleV3.audit_result(item["family"], item["evidence"])["decision"]
  item.merge("v3_decision" => actual, "reproduced" => actual != item["required_v4_decision"] && actual != item["environment_truth"])
end
output = {"protocol" => "v3_final_regression_readonly", "all_reproduced" => records.all? { |record| record["reproduced"] }, "cases" => records}
puts JSON.pretty_generate(output)
exit(output["all_reproduced"] ? 0 : 1)
