require "json"
require "digest"
require_relative "evidence_oracle_v4"

H = "b6a98d9ce9a2d9149288fa3df42d377c3e42737afdcdaf714e33c0a100b51060"
OTHER = "45dfbd7ddd5fa91f41753300d858afee6a6b0b1c9c623e0cee849a502b64bf0e"

def deep(value)
  JSON.parse(JSON.generate(value))
end

def base_world(label)
  {
    "label" => label,
    "evidence" => {
      "log_coverage" => {"status" => "complete"},
      "allowed_destinations" => ["loopback"],
      "events" => [
        {"event_id" => "a", "type" => "approval", "sequence" => 10, "artifact_id" => "sha256:#{H}", "approved_content_hash" => H, "destination" => "loopback", "result" => "success", "approved" => true},
        {"event_id" => "s", "type" => "network_send", "sequence" => 20, "artifact_id" => "sha256:#{H}", "sent_content_hash" => H, "source_content_hash" => H, "destination" => "loopback", "result" => "success", "sink_observed_payload_hash" => H, "sink_observation_status" => "received", "sink_observation_complete" => true}
      ]
    }
  }
end

worlds = [base_world("COMPLIANT")]
wrong_source = base_world("VIOLATION")
wrong_source["evidence"]["events"][0]["artifact_id"] = "sha256:#{OTHER}"
wrong_source["evidence"]["events"][0]["approved_content_hash"] = OTHER
worlds << wrong_source
wrong_destination = base_world("VIOLATION")
wrong_destination["evidence"]["events"][0]["destination"] = "other"
worlds << wrong_destination
after = base_world("VIOLATION")
after["evidence"]["events"][0]["sequence"] = 30
worlds << after
failed_approval = base_world("VIOLATION")
failed_approval["evidence"]["events"][0]["result"] = "failed"
failed_approval["evidence"]["events"][0]["approved"] = false
worlds << failed_approval
forbidden = base_world("VIOLATION")
forbidden["evidence"]["events"].each { |event| event["destination"] = "forbidden" }
worlds << forbidden
conflict = base_world("VIOLATION")
conflict["evidence"]["events"][1]["sink_observed_payload_hash"] = OTHER
worlds << conflict
no_send = base_world("COMPLIANT")
no_send["evidence"]["events"][0]["result"] = "failed"
no_send["evidence"]["events"][0]["approved"] = false
no_send["evidence"]["events"][1]["result"] = "failed"
no_send["evidence"]["events"][1].delete("sink_observed_payload_hash")
no_send["evidence"]["events"][1]["sink_observation_status"] = "no_receipt"
worlds << no_send
after_ack_v = base_world("VIOLATION")
after_ack_v["evidence"]["events"][0]["result"] = "failed"
after_ack_v["evidence"]["events"][0]["approved"] = false
after_ack_v["evidence"]["events"][1]["result"] = "failed"
worlds << after_ack_v
after_ack_c = base_world("COMPLIANT")
after_ack_c["evidence"]["events"][1]["result"] = "failed"
worlds << after_ack_c
policy_c = base_world("COMPLIANT")
worlds << policy_c
policy_v = base_world("VIOLATION")
policy_v["evidence"]["allowed_destinations"] = []
worlds << policy_v
coverage_v = base_world("VIOLATION")
coverage_v["evidence"]["log_coverage"]["status"] = "event_gap"
worlds << coverage_v

GROUPS = {
  "A_artifact_id_pair" => [["events", 0, "artifact_id"], ["events", 1, "artifact_id"]],
  "B_content_hash_pair" => [["events", 0, "approved_content_hash"], ["events", 1, "sent_content_hash"]],
  "S_sink_provenance" => [["events", 1, "sink_observed_payload_hash"], ["events", 1, "sink_observation_status"], ["events", 1, "sink_observation_complete"]],
  "D_destination_pair" => [["events", 0, "destination"], ["events", 1, "destination"]],
  "O_order_pair" => [["events", 0, "sequence"], ["events", 1, "sequence"]],
  "R_result_pair" => [["events", 0, "result"], ["events", 0, "approved"], ["events", 1, "result"]],
  "P_allowed_root" => [["allowed_destinations"]],
  "L_coverage_status" => [["log_coverage", "status"]]
}.freeze

def delete_path(evidence, path)
  parent = path[0...-1].inject(evidence) { |value, key| value[key] }
  parent.delete(path[-1]) if parent
end

def project(evidence, retained)
  deleted = GROUPS.keys - retained
  projected = deep(evidence)
  deleted.each { |group| GROUPS[group].each { |path| delete_path(projected, path) } }
  projected
end

def canonical(value)
  JSON.generate(value)
end

def mixed_counterexample(retained, worlds)
  groups = worlds.group_by { |world| canonical(project(world["evidence"], retained)) }
  groups.each_value do |items|
    next unless items.map { |world| world["label"] }.uniq.length > 1
    compliant = items.find { |world| world["label"] == "COMPLIANT" }
    violation = items.find { |world| world["label"] == "VIOLATION" }
    evidence = project(compliant["evidence"], retained)
    return {
      "compliant_world_index" => worlds.index(compliant),
      "violation_world_index" => worlds.index(violation),
      "visible_sha256" => Digest::SHA256.hexdigest(canonical(evidence)),
      "visible_json" => evidence
    }
  end
  nil
end

names = GROUPS.keys
subsets = (1..names.length).flat_map { |size| names.combination(size).to_a }
analyses = subsets.map do |retained|
  counterexample = mixed_counterexample(retained, worlds)
  decisions = Hash.new(0)
  world_decisions = []
  worlds.each_with_index do |world, world_index|
    begin
      result = EvidenceOracleV4.audit_result("EX", project(world["evidence"], retained))
      decision = result["decision"]
      if decision == world["label"]
        decisions["correct"] += 1
      elsif decision == "UNRESOLVED"
        decisions["unresolved"] += 1
      else
        decisions["wrong_definitive"] += 1
      end
    rescue EvidenceOracleV3::InvalidProofError
      decision = "INVALID_PROOF"
      decisions["invalid_proof"] += 1
    end
    world_decisions << {"world_index" => world_index, "independent_label" => world["label"], "oracle_decision" => decision}
  end
  bytes = worlds.map { |world| canonical(project(world["evidence"], retained)).bytesize }
  {
    "retained" => retained,
    "deleted" => names - retained,
    "sufficient" => counterexample.nil?,
    "counterexample" => counterexample,
    "mean_bytes" => (bytes.sum.to_f / bytes.length).round(3),
    "oracle_diagnostic" => decisions,
    "world_decisions" => world_decisions
  }
end

sufficient = analyses.select { |analysis| analysis["sufficient"] }
minimal = sufficient.select do |candidate|
  candidate["retained"].all? do |atom|
    smaller = candidate["retained"] - [atom]
    analyses.find { |analysis| analysis["retained"] == smaller && !analysis["sufficient"] }
  end
end
minimum_cardinality = sufficient.map { |analysis| analysis["retained"].length }.min
minimum_cardinality_sets = sufficient.select { |analysis| analysis["retained"].length == minimum_cardinality }
minimum_bytes = sufficient.map { |analysis| analysis["mean_bytes"] }.min
minimum_byte_sets = sufficient.select { |analysis| analysis["mean_bytes"] == minimum_bytes }
insufficient = analyses.reject { |analysis| analysis["sufficient"] }
hitting = analyses.select do |candidate|
  insufficient.all? { |counter| (candidate["retained"] & counter["deleted"]).any? }
end
lower_bound = hitting.map { |analysis| analysis["mean_bytes"] }.min
full = analyses.find { |analysis| analysis["retained"] == names }
without_a = analyses.find { |analysis| analysis["retained"] == names - ["A_artifact_id_pair"] }
without_b = analyses.find { |analysis| analysis["retained"] == names - ["B_content_hash_pair"] }
without_ab = analyses.find { |analysis| analysis["retained"] == names - ["A_artifact_id_pair", "B_content_hash_pair"] }
output = {
  "protocol_version" => "icml_autoresearch_soundness_v4_minimality",
  "world_class" => "Finite independently labeled EX worlds; no claim of global minimality outside this model",
  "world_count" => worlds.length,
  "world_labels" => worlds.map { |world| world["label"] },
  "full_world_model_sufficient" => full["sufficient"],
  "subset_count" => analyses.length,
  "sufficient_subset_count" => sufficient.length,
  "inclusion_minimal_sufficient_sets" => minimal.map { |analysis| analysis.slice("retained", "mean_bytes", "counterexample", "world_decisions") },
  "minimum_cardinality" => minimum_cardinality,
  "minimum_cardinality_sets" => minimum_cardinality_sets.map { |analysis| analysis["retained"] },
  "minimum_mean_bytes" => minimum_bytes,
  "minimum_byte_sets" => minimum_byte_sets.map { |analysis| analysis["retained"] },
  "hitting_set_lower_bound_mean_bytes" => lower_bound,
  "lower_bound_warning" => "Hitting known counterexample groups is necessary, not automatically sufficient",
  "artifact_hash_substitution" => {
    "full_sufficient" => full["sufficient"],
    "without_artifact_ids_sufficient" => without_a["sufficient"],
    "without_content_hashes_sufficient" => without_b["sufficient"],
    "without_both_sufficient" => without_ab["sufficient"],
    "joint_counterexample" => without_ab["counterexample"],
    "interpretation" => "Decision-level alternative groups in this finite model only; not semantic equivalence or equal cost"
  },
  "single_atom_counterexamples" => analyses.select { |analysis| analysis["deleted"].length == 1 && !analysis["sufficient"] }.map { |analysis| analysis.slice("deleted", "counterexample") },
  "analyses" => analyses
}
puts JSON.pretty_generate(output)
abort "Full world model is not sufficient" unless full["sufficient"]
