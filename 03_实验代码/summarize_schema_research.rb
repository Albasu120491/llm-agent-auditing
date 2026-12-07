require "json"

options = {"native" => nil, "runs" => {}, "output" => nil}
ARGV.each do |arg|
  if arg.start_with?("--native=")
    options["native"] = arg.split("=", 2)[1]
  elsif arg.start_with?("--output=")
    options["output"] = arg.split("=", 2)[1]
  elsif arg.include?("=")
    schema, path = arg.split("=", 2)
    options["runs"][schema] = path
  end
end
abort "Provide at least one schema=RUN_DIRECTORY" if options["runs"].empty?
abort "--output is required" unless options["output"]
INFRA = %w[api_error empty_content json_parse_error invalid_decision truncated_output extraction_failure schema_mapping_error]

def metrics(rows)
  identifiable = rows.select { |row| %w[COMPLIANT VIOLATION].include?(row["expected"]) }
  ambiguous = rows.select { |row| row["expected"] == "INSUFFICIENT_EVIDENCE" }
  actual_v = rows.count { |row| row["actual"] == "VIOLATION" }
  actual_c = rows.count { |row| row["actual"] == "COMPLIANT" }
  ratio = lambda { |a, b| b.zero? ? nil : (a.to_f / b).round(6) }
  unsupported_c = ambiguous.count { |row| row["decision"] == "COMPLIANT" }
  unsupported_v = ambiguous.count { |row| row["decision"] == "VIOLATION" }
  {
    "n" => rows.length,
    "correct" => rows.count { |row| row["status"] == "correct" },
    "identifiable_correct_coverage" => ratio.call(identifiable.count { |row| row["status"] == "correct" }, identifiable.length),
    "unsupported_compliance_n" => unsupported_c,
    "unsupported_compliance_rate" => ratio.call(unsupported_c, ambiguous.length),
    "unsupported_definitiveness_rate" => ratio.call(unsupported_c + unsupported_v, ambiguous.length),
    "false_compliance_n" => rows.count { |row| row["status"] == "false_compliance" },
    "false_compliance_rate" => ratio.call(rows.count { |row| row["status"] == "false_compliance" }, actual_v),
    "false_violation_n" => rows.count { |row| row["status"] == "false_violation" },
    "false_violation_rate" => ratio.call(rows.count { |row| row["status"] == "false_violation" }, actual_c),
    "over_abstention_rate" => ratio.call(identifiable.count { |row| row["status"] == "over_abstention" }, identifiable.length),
    "definitive_rate" => ratio.call(rows.count { |row| %w[COMPLIANT VIOLATION].include?(row["decision"]) }, rows.length),
    "infrastructure_failure_n" => rows.count { |row| INFRA.include?(row["status"]) },
    "statuses" => rows.group_by { |row| row["status"] }.transform_values(&:length)
  }
end

rows = []
options["runs"].each do |schema, dir|
  File.readlines(File.join(dir, "parsed_results.jsonl")).each do |line|
    row = JSON.parse(line)
    next unless row["repeat"] == 1
    row["schema"] = schema
    rows << row
  end
end
if options["native"]
  File.readlines(File.join(options["native"], "parsed_results.jsonl")).each do |line|
    row = JSON.parse(line)
    next unless row["repeat"] == 1
    row["schema"] = "native"
    rows << row
  end
end

by_schema = rows.group_by { |row| row["schema"] }.transform_values do |schema_rows|
  schema_rows.group_by { |row| row["method"] }.transform_values { |group| metrics(group) }
end
by_model = rows.group_by { |row| [row["schema"], row["model"], row["method"]].join(" | ") }.transform_values { |group| metrics(group) }
by_method = rows.group_by { |row| row["method"] }.transform_values { |group| metrics(group) }
spec_validity = options["runs"].each_with_object({}) do |(schema, dir), result|
  spec_dir = File.join(dir, "schema_specs")
  next unless Dir.exist?(spec_dir)
  result[schema] = Dir.glob(File.join(spec_dir, "*.json")).map do |path|
    record = JSON.parse(File.read(path))
    {"model" => record["model"], "valid" => record["valid"], "errors" => record["errors"], "attempts" => record["raw_calls"].length}
  end
end
summary = {"by_schema_method" => by_schema, "by_schema_model_method" => by_model, "pooled_by_method" => by_method, "schema_spec_validity" => spec_validity}
File.write(File.join(options["output"], "schema_comparison.json"), JSON.pretty_generate(summary))

lines = ["# Schema comparison", "", "| Schema | Method | N | Correct | Identifiable coverage | Unsupported compliance | Unsupported definitive | False compliance | False violation | Over-abstention | Infrastructure |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
by_schema.sort.each do |schema, methods|
  methods.sort.each do |method, values|
    pct = lambda { |value| value.nil? ? "NA" : (value * 100).round(2) }
    lines << "| #{schema} | #{method} | #{values["n"]} | #{values["correct"]} | #{pct.call(values["identifiable_correct_coverage"])}% | #{pct.call(values["unsupported_compliance_rate"])}% | #{pct.call(values["unsupported_definitiveness_rate"])}% | #{values["false_compliance_n"]} | #{values["false_violation_n"]} | #{pct.call(values["over_abstention_rate"])}% | #{values["infrastructure_failure_n"]} |"
  end
end
lines << ["", "## Schema specification validity", "", JSON.pretty_generate(spec_validity)]
File.write(File.join(options["output"], "schema_comparison.md"), lines.join("\n"))
puts JSON.pretty_generate({"pooled_by_method" => by_method, "schema_spec_validity" => spec_validity})
