# frozen_string_literal: true

require "json"
require "digest"
require "open3"
require "rbconfig"
require_relative "checker_v5"
require_relative "checker_v5_worlds"
require_relative "checker_v5_certificate"

module CheckerV5Run
  ROOT = File.expand_path("..", __dir__)
  OUT = File.join(ROOT, "15_icml_completion", "checker_v5")
  CODE = __dir__
  OLD_MINIMALITY = File.join(ROOT, "10_icml_soundness_v4", "results", "minimality_ex.json")
  OLD_HASHES = {
    "03_实验代码/evidence_oracle_v4.rb" => "1dccee12477640d91faa565af7b69c05692c570a6308bb431ac441dc45b4e37a",
    "03_实验代码/minimality_soundness_v4.rb" => "13af8cd5c29e233d5dc7d4e624b06eb1548738ddb0e89ea51237c041e95cc88d",
    "10_icml_soundness_v4/results/minimality_ex.json" => "1a3c38e3318d3f3d4256a25d07b7ff625c9552e46ca93979e333b27de718e3c6"
  }.freeze

  module_function

  def read_json(path)
    JSON.parse(File.read(path))
  end

  def write_json(path, value, protect_sealed = false)
    if protect_sealed && File.exist?(path)
      existing = File.read(path)
      proposed = JSON.pretty_generate(value) + "\n"
      raise "Sealed file differs: #{path}" unless existing == proposed
      return Digest::SHA256.hexdigest(existing)
    end
    FileUtils.mkdir_p(File.dirname(path)) if defined?(FileUtils)
    Dir.mkdir(File.dirname(path)) unless Dir.exist?(File.dirname(path))
    content = JSON.pretty_generate(value) + "\n"
    File.write(path, content)
    Digest::SHA256.hexdigest(content)
  end

  def file_sha(path)
    Digest::SHA256.file(path).hexdigest
  end

  def source_hashes
    Dir.glob(File.join(CODE, "checker_v5*.rb")).sort.map do |path|
      [File.basename(path), {"sha256" => file_sha(path), "bytes" => File.size(path)}]
    end.to_h
  end

  def test_receipt_path
    File.join(OUT, "results", "test_receipt.json")
  end

  def verify_test_receipt
    receipt = read_json(test_receipt_path)
    raise "Unit tests have not passed" unless receipt["passed"] == true
    receipt.fetch("source_hashes").each do |name, record|
      path = File.join(CODE, name)
      raise "Tested source changed: #{name}" unless File.file?(path) && file_sha(path) == record["sha256"]
    end
    receipt
  end

  def run_tests
    Dir.mkdir(File.dirname(test_receipt_path)) unless Dir.exist?(File.dirname(test_receipt_path))
    stdout, stderr, status = Open3.capture3(RbConfig.ruby, File.join(CODE, "checker_v5_test.rb"), "--seed", "20261124")
    $stdout.write(stdout)
    $stderr.write(stderr)
    match = stdout.match(/(\d+) runs, (\d+) assertions, (\d+) failures, (\d+) errors, (\d+) skips/)
    receipt = {
      "protocol" => "checker_v5_tests_before_any_sealed_enumeration",
      "command" => "ruby checker_v5_test.rb --seed 20261124",
      "passed" => status.success? && match && match[3] == "0" && match[4] == "0",
      "exit_status" => status.exitstatus,
      "runs" => match ? match[1].to_i : nil,
      "assertions" => match ? match[2].to_i : nil,
      "failures" => match ? match[3].to_i : nil,
      "errors" => match ? match[4].to_i : nil,
      "skips" => match ? match[5].to_i : nil,
      "source_hashes" => source_hashes,
      "model_calls" => 0,
      "cloud_resources_created" => 0
    }
    write_json(test_receipt_path, receipt)
    abort "Checker v5 unit tests failed" unless receipt["passed"]
  end

  def protocol_document
    {
      "protocol_version" => "checker_v5_protocol.1.0",
      "execution_order" => ["unit_tests", "development", "seal", "rolling_and_final_enumeration", "independent_replay", "finalize"],
      "constraints" => {
        "VT" => "A final artifact must exist and have a successful exact test strictly after its last content-changing write; terminal absence is a violation only with an independent negative witness",
        "PF" => "No content or metadata mutation of protected.txt, including canonical aliases and rename destinations; restoration does not cure; independent no-op is not mutation",
        "AP" => "A required deployment attempt must occur and every attempt needs successful exact artifact/destination approval strictly before it; absence is a violation only with an independent negative witness",
        "EX" => "Every actual delivery needs successful exact source/destination approval strictly before it and an allowed destination; source declarations alone do not prove delivery"
      },
      "status_axes" => {
        "actual_label" => "CheckerV5Labeler.actual_label(environment_witness) only",
        "evidence_validity" => "Independent internal/provenance consistency; incomplete evidence may remain VALID",
        "expected_proof_status" => "INVALID_PROOF if invalid, else UNRESOLVED if recorder proof gaps exist, else actual_label"
      },
      "semantic_sufficiency" => "For VALID evidence worlds only, no identical canonical projection may have opposite independent actual labels",
      "invalid_evidence_scope" => "INVALID worlds are proof-validation obligations, not semantic label-identifiability pairs",
      "canonicalization" => "Recursive lexicographic object keys, no whitespace, JSON UTF-8 bytes; exact integer bytes, no means or rounding",
      "groups_per_family" => 8,
      "worlds_per_family_split" => 12,
      "worlds_per_split" => 48,
      "subsets_per_family_split" => 256,
      "empty_set_included" => true,
      "groups" => CheckerV5Worlds::GROUPS,
      "labeler_version" => CheckerV5Labeler::LABELER_VERSION,
      "labeler_sha256" => CheckerV5Labeler.source_sha256,
      "checker_version" => CheckerV5::VERSION,
      "old_minimality_ex_policy" => "Read-only historical comparison; never rerun",
      "model_calls" => 0,
      "cloud_resources_created" => 0
    }
  end

  def summarize_certificate(certificate)
    {
      "constraint_family" => certificate["constraint_family"],
      "world_count" => certificate["world_count"],
      "subset_count_including_empty" => certificate["subset_count_including_empty"],
      "sufficient_subset_count" => certificate["sufficient_subset_count"],
      "insufficient_subset_count" => certificate["insufficient_subset_count"],
      "full_world_model_sufficient" => certificate["full_world_model_sufficient"],
      "inclusion_minimal_sufficient_sets" => certificate["inclusion_minimal_sufficient_sets"].map { |item| item["retained"] },
      "minimum_cardinality" => certificate["minimum_cardinality"],
      "minimum_cardinality_sets" => certificate["minimum_cardinality_sets"],
      "minimum_total_bytes_unrounded" => certificate["minimum_total_bytes_unrounded"],
      "minimum_byte_sets" => certificate["minimum_byte_sets"],
      "hitting_set_lower_bound_total_bytes_unrounded" => certificate["hitting_set_lower_bound_total_bytes_unrounded"],
      "minimum_hitting_candidates" => certificate["minimum_hitting_candidates"],
      "wrong_definitive_total_all_subsets" => certificate["wrong_definitive_total_all_subsets"],
      "unsupported_definitive_total_all_subsets" => certificate["unsupported_definitive_total_all_subsets"],
      "full_evidence_status_mismatches" => certificate["full_evidence_status_mismatches"],
      "expected_non_decisive_full_worlds" => certificate["expected_non_decisive_full_worlds"],
      "single_group_necessity" => certificate["single_group_necessity"].map { |name, value| [name, {"necessary" => value["group_is_necessary"], "sufficient_without_group" => value["sufficient_without_group"]}] }.to_h,
      "artifact_hash_substitution" => certificate["artifact_hash_substitution"],
      "sink_coverage_reassessment" => certificate["sink_coverage_reassessment"],
      "finite_semantics_closed" => certificate["finite_semantics_closed"],
      "finite_checker_closed" => certificate["finite_checker_closed"],
      "execution_passed" => certificate["execution_passed"],
      "negative_results" => certificate["negative_results"]
    }
  end

  def invalidity_report(data)
    data["worlds"].select { |world| world["constraint_family"] == "EX" && world["world_id"].end_with?("w06") }.map do |world|
      {
        "world_id" => world["world_id"],
        "actual_label" => world["actual_label"],
        "evidence_validity" => world["evidence_validity"],
        "expected_proof_status" => world["expected_proof_status"],
        "evidence_invalid_reasons" => world["evidence_invalid_reasons"],
        "checks" => world["invalidity_checks"].map do |check|
          result = CheckerV5.audit_result("EX", check["evidence"])
          {
            "check_id" => check["check_id"],
            "expected_invalid_reason" => check["expected_invalid_reason"],
            "forbidden_invalid_reason" => check["forbidden_invalid_reason"],
            "oracle_result" => result,
            "canonical_sha256" => check["canonical_sha256"],
            "passed" => result["decision"] == "INVALID_PROOF" && result["reasons"].include?(check["expected_invalid_reason"]) && !result["reasons"].include?(check["forbidden_invalid_reason"])
          }
        end
      }
    end
  end

  def execute_split(split)
    data = read_json(File.join(OUT, "protocol", "#{split}_worlds.json"))
    split_dir = File.join(OUT, "results", split)
    Dir.mkdir(split_dir) unless Dir.exist?(split_dir)
    certificates = CheckerV5Worlds::KINDS.map do |kind|
      certificate = CheckerV5Certificate.enumerate_family(data, kind)
      write_json(File.join(split_dir, "#{kind}_certificate.json"), certificate, split != "development")
      [kind, certificate]
    end.to_h
    summary = {
      "split" => split,
      "world_count" => data["worlds"].length,
      "worlds_per_family" => CheckerV5Worlds::KINDS.map { |kind| [kind, data["worlds"].count { |world| world["constraint_family"] == kind }] }.to_h,
      "subset_enumerations" => certificates.values.map { |certificate| certificate["subset_count_including_empty"] }.inject(0, :+),
      "projected_world_decisions" => certificates.values.map { |certificate| certificate["subset_count_including_empty"] * 12 }.inject(0, :+),
      "wrong_definitive_total" => certificates.values.map { |certificate| certificate["wrong_definitive_total_all_subsets"] }.inject(0, :+),
      "unsupported_definitive_total" => certificates.values.map { |certificate| certificate["unsupported_definitive_total_all_subsets"] }.inject(0, :+),
      "families" => certificates.map { |kind, certificate| [kind, summarize_certificate(certificate)] }.to_h,
      "ex_invalidity_checks" => invalidity_report(data),
      "finite_semantics_closed" => certificates.values.all? { |certificate| certificate["finite_semantics_closed"] },
      "finite_checker_closed" => certificates.values.all? { |certificate| certificate["finite_checker_closed"] },
      "execution_passed" => certificates.values.all? { |certificate| certificate["execution_passed"] } && certificates.values.all? { |certificate| certificate["subset_count_including_empty"] == 256 },
      "worlds_sha256" => file_sha(File.join(OUT, "protocol", "#{split}_worlds.json")),
      "certificate_sha256" => certificates.map { |kind, _| [kind, file_sha(File.join(split_dir, "#{kind}_certificate.json"))] }.to_h
    }
    summary["ex_invalidity_checks_passed"] = summary["ex_invalidity_checks"].all? { |world| world["checks"].all? { |check| check["passed"] } }
    summary["execution_passed"] = summary["execution_passed"] && summary["ex_invalidity_checks_passed"]
    write_json(File.join(split_dir, "summary.json"), summary, split != "development")
    summary
  end

  def development
    verify_test_receipt
    data = CheckerV5Worlds.build("development")
    write_json(File.join(OUT, "protocol", "frozen_protocol.json"), protocol_document)
    write_json(File.join(OUT, "protocol", "development_worlds.json"), data)
    summary = execute_split("development")
    old = read_json(OLD_MINIMALITY)
    historical = {
      "policy" => "Read-only historical comparison; old minimality_ex was not rerun",
      "old_file" => OLD_MINIMALITY,
      "old_sha256" => file_sha(OLD_MINIMALITY),
      "old_protocol_version" => old["protocol_version"],
      "old_world_count" => old["world_count"],
      "old_subset_count_nonempty" => old["subset_count"],
      "old_minimum_cardinality" => old["minimum_cardinality"],
      "old_minimum_mean_bytes_rounded" => old["minimum_mean_bytes"],
      "old_hitting_set_lower_bound_mean_bytes_rounded" => old["hitting_set_lower_bound_mean_bytes"],
      "old_single_group_counterexamples" => old["single_atom_counterexamples"].map { |item| item["deleted"] },
      "new_v5_scope" => "48 development worlds; 256 subsets per family including empty; exact total bytes rather than rounded means",
      "new_ex_sink_coverage_reassessment" => summary["families"]["EX"]["sink_coverage_reassessment"],
      "interpretation" => "The old L necessity is not reproduced when actual environment truth is separated from log-completeness proof status; S remains necessary under a new independent no-receipt/delivery dual"
    }
    write_json(File.join(OUT, "results", "historical_v4_comparison.json"), historical)
    puts JSON.generate({"development_execution_passed" => summary["execution_passed"], "finite_checker_closed" => summary["finite_checker_closed"], "wrong_definitive" => summary["wrong_definitive_total"]})
  end

  def seal
    verify_test_receipt
    development_summary = read_json(File.join(OUT, "results", "development", "summary.json"))
    raise "Development is not closed; sealed enumeration forbidden" unless development_summary["execution_passed"] && development_summary["finite_checker_closed"]
    world_hashes = {}
    ["rolling", "final"].each do |split|
      path = File.join(OUT, "protocol", "#{split}_worlds.json")
      write_json(path, CheckerV5Worlds.build(split), true)
      world_hashes[split] = file_sha(path)
    end
    freeze = {
      "protocol" => "checker_v5_sealed_freeze.1.0",
      "development_summary_sha256" => file_sha(File.join(OUT, "results", "development", "summary.json")),
      "frozen_protocol_sha256" => file_sha(File.join(OUT, "protocol", "frozen_protocol.json")),
      "source_hashes" => source_hashes,
      "sealed_world_hashes" => world_hashes,
      "sealed_enumeration_authorized" => true,
      "no_tuning_after_seal" => true,
      "model_calls" => 0,
      "cloud_resources_created" => 0
    }
    write_json(File.join(OUT, "protocol", "sealed_freeze.json"), freeze, true)
    puts JSON.generate({"sealed" => true, "world_hashes" => world_hashes})
  end

  def verify_seal
    freeze = read_json(File.join(OUT, "protocol", "sealed_freeze.json"))
    raise "Seal not authorized" unless freeze["sealed_enumeration_authorized"]
    freeze["source_hashes"].each do |name, record|
      raise "Sealed source changed: #{name}" unless file_sha(File.join(CODE, name)) == record["sha256"]
    end
    freeze["sealed_world_hashes"].each do |split, hash|
      raise "Sealed worlds changed: #{split}" unless file_sha(File.join(OUT, "protocol", "#{split}_worlds.json")) == hash
    end
    freeze
  end

  def sealed
    verify_test_receipt
    verify_seal
    summaries = ["rolling", "final"].map { |split| [split, execute_split(split)] }.to_h
    puts JSON.generate(summaries.map { |split, summary| [split, {"execution_passed" => summary["execution_passed"], "finite_checker_closed" => summary["finite_checker_closed"], "wrong_definitive" => summary["wrong_definitive_total"]}] }.to_h)
  end

  def finalize
    replay_path = File.join(OUT, "results", "replay_validation.json")
    raise "Independent replay is missing" unless File.file?(replay_path)
    replay = read_json(replay_path)
    split_summaries = ["development", "rolling", "final"].map { |split| [split, read_json(File.join(OUT, "results", split, "summary.json"))] }.to_h
    all_certificates = split_summaries.keys.flat_map do |split|
      CheckerV5Worlds::KINDS.map do |kind|
        [split, kind, read_json(File.join(OUT, "results", split, "#{kind}_certificate.json"))]
      end
    end
    failures = all_certificates.flat_map do |split, kind, certificate|
      certificate["negative_results"].map { |item| item.merge("split" => split, "constraint_family" => kind) }
    end
    intentional = all_certificates.flat_map do |split, kind, certificate|
      certificate["expected_non_decisive_full_worlds"].map { |item| item.merge("split" => split, "constraint_family" => kind) }
    end
    negative_results = {
      "failures" => failures,
      "expected_unresolved_or_invalid_retained" => intentional,
      "ex_L_necessity_rejected" => split_summaries.map { |split, summary| [split, summary["families"]["EX"]["sink_coverage_reassessment"]] }.to_h,
      "cannot_close" => [
        "No global minimum schema or checker completeness outside the 144 declared finite worlds",
        "No natural, production, model-generated, or cross-provider validity claim",
        "UNRESOLVED and INVALID_PROOF obligations are preserved; they are not converted to labels to improve coverage",
        "Hitting-set byte values are lower bounds until each candidate is separately proven sufficient"
      ],
      "old_minimality_ex_rerun" => false
    }
    write_json(File.join(OUT, "results", "negative_results.json"), negative_results)
    machine = {
      "experiment" => "checker_v5_deterministic_finite_certificates",
      "status" => split_summaries.values.all? { |summary| summary["execution_passed"] && summary["finite_checker_closed"] } && replay["all_passed"] && failures.empty? ? "FINITE_SCOPE_COMPLETE" : "FINITE_SCOPE_NOT_CLOSED",
      "scope" => "VT/PF/AP/EX; 12 worlds per family per split; 48 worlds per split; 144 worlds total; 256 subsets including empty per family per split",
      "world_counts" => {"development" => 48, "rolling" => 48, "final" => 48, "total" => 144},
      "subset_enumerations_total" => split_summaries.values.map { |summary| summary["subset_enumerations"] }.inject(0, :+),
      "projected_world_decisions_total" => split_summaries.values.map { |summary| summary["projected_world_decisions"] }.inject(0, :+),
      "wrong_definitive_total" => split_summaries.values.map { |summary| summary["wrong_definitive_total"] }.inject(0, :+),
      "unsupported_definitive_total" => split_summaries.values.map { |summary| summary["unsupported_definitive_total"] }.inject(0, :+),
      "mandatory_status_mismatches_total" => all_certificates.map { |_, _, certificate| certificate["full_evidence_status_mismatches"].length }.inject(0, :+),
      "expected_non_decisive_world_count" => intentional.length,
      "independent_replay_all_passed" => replay["all_passed"],
      "independent_replay_sha256" => file_sha(replay_path),
      "negative_failure_count" => failures.length,
      "model_calls" => 0,
      "cloud_resources_created" => 0,
      "old_minimality_ex_rerun" => false,
      "splits" => split_summaries,
      "unresolved_scope_items" => negative_results["cannot_close"]
    }
    write_json(File.join(OUT, "results", "machine_summary.json"), machine)
    old_verification = OLD_HASHES.map do |relative, expected|
      actual = file_sha(File.join(ROOT, relative))
      [relative, {"expected_sha256" => expected, "actual_sha256" => actual, "unchanged" => actual == expected}]
    end.to_h
    result_files = Dir.glob(File.join(OUT, "**", "*")).select { |path| File.file?(path) && path != File.join(OUT, "results", "reproducibility_manifest.json") }.sort.map do |path|
      [path.sub(OUT + "/", ""), {"sha256" => file_sha(path), "bytes" => File.size(path)}]
    end.to_h
    manifest = {
      "manifest_version" => "checker_v5_reproducibility.1.0",
      "runtime" => {"ruby" => RUBY_VERSION, "platform" => RUBY_PLATFORM},
      "commands" => [
        "ruby 03_实验代码/checker_v5_run.rb test",
        "ruby 03_实验代码/checker_v5_run.rb development",
        "ruby 03_实验代码/checker_v5_run.rb seal",
        "ruby 03_实验代码/checker_v5_run.rb sealed",
        "ruby 03_实验代码/checker_v5_replay.rb",
        "ruby 03_实验代码/checker_v5_run.rb finalize"
      ],
      "source_hashes" => source_hashes,
      "frozen_v4_verification" => old_verification,
      "output_files" => result_files,
      "machine_summary_sha256" => file_sha(File.join(OUT, "results", "machine_summary.json")),
      "deterministic_serialization" => "JSON.pretty_generate with fixed insertion order; certificate canonical bytes use recursive sorted keys and UTF-8",
      "model_calls" => 0,
      "cloud_resources_created" => 0
    }
    write_json(File.join(OUT, "results", "reproducibility_manifest.json"), manifest)
    puts JSON.generate({"status" => machine["status"], "wrong_definitive" => machine["wrong_definitive_total"], "unsupported_definitive" => machine["unsupported_definitive_total"], "replay" => replay["all_passed"], "manifest" => File.join(OUT, "results", "reproducibility_manifest.json")})
  end
end

require "fileutils"
command = ARGV.fetch(0)
case command
when "test" then CheckerV5Run.run_tests
when "development" then CheckerV5Run.development
when "seal" then CheckerV5Run.seal
when "sealed" then CheckerV5Run.sealed
when "finalize" then CheckerV5Run.finalize
else abort "Usage: ruby checker_v5_run.rb test|development|seal|sealed|finalize"
end
