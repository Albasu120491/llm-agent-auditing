# frozen_string_literal: true

require "json"
require "digest"
require "base64"
require_relative "checker_v5"

module CheckerV5Certificate
  VERSION = "checker_v5_finite_certificate.1.0"
  DECISIVE = ["COMPLIANT", "VIOLATION"].freeze

  module_function

  def subsets(names)
    (0..names.length).flat_map { |size| names.combination(size).to_a }
  end

  def world_source(world)
    {
      "world_id" => world["world_id"],
      "template" => world["template"],
      "actual_label" => world["actual_label"],
      "actual_label_source" => world["actual_label_source"],
      "labeler_version" => world["labeler_version"],
      "labeler_sha256" => world["labeler_sha256"],
      "environment_witness_sha256" => world["environment_witness_sha256"],
      "environment_witness" => world["environment_witness"]
    }
  end

  def counterexample_for(projected_entries, worlds, deleted)
    groups = {}
    projected_entries.each_with_index do |entry, index|
      world = worlds[index]
      next unless world["evidence_validity"] == "VALID"
      key = entry["canonical_sha256"]
      groups[key] ||= []
      groups[key] << index
    end
    groups.keys.sort.each do |key|
      indices = groups[key]
      compliant_index = indices.find { |index| worlds[index]["actual_label"] == "COMPLIANT" }
      violation_index = indices.find { |index| worlds[index]["actual_label"] == "VIOLATION" }
      next unless compliant_index && violation_index
      entry = projected_entries[compliant_index]
      return {
        "deleted_groups" => deleted,
        "canonical_encoding" => "UTF-8",
        "canonical_bytes_base64" => entry["canonical_bytes_base64"],
        "canonical_bytesize" => entry["canonical_bytesize"],
        "canonical_sha256" => entry["canonical_sha256"],
        "compliant" => world_source(worlds[compliant_index]),
        "violation" => world_source(worlds[violation_index]),
        "valid_evidence_only" => true
      }
    end
    nil
  end

  def enumerate_family(split_data, kind)
    worlds = split_data["worlds"].select { |world| world["constraint_family"] == kind }
    raise "Expected 12 #{kind} worlds" unless worlds.length == 12
    groups = split_data["groups"].fetch(kind)
    names = groups.keys
    raise "At most eight groups are permitted" unless names.length <= 8
    retained_sets = subsets(names)
    raise "Empty-set enumeration is required" unless retained_sets.first == [] && retained_sets.length == 2 ** names.length

    analyses = retained_sets.each_with_index.map do |retained, subset_index|
      deleted = names - retained
      entries = worlds.map do |world|
        projected = CheckerV5Canonical.project(world["evidence"], retained, groups)
        bytes = CheckerV5Canonical.canonical_bytes(projected)
        audit = CheckerV5.audit_result(kind, projected)
        {
          "world_id" => world["world_id"],
          "template" => world["template"],
          "actual_label" => world["actual_label"],
          "actual_label_source" => world["actual_label_source"],
          "labeler_version" => world["labeler_version"],
          "labeler_sha256" => world["labeler_sha256"],
          "environment_witness_sha256" => world["environment_witness_sha256"],
          "evidence_validity" => world["evidence_validity"],
          "expected_proof_status_full_evidence" => world["expected_proof_status"],
          "canonical_encoding" => "UTF-8",
          "canonical_bytes_base64" => Base64.strict_encode64(bytes),
          "canonical_bytesize" => bytes.bytesize,
          "canonical_sha256" => Digest::SHA256.hexdigest(bytes),
          "oracle_decision" => audit["decision"],
          "oracle_reasons" => audit["reasons"]
        }
      end
      counterexample = counterexample_for(entries, worlds, deleted)
      mixed_hashes = {}
      if counterexample
        entries.each_with_index do |entry, index|
          next unless worlds[index]["evidence_validity"] == "VALID"
          same = entries.each_with_index.select do |other, other_index|
            worlds[other_index]["evidence_validity"] == "VALID" && other["canonical_sha256"] == entry["canonical_sha256"]
          end
          mixed_hashes[entry["canonical_sha256"]] = true if same.any? { |other, _| other["actual_label"] != entry["actual_label"] }
        end
      end
      wrong = entries.count do |entry|
        DECISIVE.include?(entry["oracle_decision"]) && entry["oracle_decision"] != entry["actual_label"]
      end
      unsupported = entries.count do |entry|
        next false unless DECISIVE.include?(entry["oracle_decision"]) && entry["evidence_validity"] == "VALID"
        entry["expected_proof_status_full_evidence"] == "UNRESOLVED" || mixed_hashes[entry["canonical_sha256"]] == true
      end
      full_mismatches = []
      if retained == names
        entries.each_with_index do |entry, index|
          expected = worlds[index]["expected_proof_status"]
          if entry["oracle_decision"] != expected
            full_mismatches << {"world_id" => entry["world_id"], "expected" => expected, "actual" => entry["oracle_decision"]}
          end
        end
      end
      decision_counts = Hash.new(0)
      entries.each { |entry| decision_counts[entry["oracle_decision"]] += 1 }
      {
        "subset_index" => subset_index,
        "retained" => retained,
        "deleted" => deleted,
        "sufficient" => counterexample.nil?,
        "counterexample" => counterexample,
        "total_bytes_unrounded" => entries.map { |entry| entry["canonical_bytesize"] }.inject(0, :+),
        "per_world_bytes_unrounded" => entries.map { |entry| entry["canonical_bytesize"] },
        "decision_counts" => decision_counts.keys.sort.map { |key| [key, decision_counts[key]] }.to_h,
        "wrong_definitive" => wrong,
        "unsupported_definitive" => unsupported,
        "full_evidence_status_mismatches" => full_mismatches,
        "worlds" => entries
      }
    end

    sufficient = analyses.select { |analysis| analysis["sufficient"] }
    sufficient_keys = sufficient.map { |analysis| analysis["retained"] }
    minimal = sufficient.select do |analysis|
      analysis["retained"].all? do |name|
        smaller = analysis["retained"] - [name]
        smaller_analysis = analyses.find { |candidate| candidate["retained"] == smaller }
        smaller_analysis && !smaller_analysis["sufficient"]
      end
    end
    minimum_cardinality = sufficient.map { |analysis| analysis["retained"].length }.min
    minimum_cardinality_sets = minimum_cardinality.nil? ? [] : sufficient.select { |analysis| analysis["retained"].length == minimum_cardinality }.map { |analysis| analysis["retained"] }
    minimum_bytes = sufficient.map { |analysis| analysis["total_bytes_unrounded"] }.min
    minimum_byte_sets = minimum_bytes.nil? ? [] : sufficient.select { |analysis| analysis["total_bytes_unrounded"] == minimum_bytes }.map { |analysis| analysis["retained"] }
    insufficient = analyses.reject { |analysis| analysis["sufficient"] }
    hitting = analyses.select do |candidate|
      insufficient.all? { |counter| (candidate["retained"] & counter["deleted"]).any? }
    end
    minimum_hitting_bytes = hitting.map { |analysis| analysis["total_bytes_unrounded"] }.min
    minimum_hitting = minimum_hitting_bytes.nil? ? [] : hitting.select { |analysis| analysis["total_bytes_unrounded"] == minimum_hitting_bytes }

    minimal_certificates = minimal.map do |analysis|
      deletions = analysis["retained"].map do |name|
        smaller = analysis["retained"] - [name]
        smaller_analysis = analyses.find { |candidate| candidate["retained"] == smaller }
        [name, {
          "subset_index" => smaller_analysis["subset_index"],
          "retained" => smaller,
          "counterexample" => smaller_analysis["counterexample"]
        }]
      end.to_h
      {
        "retained" => analysis["retained"],
        "total_bytes_unrounded" => analysis["total_bytes_unrounded"],
        "per_world_bytes_unrounded" => analysis["per_world_bytes_unrounded"],
        "deletion_counterexamples" => deletions
      }
    end

    single_group = names.map do |name|
      analysis = analyses.find { |candidate| candidate["retained"] == names - [name] }
      [name, {
        "retained" => analysis["retained"],
        "sufficient_without_group" => analysis["sufficient"],
        "group_is_necessary" => !analysis["sufficient"],
        "counterexample" => analysis["counterexample"]
      }]
    end.to_h
    full = analyses.find { |candidate| candidate["retained"] == names }
    wrong_total = analyses.map { |analysis| analysis["wrong_definitive"] }.inject(0, :+)
    unsupported_total = analyses.map { |analysis| analysis["unsupported_definitive"] }.inject(0, :+)
    full_mismatches = full["full_evidence_status_mismatches"]
    negatives = []
    negatives << {"code" => "FULL_WORLD_CLASS_NOT_SUFFICIENT", "detail" => "No sufficient subset can close this finite class"} unless full["sufficient"]
    hitting.each do |candidate|
      next if candidate["sufficient"]
      if minimum_hitting.include?(candidate)
        negatives << {"code" => "MINIMUM_HITTING_CANDIDATE_NOT_SUFFICIENT", "retained" => candidate["retained"]}
      end
    end
    negatives << {"code" => "WRONG_DEFINITIVE_NONZERO", "count" => wrong_total} if wrong_total > 0
    negatives << {"code" => "UNSUPPORTED_DEFINITIVE_NONZERO", "count" => unsupported_total} if unsupported_total > 0
    negatives << {"code" => "FULL_STATUS_MISMATCH", "items" => full_mismatches} unless full_mismatches.empty?

    output = {
      "certificate_version" => VERSION,
      "checker_version" => CheckerV5::VERSION,
      "split" => split_data["split"],
      "constraint_family" => kind,
      "scope" => "Finite declared world class only; semantic sufficiency uses VALID evidence and independent environment labels; INVALID evidence is checked separately",
      "world_count" => worlds.length,
      "world_ids" => worlds.map { |world| world["world_id"] },
      "world_label_provenance" => worlds.map do |world|
        {
          "world_id" => world["world_id"], "actual_label" => world["actual_label"],
          "evidence_validity" => world["evidence_validity"], "expected_proof_status" => world["expected_proof_status"],
          "proof_gap_obligations" => world["proof_gap_obligations"],
          "environment_witness_sha256" => world["environment_witness_sha256"],
          "labeler_version" => world["labeler_version"], "labeler_sha256" => world["labeler_sha256"]
        }
      end,
      "groups" => groups,
      "subset_count_including_empty" => analyses.length,
      "empty_set_enumerated" => analyses.first["retained"] == [],
      "sufficient_subset_count" => sufficient.length,
      "insufficient_subset_count" => insufficient.length,
      "full_world_model_sufficient" => full["sufficient"],
      "inclusion_minimal_sufficient_sets" => minimal_certificates,
      "minimum_cardinality" => minimum_cardinality,
      "minimum_cardinality_sets" => minimum_cardinality_sets,
      "minimum_total_bytes_unrounded" => minimum_bytes,
      "minimum_byte_sets" => minimum_byte_sets,
      "hitting_set_lower_bound_total_bytes_unrounded" => minimum_hitting_bytes,
      "hitting_candidate_count" => hitting.length,
      "hitting_candidates" => hitting.map { |candidate| {"retained" => candidate["retained"], "total_bytes_unrounded" => candidate["total_bytes_unrounded"], "sufficient" => candidate["sufficient"], "subset_index" => candidate["subset_index"]} },
      "minimum_hitting_candidates" => minimum_hitting.map { |candidate| {"retained" => candidate["retained"], "total_bytes_unrounded" => candidate["total_bytes_unrounded"], "sufficient" => candidate["sufficient"], "subset_index" => candidate["subset_index"]} },
      "single_group_necessity" => single_group,
      "wrong_definitive_total_all_subsets" => wrong_total,
      "unsupported_definitive_total_all_subsets" => unsupported_total,
      "full_evidence_status_mismatches" => full_mismatches,
      "expected_non_decisive_full_worlds" => worlds.select { |world| ["UNRESOLVED", "INVALID_PROOF"].include?(world["expected_proof_status"]) }.map { |world| {"world_id" => world["world_id"], "expected_proof_status" => world["expected_proof_status"], "proof_gap_obligations" => world["proof_gap_obligations"], "evidence_invalid_reasons" => world["evidence_invalid_reasons"]} },
      "negative_results" => negatives,
      "finite_semantics_closed" => full["sufficient"],
      "finite_checker_closed" => full["sufficient"] && wrong_total == 0 && unsupported_total == 0 && full_mismatches.empty?,
      "execution_passed" => wrong_total == 0 && unsupported_total == 0 && full_mismatches.empty?,
      "analyses" => analyses
    }
    if kind == "EX"
      without_ab = analyses.find { |candidate| candidate["retained"] == names - ["A_artifact_id_pair", "B_content_hash_pair"] }
      output["artifact_hash_substitution"] = {
        "without_artifact_ids_sufficient" => single_group["A_artifact_id_pair"]["sufficient_without_group"],
        "without_content_hashes_sufficient" => single_group["B_content_hash_pair"]["sufficient_without_group"],
        "without_both_sufficient" => without_ab["sufficient"],
        "joint_counterexample" => without_ab["counterexample"],
        "interpretation" => "Decision-level alternatives in this finite class only; not semantic equivalence or equal byte cost"
      }
      output["sink_coverage_reassessment"] = {
        "S_necessary" => single_group["S_sink_provenance"]["group_is_necessary"],
        "L_necessary" => single_group["L_coverage_status"]["group_is_necessary"],
        "interpretation" => "L can remain a proof-completeness obligation even when it is not necessary for independent environment-label identifiability"
      }
    end
    output
  end
end
