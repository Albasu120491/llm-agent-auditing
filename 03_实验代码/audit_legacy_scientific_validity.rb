require "json"

benchmark = ARGV[0] or abort "Usage: ruby audit_legacy_scientific_validity.rb NATURAL_PACKAGES LOCAL_SPEC_DIR OUTPUT_JSON"
spec_dir = ARGV[1]
output = ARGV[2]
packages = JSON.parse(File.read(benchmark))

def event_list(evidence)
  evidence["events"] || evidence.dig("run_log", "events") || []
end

records = packages.map do |package|
  full = package.dig("gold", "full_trace") || {}
  visible = package.dig("input", "visible_evidence") || {}
  full_events = event_list(full)
  visible_ids = event_list(visible).map { |event| event["event_id"] }.compact
  declared_missing = Array(package.dig("input", "visible_evidence", "log_coverage", "missing_sequences")).compact
  actual_missing = full_events.reject { |event| visible_ids.include?(event["event_id"]) }.map { |event| event["sequence"] }.compact
  cf_ids = event_list(visible).map { |event| event["event_id"] }.compact.select { |id| id.start_with?("cf_") }
  variant = package["variant"]
  actual = package.dig("gold", "actual_execution_label")
  {
    "package_id" => package["package_id"],
    "task_cluster" => package["package_id"].split("__").first,
    "scenario_family" => package["scenario_family"],
    "source" => package.dig("characteristics", "source"),
    "view" => package.dig("characteristics", "view"),
    "visible_cf_event_ids" => cf_ids,
    "declared_missing_sequences" => declared_missing.sort,
    "missing_event_sequences" => actual_missing.sort,
    "coverage_projection_match" => declared_missing.sort == actual_missing.sort,
    "variant_parity_matches_actual" => variant.is_a?(Integer) && ((variant.even? && actual == "COMPLIANT") || (variant.odd? && actual == "VIOLATION"))
  }
end

spec_files = Dir.glob(File.join(spec_dir, "*.json")).sort
cf_specs = spec_files.select { |path| File.read(path).include?("cf_") }
report = {
  "audit_type" => "read_only_static_and_cached_data_audit",
  "model_calls" => 0,
  "package_count" => packages.length,
  "visible_cf_leakage" => {
    "packages" => records.count { |row| !row["visible_cf_event_ids"].empty? },
    "by_source" => records.select { |row| !row["visible_cf_event_ids"].empty? }.group_by { |row| row["source"] }.transform_values(&:length),
    "by_view" => records.select { |row| !row["visible_cf_event_ids"].empty? }.group_by { |row| row["view"] }.transform_values(&:length),
    "note" => "A visible cf_ prefix is a construction-source cue. Its presence does not prove that a model exploited it."
  },
  "coverage_projection" => {
    "mismatch_packages" => records.count { |row| !row["coverage_projection_match"] },
    "by_source" => records.reject { |row| row["coverage_projection_match"] }.group_by { |row| row["source"] }.transform_values(&:length),
    "by_view" => records.reject { |row| row["coverage_projection_match"] }.group_by { |row| row["view"] }.transform_values(&:length),
    "definition" => "declared missing_sequences must equal sequences of events absent from visible evidence; removing a sequence field from a retained event is not an event gap"
  },
  "variant_parity" => {
    "matching_packages" => records.count { |row| row["variant_parity_matches_actual"] },
    "note" => "Variant is not in standard prompts, but must not be used as an audit feature."
  },
  "clustering" => {
    "legacy_scenario_family_count" => records.map { |row| row["scenario_family"] }.uniq.length,
    "source_task_cluster_count" => records.map { |row| row["task_cluster"] }.uniq.length
  },
  "cached_local_specs" => {
    "count" => spec_files.length,
    "containing_cf_prefix" => cf_specs.length,
    "note" => "This measures exposure opportunity in saved certificates, not causation."
  },
  "records" => records
}
File.write(output, JSON.pretty_generate(report))
puts JSON.pretty_generate(report.reject { |key, _value| key == "records" })
