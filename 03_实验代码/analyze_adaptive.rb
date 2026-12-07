require "fileutils"
require "json"

local_dir = ARGV[0] or abort "Usage: ruby analyze_adaptive.rb LOCAL_DIR DIRECT_DIR BENCHMARK"
direct_dir = ARGV[1]
benchmark = ARGV[2]
output = ARGV[3] || local_dir
FileUtils.mkdir_p(output)
direct_rows = File.readlines(File.join(direct_dir, "parsed_results.jsonl")).map { |line| JSON.parse(line) }
index = direct_rows.select { |row| row["method"] == "direct" }.each_with_object({}) { |row, map| map[[row["package_id"], row["model"], row["repeat"]]] = row }
rows = File.readlines(File.join(local_dir, "parsed_results.jsonl")).map do |line|
  local = JSON.parse(line)
  next unless local["method"] == "local_proof"
  if %w[extraction_failure schema_mapping_error].include?(local["status"])
    fallback = index[[local["package_id"], local["model"], local["repeat"]]]
    if fallback
      local = local.merge(fallback)
      local["fallback_from"] = "local_proof"
    end
  end
  local["method"] = "adaptive_cascade"
  local
end.compact
File.open(File.join(output, "parsed_results.jsonl"), "w") do |file|
  rows.each { |row| file.puts(JSON.generate(row)) }
end
File.write(File.join(output, "adaptive_note.json"), JSON.pretty_generate({"note" => "Exploratory post-hoc analysis only. Local proof is used when its certificate validates; otherwise the existing direct result is used. This is not a newly validated method.", "local_directory" => local_dir, "direct_directory" => direct_dir, "benchmark" => benchmark}))
puts "Wrote #{rows.length} adaptive rows to #{output}"
