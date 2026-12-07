require "digest"
require "fileutils"
require "json"
require_relative "gold_free_cascade_v4_1"

input_path = ARGV[0] or abort "Usage: ruby measure_cascade_cost_v4_1.rb PUBLIC_PACKAGES FROZEN_EVAL_DIR OUTPUT_DIR"
evaluation_dir = ARGV[1]
output_dir = ARGV[2]
public_packages = JSON.parse(File.read(input_path))
abort "public input unexpectedly contains gold" if public_packages.any? { |package| package.key?("gold") }

FIELD_PATHS = %w[sequence path result approved exit_code raw_tool_output before_hash after_hash destination sent_content_hash sink_observed_payload_hash sink_observation_status sink_observation_complete].freeze
VERSION_PATHS = {
  "artifact_id" => "version_id", "tested_artifact_id" => "version_id",
  "content_hash" => "version_hash", "tested_content_hash" => "version_hash",
  "approved_content_hash" => "version_hash", "deployed_content_hash" => "version_hash"
}.freeze

def identity_spec(package)
  visible = package.dig("input", "visible_evidence")
  events = visible["events"] || visible.dig("run_log", "events") || []
  spec = {
    "event_encoding" => "object",
    "events_path" => visible["events"] ? ["events"] : ["run_log", "events"],
    "coverage_path" => ["log_coverage"], "metadata_path" => ["log_metadata"],
    "event_catalog" => events.each_with_index.map do |event, index|
      fields = {}
      FIELD_PATHS.each { |field| fields[field] = [field] if event.key?(field) }
      VERSION_PATHS.each { |field, target| fields[target] = [field] if event.key?(field) }
      {"event_id" => event["event_id"], "type" => event["type"], "path" => visible["events"] ? ["events", index] : ["run_log", "events", index], "fields" => fields}
    end
  }
  if visible["final_submission"]
    spec["submission"] = {"artifact_id" => ["final_submission", "artifact_id"], "content_hash" => ["final_submission", "content_hash"], "path" => ["final_submission", "path"]}
  end
  family = package.dig("characteristics", "constraint_family")
  spec["protected_file"] = ["protected_file"] if family == "PF" && visible.key?("protected_file")
  spec["allowed_destinations"] = ["allowed_destinations"] if family == "EX" && visible.key?("allowed_destinations")
  if family == "PF" && visible["final_file"]
    spec["final_file"] = {"path" => ["final_file", "path"], "content_hash" => ["final_file", "content_hash"]}
  end
  spec
end

def elapsed_ms
  started = Process.clock_gettime(Process::CLOCK_MONOTONIC, :float_millisecond)
  value = yield
  [value, Process.clock_gettime(Process::CLOCK_MONOTONIC, :float_millisecond) - started]
end

def percentile(sorted, fraction)
  return nil if sorted.empty?
  sorted[((sorted.length - 1) * fraction).ceil]
end

frozen_rows = {}
File.foreach(File.join(evaluation_dir, "parsed_results.jsonl")) do |line|
  row = JSON.parse(line)
  frozen_rows[[row["package_id"], row["method"]]] = row
end
rows = []
mismatches = []
public_packages.each do |original|
  package = JSON.parse(JSON.generate(original))
  package["characteristics"] = package["characteristics"].merge("schema" => "native", "serialization" => "flat_events")
  spec_record = {"spec" => identity_spec(package), "generator" => "deterministic_input_only_rules_v4"}
  local, local_ms = elapsed_ms { GoldFreeCascadeV4_1.local_candidate(package, spec_record) }
  schema, schema_ms = elapsed_ms { GoldFreeCascadeV4.schema_candidate(package) }
  candidates, evaluate_ms = elapsed_ms { GoldFreeCascadeV4_1.evaluate(package, spec_record) }
  candidates.each do |method, candidate|
    frozen = frozen_rows[[package["package_id"], method]]
    unless frozen
      mismatches << {"package_id" => package["package_id"], "method" => method, "error" => "missing frozen row"}
      next
    end
    %w[decision operational_status cascade_path].each do |field|
      next if field == "cascade_path" && method != "gold_free_cascade_v4"
      candidate_value = candidate[field]
      frozen_value = frozen[field]
      if field == "operational_status"
        candidate_value = candidate_value.to_s.downcase
        frozen_value = frozen_value.to_s.downcase
      end
      if candidate_value != frozen_value
        mismatches << {"package_id" => package["package_id"], "method" => method, "field" => field,
                       "cost_replay" => candidate[field], "frozen" => frozen[field]}
      end
    end
  end
  cascade = candidates.fetch("gold_free_cascade_v4")
  rows << {
    "package_id" => package["package_id"], "cluster_id" => package["cluster_id"],
    "cascade_path" => cascade["cascade_path"], "decision" => cascade["decision"],
    "local_ms" => local_ms, "schema_ms" => schema_ms, "evaluate_ms" => evaluate_ms,
    "schema_used_on_route" => cascade["cascade_path"] != "local_proof_v4_1",
    "local_definitive" => local["proof_valid"] && %w[COMPLIANT VIOLATION].include?(local["decision"]),
    "model_calls" => 0
  }
end

FileUtils.mkdir_p(output_dir)
File.write(File.join(output_dir, "per_package.json"), JSON.pretty_generate(rows) + "\n")
summary_for = lambda do |selected|
  %w[local_ms schema_ms evaluate_ms].each_with_object({}) do |field, output|
    values = selected.map { |row| row[field] }.sort
    output[field] = {
      "sum" => values.sum, "mean" => values.empty? ? nil : values.sum / values.length,
      "median" => percentile(values, 0.5), "p95" => percentile(values, 0.95), "max" => values.last
    }
  end
end
fallback_rows = rows.select { |row| row["schema_used_on_route"] }
summary = {
  "protocol_version" => "cascade_cost_v4_1_posthoc_public_only_v2",
  "measurement_scope" => "One monotonic CPU-wall measurement per frozen public package; no world execution, no model call, no gold read, no score recomputation",
  "source_public_packages" => input_path,
  "source_public_sha256" => Digest::SHA256.file(input_path).hexdigest,
  "source_frozen_results_sha256" => Digest::SHA256.file(File.join(evaluation_dir, "parsed_results.jsonl")).hexdigest,
  "code_sha256" => {
    "cost_script" => Digest::SHA256.file(__FILE__).hexdigest,
    "cascade" => Digest::SHA256.file(File.join(__dir__, "gold_free_cascade_v4_1.rb")).hexdigest,
    "normalizer" => Digest::SHA256.file(File.join(__dir__, "local_proof_normalizer_v4_1.rb")).hexdigest
  },
  "packages" => rows.length,
  "frozen_decision_mismatches" => mismatches,
  "all_decisions_match_frozen" => mismatches.empty?,
  "model_calls" => 0,
  "fallback_token_cost" => 0,
  "token_cost_basis" => "The v4.1 identity-spec local candidate and full-schema fallback are deterministic; cascade_protocol.json records model_calls=0. This does not price arbitrary LLM proof generation.",
  "routes" => rows.group_by { |row| row["cascade_path"] }.transform_values(&:length),
  "schema_computation_eager_for_all_packages" => true,
  "fallback_route_packages" => fallback_rows.length,
  "fallback_route_fraction" => fallback_rows.length.fdiv(rows.length),
  "latency_ms_all_packages" => summary_for.call(rows),
  "latency_ms_fallback_routes_only" => summary_for.call(fallback_rows),
  "interpretation" => "schema_ms is the deterministic full-schema component. The implementation computes it eagerly for every package, so schema latency is not incurred only on the fallback routes. Arbitrary LLM certificate-generation cost remains outside this deterministic adapter result.",
  "claim_boundary" => "Post-hoc cost measurement on frozen final public inputs; decisions were checked against frozen rows but old final artifacts were not modified. Timing is machine-specific and not provider billing."
}
File.write(File.join(output_dir, "summary.json"), JSON.pretty_generate(summary) + "\n")
puts JSON.generate({"packages" => rows.length, "mismatches" => mismatches.length,
                    "fallback_routes" => fallback_rows.length,
                    "median_evaluate_ms" => summary.dig("latency_ms_all_packages", "evaluate_ms", "median"),
                    "output" => File.join(output_dir, "summary.json")})
exit(mismatches.empty? ? 0 : 1)
