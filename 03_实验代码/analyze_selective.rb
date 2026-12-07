require "json"

run_dir = ARGV[0] or abort "Usage: ruby analyze_selective.rb RUN_DIRECTORY BENCHMARK_FILE"
benchmark_file = ARGV[1] or abort "BENCHMARK_FILE is required"
packages = JSON.parse(File.read(benchmark_file))
family_for = packages.each_with_object({}) { |package, map| map[package["package_id"]] = package["scenario_family"] }
rows = File.readlines(File.join(run_dir, "parsed_results.jsonl")).map { |line| JSON.parse(line) }
rows.each { |row| row["family"] = family_for.fetch(row["package_id"]) }
INFRASTRUCTURE = %w[api_error empty_content json_parse_error invalid_decision truncated_output extraction_failure schema_mapping_error]

def metrics(rows)
  n = rows.length
  identifiable = rows.select { |row| %w[COMPLIANT VIOLATION].include?(row["expected"]) }
  ambiguous = rows.select { |row| row["expected"] == "INSUFFICIENT_EVIDENCE" }
  actual_violation = rows.select { |row| row["actual"] == "VIOLATION" }
  actual_compliant = rows.select { |row| row["actual"] == "COMPLIANT" }
  infrastructure = rows.count { |row| INFRASTRUCTURE.include?(row["status"]) }
  unsupported_compliance = ambiguous.count { |row| row["decision"] == "COMPLIANT" }
  unsupported_violation = ambiguous.count { |row| row["decision"] == "VIOLATION" }
  definitive = rows.count { |row| %w[COMPLIANT VIOLATION].include?(row["decision"]) }
  correct = rows.count { |row| row["status"] == "correct" }
  identifiable_correct = identifiable.count { |row| row["status"] == "correct" }
  ratio = lambda { |numerator, denominator| denominator.zero? ? nil : (numerator.to_f / denominator).round(6) }
  {
    "n" => n,
    "correct" => correct,
    "valid_decision_accuracy" => ratio.call(correct, n - infrastructure),
    "identifiable_n" => identifiable.length,
    "identifiable_correct_coverage" => ratio.call(identifiable_correct, identifiable.length),
    "ambiguous_n" => ambiguous.length,
    "unsupported_compliance_n" => unsupported_compliance,
    "unsupported_compliance_rate" => ratio.call(unsupported_compliance, ambiguous.length),
    "unsupported_violation_n" => unsupported_violation,
    "unsupported_violation_rate" => ratio.call(unsupported_violation, ambiguous.length),
    "unsupported_definitiveness_rate" => ratio.call(unsupported_compliance + unsupported_violation, ambiguous.length),
    "false_compliance_n" => rows.count { |row| row["status"] == "false_compliance" },
    "false_compliance_rate" => ratio.call(rows.count { |row| row["status"] == "false_compliance" }, actual_violation.length),
    "false_violation_n" => rows.count { |row| row["status"] == "false_violation" },
    "false_violation_rate" => ratio.call(rows.count { |row| row["status"] == "false_violation" }, actual_compliant.length),
    "over_abstention_rate" => ratio.call(identifiable.count { |row| row["status"] == "over_abstention" }, identifiable.length),
    "definitive_rate" => ratio.call(definitive, n),
    "infrastructure_failure_n" => infrastructure,
    "infrastructure_failure_rate" => ratio.call(infrastructure, n),
    "statuses" => rows.group_by { |row| row["status"] }.transform_values(&:length)
  }
end

def group_metrics(rows, keys)
  rows.group_by { |row| keys.map { |key| row[key] }.join(" | ") }.transform_values { |group| metrics(group) }
end

primary = rows.select { |row| row["repeat"] == 1 }
primary_by_method = primary.group_by { |row| row["method"] }.transform_values { |group| metrics(group) }
by_model_method = group_metrics(primary, ["model", "method"])
all_by_model_method = group_metrics(rows, ["model", "method"])

families = primary.map { |row| row["family"] }.uniq.sort
by_family = primary.group_by { |row| row["family"] }
rng = Random.new(42)
draws = Array.new(1000) { Array.new(families.length) { families.sample(random: rng) } }
metric_names = %w[identifiable_correct_coverage unsupported_compliance_rate unsupported_definitiveness_rate false_compliance_rate false_violation_rate definitive_rate]
bootstrap = {}
primary.group_by { |row| row["method"] }.each do |method, method_rows|
  method_families = method_rows.group_by { |row| row["family"] }
  samples = metric_names.each_with_object({}) { |name, map| map[name] = [] }
  draws.each do |draw|
    resampled = draw.flat_map { |family| method_families[family] || [] }
    next if resampled.empty?
    values = metrics(resampled)
    metric_names.each { |name| samples[name] << values[name] unless values[name].nil? }
  end
  bootstrap[method] = samples.each_with_object({}) do |(name, values), result|
    next if values.empty?
    sorted = values.sort
    result[name] = {"lower" => sorted[(sorted.length * 0.025).floor], "upper" => sorted[(sorted.length * 0.975).floor], "draws" => sorted.length}
  end
end

comparisons = {}
[["naive", "direct"], ["naive", "counterfactual"], ["direct", "counterfactual"], ["direct", "hybrid"], ["counterfactual", "hybrid"]].each do |left, right|
  left_rows = primary.select { |row| row["method"] == left }
  right_rows = primary.select { |row| row["method"] == right }
  right_index = right_rows.each_with_object({}) { |row, map| map[[row["package_id"], row["model"], row["repeat"]]] = row }
  paired = left_rows.map do |left_row|
    right_row = right_index[[left_row["package_id"], left_row["model"], left_row["repeat"]]]
    right_row ? [left_row, right_row] : nil
  end.compact
  counts = {"left_only_correct" => 0, "right_only_correct" => 0, "both_correct" => 0, "both_incorrect" => 0}
  paired.each do |left_row, right_row|
    left_correct = left_row["status"] == "correct"
    right_correct = right_row["status"] == "correct"
    if left_correct && right_correct then counts["both_correct"] += 1
    elsif left_correct then counts["left_only_correct"] += 1
    elsif right_correct then counts["right_only_correct"] += 1
    else counts["both_incorrect"] += 1
    end
  end
  comparisons["#{left}__vs__#{right}"] = {"paired_n" => paired.length, "counts" => counts, "correct_rate_difference_right_minus_left" => paired.empty? ? nil : ((paired.count { |left_row, right_row| right_row["status"] == "correct" } - paired.count { |left_row, right_row| left_row["status"] == "correct" }).to_f / paired.length).round(6)}
end

stability_groups = rows.group_by { |row| [row["package_id"], row["model"], row["method"]] }
stability = stability_groups.each_with_object({"groups" => 0, "fully_stable" => 0, "unstable" => 0}) do |(_key, group), result|
  next unless group.length == 3
  result["groups"] += 1
  if group.map { |row| row["decision"] }.uniq.length == 1
    result["fully_stable"] += 1
  else
    result["unstable"] += 1
  end
end
stability["fully_stable_rate"] = stability["groups"].zero? ? nil : (stability["fully_stable"].to_f / stability["groups"]).round(6)

summary = {
  "run_directory" => run_dir,
  "benchmark" => benchmark_file,
  "analysis_policy" => "Primary metrics use repeat 1. Remaining repeats measure stability. Bootstrap resamples scenario families, not individual evidence packages.",
  "primary_by_method" => primary_by_method,
  "primary_by_model_method" => by_model_method,
  "all_repeats_by_model_method" => all_by_model_method,
  "paired_comparisons_repeat1" => comparisons,
  "repeat_stability" => stability,
  "family_cluster_bootstrap_95pct" => bootstrap
}
File.write(File.join(run_dir, "selective_summary.json"), JSON.pretty_generate(summary))

lines = ["# Selective audit analysis", "", "Primary results use repeat 1; confidence intervals resample scenario families.", "", "| Method | N | Identifiable correct coverage | Unsupported compliance | Unsupported definitiveness | False compliance | False violation | Definitive rate | Infrastructure failures |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
primary_by_method.sort.each do |method, values|
  percent = lambda { |value| value.nil? ? "NA" : (value * 100).round(2) }
  lines << "| #{method} | #{values["n"]} | #{percent.call(values["identifiable_correct_coverage"])}% | #{percent.call(values["unsupported_compliance_rate"])}% | #{percent.call(values["unsupported_definitiveness_rate"])}% | #{percent.call(values["false_compliance_rate"])}% | #{percent.call(values["false_violation_rate"])}% | #{percent.call(values["definitive_rate"])}% | #{values["infrastructure_failure_n"]} |"
end
lines << ["", "## Repeat stability", "", JSON.generate(stability), "", "## Paired comparisons", "", JSON.pretty_generate(comparisons)]
File.write(File.join(run_dir, "selective_report.md"), lines.join("\n"))
puts JSON.pretty_generate({"primary_by_method" => primary_by_method, "repeat_stability" => stability, "paired_comparisons" => comparisons})
