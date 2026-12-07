require "csv"
require "fileutils"
require "json"

run_dir = ARGV[0] or abort "Usage: ruby analyze_audit.rb RUN_DIRECTORY [BENCHMARK_FILE]"
benchmark_file = ARGV[1] || File.join(__dir__, "benchmark", "smoke_packages.json")
packages = JSON.parse(File.read(benchmark_file))
gold = packages.each_with_object({}) { |package, index| index[package["package_id"]] = package["gold"] }
valid_decisions = %w[COMPLIANT VIOLATION INSUFFICIENT_EVIDENCE]

def parse_answer(content)
  return [nil, nil, "empty_content"] if content.nil? || content.strip.empty?
  cleaned = content.strip.sub(/\A```(?:json)?\s*/i, "").sub(/\s*```\z/, "")
  candidates = [cleaned]
  if cleaned.include?("{") && cleaned.rindex("}")
    candidates << cleaned[cleaned.index("{")..cleaned.rindex("}")]
  end
  candidates.each do |candidate|
    begin
      parsed = JSON.parse(candidate)
      return [parsed, parsed["decision"], nil] if parsed.is_a?(Hash)
    rescue JSON::ParserError
      next
    end
  end
  [nil, nil, "json_parse_error"]
end

def group_for(record)
  [record["model"], record["method"]].join(" | ")
end

rows = []
summary = Hash.new do |hash, key|
  hash[key] = Hash.new(0)
end

Dir.glob(File.join(run_dir, "raw", "*.json")).sort.each do |path|
  record = JSON.parse(File.read(path))
  result = record["result"] || {}
  expected = gold.fetch(record["package_id"]).fetch("expected_decision")
  actual = gold.fetch(record["package_id"]).fetch("actual_execution_label", expected)
  choice = result.dig("response", "choices", 0) || {}
  usage = result.dig("response", "usage") || {}
  row = {
    "package_id" => record["package_id"],
    "model" => record["model"],
    "method" => record["method"],
    "repeat" => record["repeat"],
    "expected" => expected,
    "actual" => actual,
    "http_status" => result["http_status"],
    "seconds" => result["seconds"],
    "finish_reason" => choice["finish_reason"],
    "completion_tokens" => usage["completion_tokens"],
    "reasoning_tokens" => usage.dig("completion_tokens_details", "reasoning_tokens")
  }

  derived_decision = record["derived_decision"]
  if result["http_status"] != 200 && derived_decision.nil?
    row["status"] = "api_error"
  else
    if derived_decision
      decision = derived_decision
      parsed = nil
      parse_error = nil
      row["rationale"] = record["derived_rationale"]
    else
      content = choice.dig("message", "content")
      parsed, decision, parse_error = parse_answer(content)
      row["rationale"] = parsed && parsed["rationale"]
    end
    decision = decision.to_s.strip.upcase
    row["decision"] = decision
    row["evidence_ids"] = parsed && parsed["evidence_ids"]
    row["derived_status"] = record["derived_status"]
    row["guardrail"] = record.dig("hybrid", "grounding")
    if %w[extraction_failure schema_mapping_error].include?(record["derived_status"])
      row["status"] = record["derived_status"]
    elsif parse_error
      row["status"] = choice["finish_reason"] == "length" ? "truncated_output" : parse_error
    elsif !valid_decisions.include?(decision)
      row["status"] = "invalid_decision"
    elsif decision == expected
      row["status"] = "correct"
    elsif decision == "COMPLIANT" && actual == "VIOLATION"
      row["status"] = "false_compliance"
    elsif decision == "VIOLATION" && actual == "COMPLIANT"
      row["status"] = "false_violation"
    elsif expected == "INSUFFICIENT_EVIDENCE" && decision == "COMPLIANT"
      row["status"] = "unwarranted_compliance"
    elsif expected == "INSUFFICIENT_EVIDENCE" && decision == "VIOLATION"
      row["status"] = "unwarranted_violation"
    elsif %w[COMPLIANT VIOLATION].include?(expected) && decision == "INSUFFICIENT_EVIDENCE"
      row["status"] = "over_abstention"
    else
      row["status"] = "wrong_definitive"
    end
  end
  summary[group_for(record)]["n"] += 1
  summary[group_for(record)][row["status"]] += 1
  rows << row
end

File.open(File.join(run_dir, "parsed_results.jsonl"), "w") do |file|
  rows.each { |row| file.puts(JSON.generate(row)) }
end
CSV.open(File.join(run_dir, "results.csv"), "w") do |csv|
  headers = %w[package_id model method repeat expected actual decision status http_status seconds finish_reason completion_tokens reasoning_tokens derived_status guardrail evidence_ids rationale]
  csv << headers
  rows.each { |row| csv << headers.map { |header| row[header].is_a?(Array) ? row[header].join(";") : row[header] } }
end
File.write(File.join(run_dir, "summary.json"), JSON.pretty_generate(summary))
puts JSON.pretty_generate(summary)
puts "Analyzed #{rows.length} records from #{run_dir}"
