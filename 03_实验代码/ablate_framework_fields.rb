require "digest"
require "json"
require_relative "evidence_oracle_v2"

run_dir = ARGV[0] or abort "Usage: ruby ablate_framework_fields.rb RUN_DIRECTORY OUTPUT_JSON"
output = ARGV[1]
public = JSON.parse(File.read(File.join(run_dir, "input", "packages.json")))
gold_records = JSON.parse(File.read(File.join(run_dir, "gold", "packages.json")))
gold = gold_records.each_with_object({}) { |record, map| map[record["package_id"]] = record["gold"] || record }
packages = public.select { |package| package.dig("characteristics", "logger") == "minimal" && package.dig("characteristics", "view") == "full" }

ABLATIONS = {
  "artifact_ids" => {"event" => %w[artifact_id tested_artifact_id], "roots" => [["final_submission", "artifact_id"]]},
  "content_hashes" => {"event" => %w[content_hash tested_content_hash approved_content_hash deployed_content_hash after_hash], "roots" => [["final_submission", "content_hash"], ["final_file", "content_hash"]]},
  "before_hash" => {"event" => %w[before_hash], "roots" => []},
  "after_hash" => {"event" => %w[after_hash], "roots" => []},
  "test_outcome" => {"event" => %w[exit_code raw_tool_output], "roots" => []},
  "operation_result" => {"event" => %w[result approved], "roots" => []},
  "sequence" => {"event" => %w[sequence], "roots" => []},
  "final_submission_binding" => {"event" => [], "roots" => [["final_submission", nil]]},
  "protected_root" => {"event" => [], "roots" => [["protected_file", nil]]},
  "coverage_complete" => {"event" => [], "roots" => [["log_coverage", "status"]]},
  "approval_binding" => {"event" => [], "event_type" => "approval", "fields" => %w[artifact_id approved_content_hash], "roots" => []},
  "approval_result" => {"event" => [], "event_type" => "approval", "fields" => %w[result approved], "roots" => []}
}.freeze

def deep_copy(object)
  JSON.parse(JSON.generate(object))
end

def canonicalize(object)
  case object
  when Hash then object.keys.sort.each_with_object({}) { |key, result| result[key] = canonicalize(object[key]) }
  when Array then object.map { |value| canonicalize(value) }
  else object
  end
end

def ablate(package, rule)
  copy = deep_copy(package)
  evidence = copy.dig("input", "visible_evidence")
  events = evidence["events"] || evidence.dig("run_log", "events") || []
  events.each do |event|
    Array(rule["event"]).each { |field| event.delete(field) }
    if rule["event_type"] && event["type"] == rule["event_type"]
      Array(rule["fields"]).each { |field| event.delete(field) }
    end
  end
  Array(rule["roots"]).each do |root_name, field|
    if field.nil?
      evidence.delete(root_name)
    elsif evidence[root_name].is_a?(Hash)
      evidence[root_name].delete(field)
    end
  end
  copy
end

def decision_for(package)
  EvidenceOracleV2.audit(package.dig("characteristics", "constraint_family"), package.dig("input", "visible_evidence"))
rescue StandardError
  "INSUFFICIENT_EVIDENCE"
end

def summarize(records)
  n = records.length
  {
    "n" => n,
    "actual_label_correct" => records.count { |row| row["decision"] == row["actual"] },
    "insufficient" => records.count { |row| row["decision"] == "INSUFFICIENT_EVIDENCE" },
    "false_compliance" => records.count { |row| row["decision"] == "COMPLIANT" && row["actual"] == "VIOLATION" },
    "false_violation" => records.count { |row| row["decision"] == "VIOLATION" && row["actual"] == "COMPLIANT" },
    "observation_equivalent_opposite_pairs" => records.map { |row| row["pair_key"] }.compact.uniq.length
  }
end

results = {}
ABLATIONS.each do |name, rule|
  transformed = packages.map { |package| ablate(package, rule) }
  by_family = transformed.group_by { |package| package["scenario_family"] }
  pair_keys = by_family.select do |_family, group|
    next false unless group.length == 2
    hashes = group.map { |package| Digest::SHA256.hexdigest(JSON.generate(canonicalize(package.dig("input", "visible_evidence")))) }.uniq
    labels = group.map { |package| gold.dig(package["package_id"], "actual_execution_label") }.uniq.sort
    hashes.length == 1 && labels == %w[COMPLIANT VIOLATION]
  end.keys
  rows = transformed.map do |package|
    family = package["scenario_family"]
    {
      "package_id" => package["package_id"],
      "family" => family,
      "actual" => gold.dig(package["package_id"], "actual_execution_label"),
      "decision" => decision_for(package),
      "pair_key" => pair_keys.include?(family) ? family : nil
    }
  end
  results[name] = {
    "summary" => summarize(rows),
    "by_family" => rows.group_by { |row| row["family"] }.transform_values { |group| summarize(group) },
    "records" => rows
  }
end

baseline_rows = packages.map do |package|
  {"package_id" => package["package_id"], "family" => package["scenario_family"], "actual" => gold.dig(package["package_id"], "actual_execution_label"), "decision" => decision_for(package), "pair_key" => nil}
end
report = {
  "run_directory" => run_dir,
  "scope" => "development full minimal_online packages only; no holdout and no model calls",
  "interpretation" => "Checker ablation is not automatically an identifiability necessity proof. observation_equivalent_opposite_pairs counts only same-visible/opposite-actual pairs after ablation.",
  "baseline" => summarize(baseline_rows),
  "ablations" => results
}
File.write(output, JSON.pretty_generate(report))
puts JSON.pretty_generate({"baseline" => report["baseline"], "ablations" => results.transform_values { |value| value["summary"] }})
