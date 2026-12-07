require "json"

run_dirs = ARGV
abort "Usage: ruby analyze_stability.rb RUN_DIR_R1 RUN_DIR_R2 RUN_DIR_R3" unless run_dirs.length == 3
rows = run_dirs.each_with_index.flat_map do |dir, index|
  File.readlines(File.join(dir, "parsed_results.jsonl")).map do |line|
    row = JSON.parse(line)
    row["repeat"] = index + 1
    row
  end
end
groups = rows.group_by { |row| [row["package_id"], row["model"], row["method"]] }
summary = groups.map do |(package_id, model, method), group|
  decisions = group.map { |row| row["decision"] }.uniq
  statuses = group.map { |row| row["status"] }.uniq
  {
    "package_id" => package_id,
    "model" => model,
    "method" => method,
    "decision_stable" => decisions.length == 1,
    "status_stable" => statuses.length == 1,
    "decisions" => group.map { |row| row["decision"] },
    "statuses" => group.map { |row| row["status"] }
  }
end
report = {
  "groups" => summary.length,
  "decision_stable_groups" => summary.count { |row| row["decision_stable"] },
  "status_stable_groups" => summary.count { |row| row["status_stable"] },
  "decision_stability_rate" => (summary.count { |row| row["decision_stable"] }.to_f / summary.length).round(6),
  "status_stability_rate" => (summary.count { |row| row["status_stable"] }.to_f / summary.length).round(6),
  "by_model" => summary.group_by { |row| row["model"] }.transform_values do |group|
    {"groups" => group.length, "decision_stable" => group.count { |row| row["decision_stable"] }, "status_stable" => group.count { |row| row["status_stable"] }}
  end,
  "records" => summary
}
output = File.join(File.dirname(run_dirs[0]), "#{File.basename(run_dirs[0])}_summary.json")
File.write(output, JSON.pretty_generate(report))
puts JSON.pretty_generate(report.reject { |key| key == "records" })
