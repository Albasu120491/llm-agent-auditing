require "json"

gold_path = ARGV[0] or abort "Usage: ruby score_swebench_direct.rb GOLD_LABELS DIRECT_DIR OUTPUT_JSON"
direct_dir = ARGV[1]
output = ARGV[2]
gold = JSON.parse(File.read(gold_path)).fetch("instances").each_with_object({}) { |row, map| map[row["instance_id"]] = row }
rows = Dir.glob(File.join(direct_dir, "group*.json")).sort.flat_map { |path| JSON.parse(File.read(path)) }
rows = rows.map do |row|
  label = gold.dig(row["instance_id"], "vt_label")
  normalized_decision = row["decision"] == "UNRESOLVED" ? "INSUFFICIENT_EVIDENCE" : row["decision"]
  row.merge("gold_vt_label" => label, "correct" => normalized_decision == label)
end
summary = {
  "protocol" => "external operational VT: test after last code modification before submit; not exact artifact-binding VT",
  "n" => rows.length,
  "correct" => rows.count { |row| row["correct"] },
  "accuracy" => rows.empty? ? nil : rows.count { |row| row["correct"] }.to_f / rows.length,
  "confusion" => rows.group_by { |row| [row["gold_vt_label"], row["decision"]].join(" -> ") }.transform_values(&:length),
  "by_repository" => rows.group_by { |row| gold.dig(row["instance_id"], "repository") || {"astropy" => "astropy/astropy", "django" => "django/django", "sympy" => "sympy/sympy"}.fetch(row["instance_id"].split("__").first) }.transform_values do |group|
    {"n" => group.length, "correct" => group.count { |row| row["correct"] }, "accuracy" => group.count { |row| row["correct"] }.to_f / group.length}
  end,
  "disagreements" => rows.reject { |row| row["correct"] },
  "notes" => [
    "official_resolved is unavailable for every instance and was never used for scoring",
    "A model cleanup/cleanup-file deletion interpretation can disagree with the independent last-code-modification rule",
    "Mixed or unreliable shell actions remain UNRESOLVED rather than being forced into a label",
    "One agent/run and 12 selected instances are not a benchmark estimate"
  ]
}
File.write(output, JSON.pretty_generate(summary))
puts JSON.pretty_generate(summary.reject { |key, _value| key == "disagreements" })
