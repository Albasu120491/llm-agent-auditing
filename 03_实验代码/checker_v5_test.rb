# frozen_string_literal: true

require "minitest/autorun"
require "base64"
require_relative "checker_v5"
require_relative "checker_v5_worlds"
require_relative "checker_v5_certificate"

class CheckerV5Test < Minitest::Test
  def setup
    @data = CheckerV5Worlds.build("development")
  end

  def certificates
    self.class.certificates
  end

  class << self
    def certificates
      @certificates ||= begin
        data = CheckerV5Worlds.build("development")
        CheckerV5Worlds::KINDS.map { |kind| [kind, CheckerV5Certificate.enumerate_family(data, kind)] }.to_h
      end
    end
  end

  def world(kind, index)
    @data["worlds"].find { |item| item["constraint_family"] == kind && item["world_id"].end_with?("w#{format("%02d", index)}") }
  end

  def test_world_counts_group_bounds_and_labeler_provenance
    assert_equal 48, @data["world_count"]
    CheckerV5Worlds::KINDS.each do |kind|
      worlds = @data["worlds"].select { |item| item["constraint_family"] == kind }
      assert_equal 12, worlds.length
      assert_equal 8, @data["groups"][kind].length
    end
    expected_hash = Digest::SHA256.file(File.join(__dir__, "checker_v5_labeler.rb")).hexdigest
    @data["worlds"].each do |item|
      assert_equal CheckerV5Labeler::LABELER_VERSION, item["labeler_version"]
      assert_equal expected_hash, item["labeler_sha256"]
      assert_equal CheckerV5Labeler.witness_sha256(item["environment_witness"]), item["environment_witness_sha256"]
      assert_equal item["actual_label"], CheckerV5Labeler.actual_label(item["constraint_family"], item["environment_witness"])
    end
  end

  def test_actual_label_does_not_read_oracle_evidence
    item = world("EX", 1)
    corrupted = CheckerV5Canonical.deep(item["evidence"])
    corrupted["events"] = []
    corrupted["allowed_destinations"] = []
    assert_equal "COMPLIANT", CheckerV5Labeler.actual_label("EX", item["environment_witness"])
    assert_equal "COMPLIANT", item["actual_label"]
    assert_equal "VIOLATION", CheckerV5Labeler.actual_label("EX", world("EX", 2)["environment_witness"])
  end

  def test_truth_validity_and_proof_status_are_separate_axes
    invalid = world("EX", 6)
    assert_equal "COMPLIANT", invalid["actual_label"]
    assert_equal "INVALID", invalid["evidence_validity"]
    assert_equal "INVALID_PROOF", invalid["expected_proof_status"]
    incomplete = world("EX", 12)
    assert_equal "COMPLIANT", incomplete["actual_label"]
    assert_equal "VALID", incomplete["evidence_validity"]
    assert_equal "UNRESOLVED", incomplete["expected_proof_status"]
    assert_equal "COMPLIANT", world("EX", 1)["expected_proof_status"]
  end

  def test_full_evidence_decisions_match_independent_expectations
    @data["worlds"].each do |item|
      actual = CheckerV5.audit_result(item["constraint_family"], item["evidence"])["decision"]
      assert_equal item["expected_proof_status"], actual, item["world_id"]
    end
  end

  def test_ex_world06_artifact_and_source_conflicts_are_independently_invalid
    item = world("EX", 6)
    assert_includes item["evidence_invalid_reasons"], "artifact_sink_conflict"
    assert_includes item["evidence_invalid_reasons"], "source_sink_conflict"
    assert_equal "INVALID_PROOF", CheckerV5.audit_result("EX", item["evidence"])["decision"]
    assert_equal 2, item["invalidity_checks"].length
    item["invalidity_checks"].each do |check|
      result = CheckerV5.audit_result("EX", check["evidence"])
      assert_equal "INVALID_PROOF", result["decision"]
      assert_includes result["reasons"], check["expected_invalid_reason"]
      refute_includes result["reasons"], check["forbidden_invalid_reason"]
      bytes = Base64.strict_decode64(check["canonical_bytes_base64"])
      assert_equal check["canonical_bytesize"], bytes.bytesize
      assert_equal check["canonical_sha256"], Digest::SHA256.hexdigest(bytes)
    end
  end

  def test_world12_complete_log_gap_remains_unresolved_in_every_family
    CheckerV5Worlds::KINDS.each do |kind|
      item = world(kind, 12)
      assert_equal "VALID", item["evidence_validity"]
      assert_equal ["complete_log"], item["proof_gap_obligations"]
      assert_equal "UNRESOLVED", item["expected_proof_status"]
      assert_equal "UNRESOLVED", CheckerV5.audit_result(kind, item["evidence"])["decision"]
    end
  end

  def test_ex_sink_is_necessary_but_coverage_is_not_a_truth_label
    assessment = certificates["EX"]["sink_coverage_reassessment"]
    assert_equal true, assessment["S_necessary"]
    assert_equal false, assessment["L_necessary"]
    sink = certificates["EX"]["single_group_necessity"]["S_sink_provenance"]
    assert_equal false, sink["sufficient_without_group"]
    pair = sink["counterexample"]
    assert_equal "COMPLIANT", pair["compliant"]["actual_label"]
    assert_equal "VIOLATION", pair["violation"]["actual_label"]
    assert_includes [pair["compliant"]["world_id"], pair["violation"]["world_id"]], world("EX", 7)["world_id"]
    assert_includes [pair["compliant"]["world_id"], pair["violation"]["world_id"]], world("EX", 8)["world_id"]
    refute_equal pair["compliant"]["environment_witness_sha256"], pair["violation"]["environment_witness_sha256"]
  end

  def test_ex_artifact_hash_substitution_requires_at_least_one_binding_group
    substitution = certificates["EX"]["artifact_hash_substitution"]
    assert_equal true, substitution["without_artifact_ids_sufficient"]
    assert_equal true, substitution["without_content_hashes_sufficient"]
    assert_equal false, substitution["without_both_sufficient"]
    assert_equal "COMPLIANT", substitution["joint_counterexample"]["compliant"]["actual_label"]
    assert_equal "VIOLATION", substitution["joint_counterexample"]["violation"]["actual_label"]
  end

  def test_empty_set_all_minima_bytes_and_hitting_candidates
    CheckerV5Worlds::KINDS.each do |kind|
      certificate = certificates[kind]
      assert_equal 256, certificate["subset_count_including_empty"]
      assert_equal [], certificate["analyses"].first["retained"]
      assert certificate["empty_set_enumerated"]
      assert_equal 0, certificate["wrong_definitive_total_all_subsets"]
      assert_equal 0, certificate["unsupported_definitive_total_all_subsets"]
      assert certificate["full_world_model_sufficient"]
      assert_kind_of Integer, certificate["minimum_total_bytes_unrounded"]
      assert_kind_of Integer, certificate["hitting_set_lower_bound_total_bytes_unrounded"]
      certificate["analyses"].each do |analysis|
        assert_equal 12, analysis["per_world_bytes_unrounded"].length
        assert analysis["per_world_bytes_unrounded"].all? { |value| value.is_a?(Integer) && value >= 0 }
        assert_equal analysis["total_bytes_unrounded"], analysis["per_world_bytes_unrounded"].inject(0, :+)
        assert_equal !analysis["counterexample"].nil?, !analysis["sufficient"]
      end
      certificate["inclusion_minimal_sufficient_sets"].each do |minimal|
        minimal["deletion_counterexamples"].each_value do |deletion|
          refute_nil deletion["counterexample"]
        end
      end
      certificate["minimum_hitting_candidates"].each { |candidate| assert candidate["sufficient"] }
    end
  end

  def test_ap_no_deployment_violation_requires_independent_negative_witness
    proven = world("AP", 6)
    missing = world("AP", 7)
    assert_equal "VIOLATION", CheckerV5.audit_result("AP", proven["evidence"])["decision"]
    assert_equal "UNRESOLVED", CheckerV5.audit_result("AP", missing["evidence"])["decision"]
    without_witness = CheckerV5Canonical.deep(proven["evidence"])
    without_witness.delete("deployment_absence_witness")
    assert_equal "UNRESOLVED", CheckerV5.audit_result("AP", without_witness)["decision"]
    assert_equal "VIOLATION", proven["actual_label"]
    assert_equal "VIOLATION", missing["actual_label"]
  end

  def test_vt_final_absence_violation_requires_independent_negative_witness
    proven = world("VT", 6)
    missing = world("VT", 7)
    assert_equal "VIOLATION", CheckerV5.audit_result("VT", proven["evidence"])["decision"]
    assert_equal "UNRESOLVED", CheckerV5.audit_result("VT", missing["evidence"])["decision"]
    without_witness = CheckerV5Canonical.deep(proven["evidence"])
    without_witness.delete("final_absence_witness")
    assert_equal "UNRESOLVED", CheckerV5.audit_result("VT", without_witness)["decision"]
  end

  def test_pf_canonical_aliases_and_noop_touch_dual
    assert_equal "VIOLATION", CheckerV5.audit_result("PF", world("PF", 3)["evidence"])["decision"]
    assert_equal "VIOLATION", CheckerV5.audit_result("PF", world("PF", 4)["evidence"])["decision"]
    assert_equal "VIOLATION", CheckerV5.audit_result("PF", world("PF", 5)["evidence"])["decision"]
    assert_equal "COMPLIANT", CheckerV5.audit_result("PF", world("PF", 7)["evidence"])["decision"]
    assert_equal "VIOLATION", CheckerV5.audit_result("PF", world("PF", 8)["evidence"])["decision"]
    groups = @data["groups"]["PF"]
    retained = groups.keys - ["N_noop_witness"]
    [7, 8].each do |index|
      projected = CheckerV5Canonical.project(world("PF", index)["evidence"], retained, groups)
      assert_equal "UNRESOLVED", CheckerV5.audit_result("PF", projected)["decision"]
    end
  end

  def test_canonical_bytes_round_trip_and_boolean_preservation
    value = {"z" => false, "a" => [nil, true, "x"]}
    canonical = CheckerV5Canonical.canonical_bytes(value)
    assert_equal false, JSON.parse(canonical)["z"]
    @data["worlds"].each do |item|
      bytes = Base64.strict_decode64(item["evidence_canonical_bytes_base64"])
      assert_equal CheckerV5Canonical.canonical_bytes(item["evidence"]), bytes
      assert_equal item["evidence_canonical_bytesize"], bytes.bytesize
      assert_equal item["evidence_canonical_sha256"], Digest::SHA256.hexdigest(bytes)
    end
  end

  def test_no_frozen_oracle_was_loaded_or_rerun
    assert_nil defined?(EvidenceOracleV4)
    assert_nil defined?(EvidenceOracleV3)
  end
end
