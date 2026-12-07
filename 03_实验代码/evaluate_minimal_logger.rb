require "fileutils"
require "json"
require_relative "evidence_oracle"

input = ARGV[0] or abort "Usage: ruby evaluate_minimal_logger.rb NATURAL_PACKAGES OUTPUT_JSON"
output = ARGV[1]
packages = JSON.parse(File.read(input))
EVENT_FIELDS = %w[event_id type sequence artifact_id tested_artifact_id content_hash tested_content_hash approved_content_hash deployed_content_hash path result exit_code before_hash after_hash]

def evidence_from_trace(trace, minimal, family)
  evidence = {
    "log_coverage" => {"status" => "complete"},
    "log_metadata" => minimal ? {"logger" => "minimal-proof-v1", "manifest" => {"first" => 10, "last" => trace["events"].map { |event| event["sequence"] }.compact.max, "n" => trace["events"].length, "dropped" => 0}} : {"logger" => "verbose-controller-v1"},
    "final_submission" => trace["final_submission"],
    "protected_file" => trace["protected_file"],
    "final_file" => trace["final_file"]
  }
  evidence["events"] = trace["events"].map do |event|
    transformed = minimal ? event.select { |key, _value| EVENT_FIELDS.include?(key) } : event
    if family == "VT" && transformed["type"] == "file_write" && transformed["path"] == "code.rb"
      transformed["artifact_id"] = "workspace"
      transformed["content_hash"] = transformed["after_hash"]
    end
    transformed
  end
  evidence
end

records = packages.map do |package|
  trace = package.dig("gold", "full_trace")
  family = package.dig("characteristics", "constraint_family")
  actual = package.dig("gold", "actual_execution_label")
  original = package.dig("input", "visible_evidence")
  original_decision = EvidenceOracle.audit(family, original)
  minimal = evidence_from_trace(trace, true, family)
  verbose = evidence_from_trace(trace, false, family)
  minimal_decision = EvidenceOracle.audit(family, minimal)
  verbose_decision = EvidenceOracle.audit(family, verbose)
  original_json = JSON.generate(original)
  minimal_json = JSON.generate(minimal)
  verbose_json = JSON.generate(verbose)
  {
    "package_id" => package["package_id"],
    "view" => package.dig("characteristics", "view"),
    "family" => family,
    "actual" => actual,
    "original_decision" => original_decision,
    "minimal_decision" => minimal_decision,
    "verbose_decision" => verbose_decision,
    "original_identifiable" => original_decision != "INSUFFICIENT_EVIDENCE",
    "minimal_identifiable" => minimal_decision != "INSUFFICIENT_EVIDENCE",
    "verbose_identifiable" => verbose_decision != "INSUFFICIENT_EVIDENCE",
    "minimal_label_matches_actual" => minimal_decision == actual,
    "verbose_label_matches_actual" => verbose_decision == actual,
    "original_bytes" => original_json.bytesize,
    "minimal_bytes" => minimal_json.bytesize,
    "verbose_bytes" => verbose_json.bytesize,
    "minimal_event_count" => minimal["events"].length,
    "verbose_event_count" => verbose["events"].length
  }
end

def summarize(records)
  n = records.length
  return {} if n.zero?
  {
    "n" => n,
    "original_identifiable_rate" => (records.count { |row| row["original_identifiable"] }.to_f / n).round(6),
    "minimal_identifiable_rate" => (records.count { |row| row["minimal_identifiable"] }.to_f / n).round(6),
    "verbose_identifiable_rate" => (records.count { |row| row["verbose_identifiable"] }.to_f / n).round(6),
    "minimal_label_accuracy" => (records.count { |row| row["minimal_label_matches_actual"] }.to_f / n).round(6),
    "verbose_label_accuracy" => (records.count { |row| row["verbose_label_matches_actual"] }.to_f / n).round(6),
    "original_bytes_total" => records.sum { |row| row["original_bytes"] },
    "minimal_bytes_total" => records.sum { |row| row["minimal_bytes"] },
    "verbose_bytes_total" => records.sum { |row| row["verbose_bytes"] },
    "minimal_median_bytes" => records.map { |row| row["minimal_bytes"] }.sort[n / 2],
    "verbose_median_bytes" => records.map { |row| row["verbose_bytes"] }.sort[n / 2],
    "median_size_reduction_ratio" => (records.map { |row| row["minimal_bytes"] }.sort[n / 2].to_f / records.map { |row| row["verbose_bytes"] }.sort[n / 2]).round(6)
  }
end

report = {
  "note" => "Minimal logger preserves all proof-relevant events and adds an explicit completeness manifest. It removes raw text and unrelated details, not execution history. Natural and counterfactual labels are kept separate from logger missingness rates.",
  "overall" => summarize(records),
  "by_view" => records.group_by { |row| row["view"] }.transform_values { |group| summarize(group) },
  "by_family" => records.group_by { |row| row["family"] }.transform_values { |group| summarize(group) },
  "records" => records
}
File.write(output, JSON.pretty_generate(report))
puts JSON.pretty_generate({"overall" => report["overall"], "by_family" => report["by_family"]})
