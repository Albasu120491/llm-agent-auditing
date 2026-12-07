require "json"

output = ARGV[0] or abort "Usage: ruby summarize_gold_free_reanalysis.rb OUTPUT_JSON RUN_DIR..."
runs = ARGV[1..-1].map do |dir|
  rows = File.readlines(File.join(dir, "parsed_results.jsonl")).map { |line| JSON.parse(line) }
  summary = JSON.parse(File.read(File.join(dir, "selective_summary.json")))
  schema = rows.select { |row| row["method"] == "full_schema_v2" }.each_with_object({}) { |row, map| map[[row["package_id"], row["model"], row["repeat"]]] = row["decision"] }
  cascade = rows.select { |row| row["method"] == "gold_free_cascade_v2" }
  disagreements = cascade.select { |row| row["status"] == "unwarranted_compliance" || row["status"] == "over_abstention" }
  {
    "run" => File.basename(dir),
    "directory" => dir,
    "clusters" => summary["cluster_count"],
    "local_proof_v2" => summary.dig("primary_by_method", "local_proof_v2"),
    "full_schema_v2" => summary.dig("primary_by_method", "full_schema_v2"),
    "gold_free_cascade_v2" => summary.dig("primary_by_method", "gold_free_cascade_v2"),
    "cascade_vs_full_schema_decision_differences" => cascade.count { |row| schema[[row["package_id"], row["model"], row["repeat"]]] != row["decision"] },
    "legacy_gold_disagreements" => {
      "rows" => disagreements.length,
      "unique_packages" => disagreements.map { |row| row["package_id"] }.uniq.length,
      "by_status_family_view" => disagreements.group_by { |row| [row["status"], row["scenario_family"], row["view"], row["expected"], row["actual"], row["decision"]].join(" | ") }.transform_values(&:length)
    }
  }
end
report = {
  "protocol" => "gold_free_cascade_v2",
  "model_calls" => 0,
  "expected_semantics" => "Metrics are scored against legacy cached v1 expected labels. v2 intentionally changes after_hash binding and approval-result requirements; disagreements are reported separately and are not automatically execution errors.",
  "headline_caution" => "Old conservative-cascade perfect scores were oracle-routed and are not reproduced here. These cached reanalyses are sensitivity analyses, not new prospective model evaluations.",
  "runs" => runs
}
File.write(output, JSON.pretty_generate(report))
puts JSON.pretty_generate(report)
