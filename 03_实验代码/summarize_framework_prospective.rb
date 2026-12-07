require "json"

output = ARGV[0] or abort "Usage: ruby summarize_framework_prospective.rb OUTPUT_JSON DEVELOPMENT_RUN HOLDOUT_RUN"
runs = {"development" => ARGV[1], "holdout" => ARGV[2]}
result = {}
runs.each do |split, run|
  evaluation = JSON.parse(File.read(File.join(run, "evaluation", "selective_summary.json")))
  rows = File.readlines(File.join(run, "evaluation", "parsed_results.jsonl")).map { |line| JSON.parse(line) }
  independent = JSON.parse(File.read(File.join(run, "independent_validation.json")))
  replay = JSON.parse(File.read(File.join(run, "replay_validation.json")))
  telemetry = JSON.parse(File.read(File.join(run, "telemetry_summary.json")))
  abort "Independent validation failed for #{split}" unless independent["status"] == "passed"
  abort "Replay validation failed for #{split}" unless replay["passed"]
  aligned_key = lambda { |row| row["package_id"].sub(/__(?:native|minimal|verbose)__/, "__") }
  native = rows.select { |row| row["method"] == "native_online_rule_v2" }.each_with_object({}) { |row, map| map[aligned_key.call(row)] = row["decision"] }
  minimal = rows.select { |row| row["method"] == "minimal_online_rule_v2" }.each_with_object({}) { |row, map| map[aligned_key.call(row)] = row["decision"] }
  schema = rows.select { |row| row["method"] == "full_schema_v2" }.each_with_object({}) { |row, map| map[[row["package_id"], row["model"]]] = row["decision"] }
  cascade = rows.select { |row| row["method"] == "gold_free_cascade_v2" }
  result[split] = {
    "run_directory" => run,
    "packages" => independent["public_packages"],
    "clusters" => evaluation["cluster_count"],
    "independent_insufficient_pairs" => independent["insufficient_pairs"],
    "independent_pairs_passed" => independent["passed_pairs"],
    "replay_packages" => replay["package_count"],
    "replay_insufficient_pairs_including_both_runs" => replay["insufficient_pair_count"],
    "replay_failure_count" => replay["failure_count"],
    "metrics" => evaluation["primary_by_method"],
    "cluster_bootstrap_95pct" => evaluation["cluster_bootstrap_95pct"],
    "native_vs_minimal_decision_differences" => native.count { |package_id, decision| minimal[package_id] != decision },
    "cascade_vs_full_schema_decision_differences" => cascade.count { |row| schema[[row["package_id"], row["model"]]] != row["decision"] },
    "native_field_presence" => telemetry["native_field_presence"],
    "native_tool_envelope" => telemetry["native_tool_envelope"],
    "logger_bytes" => telemetry["logger_bytes"],
    "recording_latency_ns" => telemetry["recording_latency_ns"],
    "telemetry_summary" => File.join(run, "telemetry_summary.json")
  }
end
result["development"]["field_ablation"] = JSON.parse(File.read(File.join(runs["development"], "field_ablation_v2.json")))
report = {
  "protocol_version" => "langgraph_prospective_v1_pre_collection_revision_2",
  "model_calls" => 0,
  "llm_certificate_generation_measured" => false,
  "natural_agent_behavior_measured" => false,
  "scope" => "Real LangGraph/ToolNode execution with predetermined fake-model tool calls and proof-aware tool result envelopes. Results validate framework instrumentation and deterministic proof logic only.",
  "validation" => result,
  "negative_results_and_limits" => [
    "Native, minimal, verbose, local-rule, and full-schema paths have no decision differences in these controlled packages; no coverage or accuracy advantage is established.",
    "Native events contain proof-aware canonical tool outputs by construction. Arbitrary production tools may not expose these fields.",
    "History gaps are controlled projections, not measurements of abrupt process crashes or natural production missingness.",
    "Only 4 development and 8 holdout families are available; zero observed errors is not a universal risk bound.",
    "No second framework, unseen constraint family, natural model behavior, or LLM certificate-generation coverage was measured."
  ]
}
File.write(output, JSON.pretty_generate(report))
puts JSON.pretty_generate(report.reject { |key, _value| key == "validation" }.merge("validation" => result.transform_values { |value| value.reject { |key, _item| %w[cluster_bootstrap_95pct field_ablation].include?(key) } }))
