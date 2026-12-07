require "digest"
require "fileutils"
require "json"
require_relative "gold_free_cascade_v3"

public_path = ARGV[0] or abort "Usage: ruby score_llm_audits.rb PUBLIC GOLD DIRECT_DIR LOCAL_SPEC_DIR OUTPUT_DIR"
gold_path = ARGV[1]
direct_dir = ARGV[2]
local_dir = ARGV[3]
output = ARGV[4]
public_packages = JSON.parse(File.read(public_path))
gold_records = JSON.parse(File.read(gold_path))
gold_by_id = gold_records.each_with_object({}) { |record, map| map[record["package_id"]] = record["gold"] || record }
FileUtils.mkdir_p(output)
UNRESOLVED = %w[UNRESOLVED INSUFFICIENT_EVIDENCE].freeze
VALID = %w[COMPLIANT VIOLATION UNRESOLVED INSUFFICIENT_EVIDENCE].freeze

def logger_for(package)
  package.dig("characteristics", "logger") || package.dig("characteristics", "logger_view")
end

def score(decision, expected, actual, unresolved)
  return "correct" if decision == expected || (unresolved.include?(decision) && unresolved.include?(expected))
  return "false_compliance" if decision == "COMPLIANT" && actual == "VIOLATION"
  return "false_violation" if decision == "VIOLATION" && actual == "COMPLIANT"
  return "unwarranted_compliance" if unresolved.include?(expected) && decision == "COMPLIANT"
  return "unwarranted_violation" if unresolved.include?(expected) && decision == "VIOLATION"
  return "over_abstention" if %w[COMPLIANT VIOLATION].include?(expected) && unresolved.include?(decision)
  "wrong_definitive"
end

def row(package, gold, method, candidate, unresolved)
  expected = gold["expected_decision"] || gold["actual_execution_label"]
  expected = "UNRESOLVED" unless VALID.include?(expected)
  actual = gold["actual_execution_label"]
  operational = candidate["operational_status"].to_s.downcase
  status = %w[api_error invalid_decision extraction_failure schema_mapping_error invalid_proof].include?(operational) ? operational : score(candidate["decision"], expected, actual, unresolved)
  {
    "package_id" => package["package_id"], "input_hash" => Digest::SHA256.hexdigest(JSON.generate(package.dig("input", "visible_evidence"))),
    "model" => "kimi-k3.1-pro", "method" => method, "repeat" => 1,
    "expected" => expected, "actual" => actual, "decision" => candidate["decision"], "status" => status,
    "operational_status" => operational, "proof_valid" => candidate["proof_valid"],
    "failure_reasons" => candidate["failure_reasons"], "cascade_path" => candidate["cascade_path"],
    "scenario_family" => package["scenario_family"], "cluster_id" => package["cluster_id"],
    "source" => package["split"].to_s.include?("natural") ? "natural" : "controlled_counterfactual",
    "view" => package.dig("characteristics", "view"), "schema" => logger_for(package),
    "evidence_ids" => candidate["evidence_ids"], "rationale" => candidate["rationale"],
    "seconds" => nil, "total_tokens" => nil
  }
end

def load_records(directory, task_id)
  path = File.join(directory, "#{task_id}.json")
  return {} unless File.exist?(path)
  JSON.parse(File.read(path)).each_with_object({}) { |record, map| map[record["package_id"]] = record }
rescue JSON::ParserError
  {}
end

rows = []
public_packages.each do |package|
  task_id = package["package_id"].split("__").first
  gold = gold_by_id.fetch(package["package_id"])
  spec_record = load_records(local_dir, task_id)[package["package_id"]]
  direct_record = load_records(direct_dir, task_id)[package["package_id"]]
  direct_decision = direct_record && direct_record["decision"].to_s.upcase
  direct_decision = "UNRESOLVED" if direct_decision == "INSUFFICIENT_EVIDENCE"
  direct = if direct_record.nil?
    {"decision" => "UNRESOLVED", "operational_status" => "api_error", "proof_valid" => false, "failure_reasons" => ["missing_direct_result"]}
  elsif !VALID.include?(direct_decision)
    {"decision" => "UNRESOLVED", "operational_status" => "invalid_decision", "proof_valid" => false, "failure_reasons" => ["invalid_direct_decision"]}
  else
    {"decision" => direct_decision, "operational_status" => "llm_direct", "proof_valid" => false, "failure_reasons" => [], "evidence_ids" => direct_record["evidence_ids"], "rationale" => direct_record["rationale"]}
  end
  rows << row(package, gold, "direct", direct, UNRESOLVED)

  canonical_package = JSON.parse(JSON.generate(package))
  canonical_package["characteristics"] = canonical_package["characteristics"].merge("schema" => "native", "serialization" => "flat_events")
  candidates = GoldFreeCascadeV3.evaluate(canonical_package, spec_record)
  rows << row(package, gold, "local_proof_llm", candidates.fetch("local_proof_v3"), UNRESOLVED)
  rows << row(package, gold, "cascade_llm", candidates.fetch("gold_free_cascade_v3"), UNRESOLVED)

  local = candidates.fetch("local_proof_v3")
  fallback = if local["proof_valid"] && %w[COMPLIANT VIOLATION].include?(local["decision"])
    local.merge("cascade_path" => "local_proof_llm")
  elsif direct["operational_status"] == "llm_direct" && %w[COMPLIANT VIOLATION].include?(direct["decision"])
    direct.merge("cascade_path" => "unverified_direct_fallback")
  else
    {"decision" => "UNRESOLVED", "operational_status" => "UNRESOLVED", "proof_valid" => false, "failure_reasons" => ["no_llm_proof_or_direct_definitive"], "cascade_path" => "abstain_unverified"}
  end
  rows << row(package, gold, "simple_direct_fallback", fallback, UNRESOLVED)
end
File.open(File.join(output, "parsed_results.jsonl"), "w") { |file| rows.each { |row| file.puts(JSON.generate(row)) } }
File.write(File.join(output, "cascade_protocol.json"), JSON.pretty_generate({"protocol_version" => "icml_autoresearch_v1", "llm_worker" => "new-provider/kimi-k3.1-pro", "gold_boundary" => "public input only during generation; gold joined during scoring", "repeat_policy" => "primary repeat 1; no semantic repair retries"}))
puts "Wrote #{rows.length} LLM audit rows to #{output}"
