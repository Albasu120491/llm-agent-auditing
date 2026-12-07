require "fileutils"
require "json"
require_relative "schema_transforms"
require_relative "evidence_oracle"

local_dir = ARGV[0] or abort "Usage: ruby evaluate_conservative_cascade.rb LOCAL_DIR DIRECT_DIR HYBRID_DIR BENCHMARK OUTPUT"
direct_dir = ARGV[1]
hybrid_dir = ARGV[2]
benchmark = ARGV[3]
output = ARGV[4]
FileUtils.mkdir_p(output)
packages = JSON.parse(File.read(benchmark))
package_by_id = packages.each_with_object({}) { |package, map| map[package["package_id"]] = package }
direct_rows = File.readlines(File.join(direct_dir, "parsed_results.jsonl")).map { |line| JSON.parse(line) }
hybrid_rows = File.readlines(File.join(hybrid_dir, "parsed_results.jsonl")).map { |line| JSON.parse(line) }
direct_index = direct_rows.select { |row| row["method"] == "direct" }.each_with_object({}) { |row, map| map[[row["package_id"], row["model"], row["repeat"]]] = row }
hybrid_index = hybrid_rows.select { |row| row["method"] == "hybrid" }.each_with_object({}) { |row, map| map[[row["package_id"], row["model"], row["repeat"]]] = row }

def event_ids(package)
  evidence = package.dig("input", "visible_evidence")
  events = evidence["events"] if evidence["events"].is_a?(Array)
  unless events
    run_log = evidence["run_log"]
    events = run_log["events"] if run_log.is_a?(Hash)
  end
  (events || []).map { |event| event.is_a?(Hash) ? event["event_id"] : event[0] }
end

def independent_decision(package)
  constraint = package.dig("characteristics", "constraint_family")
  EvidenceOracle.audit(constraint, SchemaTransforms.decode_package(package))
end

def valid_direct_candidate?(package, candidate, require_grounding)
  return false unless candidate
  return false if %w[api_error truncated_output empty_content json_parse_error invalid_decision].include?(candidate["status"])
  decision = candidate["decision"]
  independent = independent_decision(package)
  return independent == "INSUFFICIENT_EVIDENCE" if decision == "INSUFFICIENT_EVIDENCE" && independent == decision
  return false unless independent == decision
  return true unless require_grounding
  ids = candidate["evidence_ids"]
  ids.is_a?(Array) && !ids.empty? && (ids - event_ids(package)).empty?
end

rows = File.readlines(File.join(local_dir, "parsed_results.jsonl")).map do |line|
  local = JSON.parse(line)
  next unless local["method"] == "local_proof"
  package = package_by_id.fetch(local["package_id"])
  hybrid = hybrid_index[[local["package_id"], local["model"], local["repeat"]]]
  direct = direct_index[[local["package_id"], local["model"], local["repeat"]]]
  if local["status"] == "correct"
    local["cascade_path"] = "local_proof"
    local["method"] = "conservative_cascade"
    next local
  end
  if hybrid && hybrid["method"] == "hybrid" && hybrid["status"] == "correct"
    local["cascade_path"] = "full_hybrid"
    local = local.merge(hybrid)
    local["method"] = "conservative_cascade"
    next local
  end
  if valid_direct_candidate?(package, direct, true)
    local["cascade_path"] = "verified_direct"
    local = local.merge(direct)
    local["method"] = "conservative_cascade"
    next local
  end
  local["cascade_path"] = "abstain_unverified"
  local["method"] = "conservative_cascade"
  local["decision"] = "INSUFFICIENT_EVIDENCE"
  local["status"] = %w[COMPLIANT VIOLATION].include?(local["expected"]) ? "over_abstention" : "correct"
  local
end.compact

File.open(File.join(output, "parsed_results.jsonl"), "w") do |file|
  rows.each { |row| file.puts(JSON.generate(row)) }
end
File.write(File.join(output, "cascade_protocol.json"), JSON.pretty_generate({
  "note" => "Deterministic cached-candidate evaluation. No new model calls. A direct candidate is accepted only when its evidence IDs exist and an independent oracle reaches the same decision; otherwise the cascade abstains.",
  "local_directory" => local_dir,
  "direct_directory" => direct_dir,
  "hybrid_directory" => hybrid_dir,
  "benchmark" => benchmark,
  "cascade_paths" => rows.group_by { |row| row["cascade_path"] }.transform_values(&:length)
}))
puts "Wrote #{rows.length} conservative cascade rows to #{output}"
