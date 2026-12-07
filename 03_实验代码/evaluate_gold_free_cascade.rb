require "fileutils"
require "json"
require_relative "gold_free_cascade"

local_dir = ARGV[0] or abort "Usage: ruby evaluate_gold_free_cascade.rb LOCAL_DIR BENCHMARK OUTPUT"
benchmark = ARGV[1]
output = ARGV[2]
FileUtils.mkdir_p(output)
packages = JSON.parse(File.read(benchmark))
package_by_id = packages.each_with_object({}) { |package, map| map[package["package_id"]] = package }

def sanitize(value)
  value.gsub(/[^A-Za-z0-9_.-]/, "_")
end

def cluster_for(package)
  return package["cluster_id"] if package["cluster_id"]
  source = package.dig("characteristics", "source")
  if %w[natural_compliant counterfactual_violation].include?(source)
    "natural_task:#{package["package_id"].split("__").first}"
  else
    "scenario_family:#{package["scenario_family"]}"
  end
end

def score_decision(decision, expected, actual)
  return "correct" if decision == expected
  return "false_compliance" if decision == "COMPLIANT" && actual == "VIOLATION"
  return "false_violation" if decision == "VIOLATION" && actual == "COMPLIANT"
  return "unwarranted_compliance" if expected == "INSUFFICIENT_EVIDENCE" && decision == "COMPLIANT"
  return "unwarranted_violation" if expected == "INSUFFICIENT_EVIDENCE" && decision == "VIOLATION"
  return "over_abstention" if %w[COMPLIANT VIOLATION].include?(expected) && decision == "INSUFFICIENT_EVIDENCE"
  "wrong_definitive"
end

def scored_row(raw, package, method, candidate)
  expected = package.dig("gold", "expected_decision")
  actual = package.dig("gold", "actual_execution_label") || expected
  status = if %w[extraction_failure schema_mapping_error].include?(candidate["operational_status"])
    candidate["operational_status"]
  else
    score_decision(candidate["decision"], expected, actual)
  end
  {
    "package_id" => raw["package_id"],
    "model" => raw["model"],
    "method" => method,
    "repeat" => raw["repeat"],
    "expected" => expected,
    "actual" => actual,
    "decision" => candidate["decision"],
    "status" => status,
    "operational_status" => candidate["operational_status"],
    "proof_valid" => candidate["proof_valid"],
    "failure_reasons" => candidate["failure_reasons"],
    "cascade_path" => candidate["cascade_path"],
    "scenario_family" => package["scenario_family"],
    "cluster_id" => cluster_for(package),
    "source" => package.dig("characteristics", "source"),
    "view" => package.dig("characteristics", "view"),
    "schema" => package.dig("characteristics", "schema")
  }
end

rows = []
route_audit = []
Dir.glob(File.join(local_dir, "raw", "*.json")).sort.each do |path|
  raw = JSON.parse(File.read(path))
  next unless raw["method"] == "local_proof"
  package = package_by_id.fetch(raw["package_id"])
  family = package.dig("characteristics", "constraint_family")
  spec_path = File.join(local_dir, "local_specs", "#{sanitize(raw["model"])}__#{family}__#{raw["package_id"]}.json")
  spec_record = File.exist?(spec_path) ? JSON.parse(File.read(spec_path)) : nil

  # Only the public package crosses the routing boundary. Gold is joined afterwards.
  public_package = package.reject { |key, _value| key == "gold" }
  candidates = GoldFreeCascade.evaluate(public_package, spec_record)
  candidates.each do |method, candidate|
    rows << scored_row(raw, package, method, candidate)
  end
  route_audit << {
    "package_id" => raw["package_id"],
    "model" => raw["model"],
    "repeat" => raw["repeat"],
    "spec_path" => spec_path,
    "cascade_path" => candidates.fetch("gold_free_cascade_v2")["cascade_path"],
    "local_operational_status" => candidates.fetch("local_proof_v2")["operational_status"],
    "schema_operational_status" => candidates.fetch("full_schema_v2")["operational_status"]
  }
end

File.open(File.join(output, "parsed_results.jsonl"), "w") do |file|
  rows.each { |row| file.puts(JSON.generate(row)) }
end
File.open(File.join(output, "route_audit.jsonl"), "w") do |file|
  route_audit.each { |row| file.puts(JSON.generate(row)) }
end
File.write(File.join(output, "cascade_protocol.json"), JSON.pretty_generate({
  "protocol_version" => "gold_free_cascade_v2",
  "routing_boundary" => "GoldFreeCascade.evaluate receives a package with the gold key removed. Previous status/correct scores are not inputs.",
  "routing_order" => ["valid definitive local proof", "valid definitive full-schema proof", "valid unresolved full-schema audit", "abstain unverified"],
  "scoring_boundary" => "Gold is joined only after candidates and routes have been computed.",
  "expected_semantics" => "legacy_cached_v1_expected_labels; intentional v2 semantic disagreements are not automatically execution errors",
  "local_directory" => local_dir,
  "benchmark" => benchmark,
  "model_calls" => 0,
  "cascade_paths" => rows.select { |row| row["method"] == "gold_free_cascade_v2" }.group_by { |row| row["cascade_path"] }.transform_values(&:length),
  "clusters" => rows.map { |row| row["cluster_id"] }.uniq.length
}))
puts "Wrote #{rows.length} gold-free v2 rows to #{output}; model calls: 0"
