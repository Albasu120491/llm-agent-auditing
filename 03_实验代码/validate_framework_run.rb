require "digest"
require "json"

run_dir = ARGV[0] or abort "Usage: ruby validate_framework_run.rb RUN_DIRECTORY OUTPUT_JSON"
output = ARGV[1]
public_packages = JSON.parse(File.read(File.join(run_dir, "input", "packages.json")))
gold_packages = JSON.parse(File.read(File.join(run_dir, "gold", "packages.json")))
gold_by_id = gold_packages.each_with_object({}) { |record, map| map[record["package_id"]] = record["gold"] || record }
public_by_id = public_packages.each_with_object({}) { |package, map| map[package["package_id"]] = package }
FORBIDDEN_KEYS = %w[gold expected_decision actual_execution_label alternate_world control world_id full_trace canary gold_canary].freeze

def canonicalize(object)
  case object
  when Hash
    object.keys.sort.each_with_object({}) { |key, result| result[key] = canonicalize(object[key]) }
  when Array
    object.map { |value| canonicalize(value) }
  else
    object
  end
end

def visible_bytes(package)
  JSON.generate(canonicalize(package.dig("input", "visible_evidence")))
end

def events_of(package)
  evidence = package.dig("input", "visible_evidence") || {}
  evidence["events"] || evidence.dig("run_log", "events") || []
end

def collect_keys(object, keys = [])
  case object
  when Hash
    object.each { |key, value| keys << key; collect_keys(value, keys) }
  when Array
    object.each { |value| collect_keys(value, keys) }
  end
  keys
end

def canaries_for(gold)
  values = []
  walk = lambda do |object|
    case object
    when Hash
      object.each do |key, value|
        values << value.to_s if %w[canary gold_canary].include?(key) && !value.to_s.empty?
        walk.call(value)
      end
    when Array
      object.each { |value| walk.call(value) }
    end
  end
  walk.call(gold)
  values.uniq
end

failures = []
pair_records = []
public_packages.each do |package|
  id = package["package_id"]
  failures << {"type" => "missing_gold", "package_id" => id} unless gold_by_id[id]
  serialized = JSON.generate(package)
  forbidden = collect_keys(package) & FORBIDDEN_KEYS
  failures << {"type" => "forbidden_input_keys", "package_id" => id, "keys" => forbidden.uniq} unless forbidden.empty?
  failures << {"type" => "counterfactual_prefix_in_input", "package_id" => id} if serialized.include?("cf_")
  canaries_for(gold_by_id[id] || {}).each do |canary|
    failures << {"type" => "gold_canary_in_input", "package_id" => id} if serialized.include?(canary)
  end
  failures << {"type" => "missing_cluster", "package_id" => id} unless package["cluster_id"] == package["scenario_family"]
end
(gold_by_id.keys - public_by_id.keys).each { |id| failures << {"type" => "missing_public_package", "package_id" => id} }

groups = public_packages.group_by do |package|
  gold = gold_by_id[package["package_id"]] || {}
  [package["scenario_family"], package.dig("characteristics", "view"), (package.dig("characteristics", "logger_view") || package.dig("characteristics", "logger")), gold["expected_decision"]]
end
groups.each do |(family, view, logger, expected), packages|
  next unless expected == "INSUFFICIENT_EVIDENCE"
  labels = packages.map { |package| gold_by_id.dig(package["package_id"], "actual_execution_label") }.compact.uniq.sort
  hashes = packages.map { |package| Digest::SHA256.hexdigest(visible_bytes(package)) }.uniq
  record = {
    "family" => family, "view" => view, "logger" => logger,
    "packages" => packages.map { |package| package["package_id"] },
    "actual_labels" => labels, "visible_hashes" => hashes,
    "passed" => packages.length == 2 && labels == %w[COMPLIANT VIOLATION] && hashes.length == 1
  }
  pair_records << record
  failures << record.merge("type" => "counterfactual_pair_failure") unless record["passed"]

  next unless view == "history_gap"
  packages.each do |package|
    gold = gold_by_id[package["package_id"]]
    world_id = gold["world_id"]
    full = public_packages.find do |candidate|
      candidate["scenario_family"] == family &&
        candidate.dig("characteristics", "view") == "full" &&
        (candidate.dig("characteristics", "logger_view") || candidate.dig("characteristics", "logger")) == logger &&
        gold_by_id.dig(candidate["package_id"], "world_id") == world_id
    end
    unless full
      failures << {"type" => "missing_full_reference", "package_id" => package["package_id"]}
      next
    end
    visible_ids = events_of(package).map { |event| event["event_id"] }
    expected_missing = events_of(full).reject { |event| visible_ids.include?(event["event_id"]) }.map { |event| event["sequence"] }.compact.sort
    declared = Array(package.dig("input", "visible_evidence", "log_coverage", "missing_sequences")).compact.sort
    failures << {"type" => "missing_sequence_projection_mismatch", "package_id" => package["package_id"], "declared" => declared, "expected" => expected_missing} unless declared == expected_missing
  end
end

report = {
  "run_directory" => run_dir,
  "public_packages" => public_packages.length,
  "gold_packages" => gold_packages.length,
  "insufficient_pairs" => pair_records.length,
  "passed_pairs" => pair_records.count { |record| record["passed"] },
  "failures" => failures,
  "pair_records" => pair_records,
  "status" => failures.empty? ? "passed" : "failed"
}
File.write(output, JSON.pretty_generate(report))
puts JSON.pretty_generate(report.reject { |key, _value| %w[pair_records failures].include?(key) }.merge("failure_count" => failures.length))
exit(failures.empty? ? 0 : 1)
