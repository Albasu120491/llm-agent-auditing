#!/usr/bin/env ruby
# frozen_string_literal: true

require "json"
require_relative "gold_free_cascade_v4_1"

# Public-only candidate evaluation. This executable has no gold argument and
# routes exclusively on public validity/decision/operational status.
input_path, output_path = ARGV
abort "Usage: ruby llm_proof_v5_bridge.rb CANDIDATE_UNITS.jsonl OUTPUT.jsonl" unless input_path && output_path


def failure(status, reasons)
  {
    "decision" => "UNRESOLVED",
    "operational_status" => status,
    "proof_valid" => false,
    "failure_reasons" => reasons,
    "proof" => nil
  }
end

File.open(output_path, "wb") do |output|
  File.foreach(input_path).with_index(1) do |line, line_number|
    next if line.strip.empty?
    unit = JSON.parse(line)
    package = unit.fetch("public_package")
    package_id = unit.fetch("generation_id")
    direct = unit["direct"] || failure("SCHEMA", ["missing direct candidate"])
    local_input = unit["local"] || failure("SCHEMA", ["missing local candidate"])
    started = Process.clock_gettime(Process::CLOCK_MONOTONIC)
    public_candidates = if local_input["operational_status"] == "VALID_SPEC" && local_input["spec"].is_a?(Hash)
      GoldFreeCascadeV4_1.evaluate(package, {"spec" => local_input["spec"]})
    else
      GoldFreeCascadeV4_1.evaluate(package, nil)
    end
    elapsed_ms = (Process.clock_gettime(Process::CLOCK_MONOTONIC) - started) * 1000.0
    local = if local_input["operational_status"] == "VALID_SPEC"
      public_candidates.fetch("local_proof_v4")
    else
      failure(local_input["operational_status"], local_input["failure_reasons"] || ["local generation is not a valid spec"])
    end
    cascade = public_candidates.fetch("gold_free_cascade_v4")
    local["candidate_latency_ms"] = elapsed_ms
    cascade["candidate_latency_ms"] = elapsed_ms
    output.puts(JSON.generate({
      "generation_id" => package_id,
      "repeat" => unit.fetch("repeat"),
      "line_number" => line_number,
      "direct" => direct,
      "local" => local,
      "cascade" => cascade,
      "routing_input" => "public proof_valid/decision/operational_status only",
      "full_schema_public_fallback" => public_candidates.fetch("full_schema_v4")
    }))
  rescue JSON::ParserError => error
    output.puts(JSON.generate({
      "generation_id" => unit && unit["generation_id"],
      "repeat" => unit && unit["repeat"],
      "line_number" => line_number,
      "direct" => failure("SCHEMA", ["candidate unit parse failure: #{error.message}"]),
      "local" => failure("SCHEMA", ["candidate unit parse failure: #{error.message}"]),
      "cascade" => failure("SCHEMA", ["candidate unit parse failure: #{error.message}"])
    }))
  rescue StandardError => error
    output.puts(JSON.generate({
      "generation_id" => unit && unit["generation_id"],
      "repeat" => unit && unit["repeat"],
      "line_number" => line_number,
      "direct" => direct || failure("SCHEMA", ["bridge failure"]),
      "local" => failure("EXTRACTION_FAILURE", ["#{error.class}: #{error.message}"]),
      "cascade" => failure("EXTRACTION_FAILURE", ["#{error.class}: #{error.message}"])
    }))
  end
end
