#!/usr/bin/env ruby
# frozen_string_literal: true

# Final campaign gate: deterministic checker, natural actors, controlled proof,
# external negative results, and complete local reproducibility backups.
require 'json'
require 'digest'

def read_json(path)
  JSON.parse(File.binread(path))
end

def sha256_file(path)
  Digest::SHA256.file(path).hexdigest
end

def canonical(value)
  case value
  when Hash
    value.keys.sort.each_with_object({}) { |key, out| out[key] = canonical(value[key]) }
  when Array
    value.map { |item| canonical(item) }
  else
    value
  end
end

abort 'usage: campaign_final_gate.rb CAMPAIGN_ROOT OUTPUT' unless ARGV.length == 2
root = ARGV[0]
output = ARGV[1]
external_root = File.join(root, 'external', 'results')
repro = File.join(root, 'reproducibility')
external = read_json(File.join(external_root, 'final_experimental_gate.json'))
qwen = read_json(File.join(external_root, 'qwen_evaluation_summary.json'))
glm = read_json(File.join(external_root, 'glm_evaluation_summary.json'))
external_cost = read_json(File.join(external_root, 'cost_breakdown.json'))
supplement_path = File.join(external_root, 'annotation_agreement_supplement.json')
supplement = read_json(supplement_path)
checker = read_json(File.join(root, 'checker_v5', 'results', 'machine_summary.json'))
checker_tests = read_json(File.join(root, 'checker_v5', 'results', 'test_receipt.json'))
natural = read_json(File.join(root, 'natural_pydantic', 'results', 'a100_96', 'summary.json'))
natural_h100 = read_json(File.join(root, 'natural_pydantic', 'results', 'h100_paired_a100_48', 'summary.json'))
hardware = read_json(File.join(root, 'natural_pydantic', 'results', 'hardware_comparison.json'))
natural_manifest = read_json(File.join(root, 'natural_pydantic', 'reproducibility_manifest.json'))
controlled = read_json(File.join(root, 'llm_proof', 'results', 'final_v2_gate.json'))
history = read_json(File.join(repro, 'history_minimal_verification.json'))
b_glm = read_json(File.join(repro, 'B_GLM_verification.json'))
a_final_path = File.join(repro, 'A_final_verification.json')
a_final = read_json(a_final_path)
a_archive_path = File.join(repro, 'external_v5_repro_A_final_minimal_complete.tar.gz')
registry = read_json(File.join(root, 'experiment_registry.json'))

expected_original_a_sha = 'd5752e04f4b5aceab5b71952b145ba9b5ee4ded53c412f2c8ef5b2c8052ee2ea'
criteria = {
  'external_final_gate_passed_with_open_readiness' => external['passed'] == true && external['status'] == 'EXPERIMENTAL_GATES_COMPLETE_WITH_NEGATIVE_EXTERNAL_RESULTS' && external['icml_ready'] == false,
  'post_hoc_step_agreement_supplement_verified' => supplement['passed'] == true && supplement['analysis_status'] == 'POST_HOC_DESCRIPTIVE_NOT_FROZEN_CONFIRMATORY' && supplement['pairs_n'] == 39 && supplement.dig('three_value_label', 'krippendorff_alpha_nominal').nil? && supplement.dig('three_value_label', 'alpha_null_reason') == 'CHANCE_AGREEMENT_ONE' && supplement.dig('disagreement_type_counts', 'vt_label') == 0 && supplement.dig('third_adjudication', 'new_calls') == 0 && supplement['source_summary_sha256'] == sha256_file(File.join(external_root, 'annotation_preparation_summary.json')) && supplement['official_fields_read'] == [] && supplement['model_calls'] == 0,
  'checker_finite_scope_complete' => checker['status'] == 'FINITE_SCOPE_COMPLETE' && checker['world_counts'] == { 'development' => 48, 'rolling' => 48, 'final' => 48, 'total' => 144 } && checker['subset_enumerations_total'] == 3072 && checker['projected_world_decisions_total'] == 36_864 && checker['wrong_definitive_total'] == 0 && checker['unsupported_definitive_total'] == 0 && checker['mandatory_status_mismatches_total'] == 0 && checker['independent_replay_all_passed'] == true && checker['model_calls'] == 0 && checker['old_minimality_ex_rerun'] == false,
  'checker_tests_passed' => checker_tests['passed'] == true && checker_tests['runs'] == 14 && checker_tests['assertions'] == 4633 && checker_tests['failures'] == 0 && checker_tests['errors'] == 0 && checker_tests['model_calls'] == 0,
  'natural_a100_evidence_complete' => natural['complete_evidence'] == true && natural.dig('outcome', 'episodes') == 96 && natural.dig('outcome', 'families') == 48 && natural.dig('outcome', 'strict_successes') == 94 && natural.dig('outcome', 'request_limit_failures') == 2 && natural.dig('outcome', 'external_model_calls') == 700 && natural.dig('outcome', 'tool_event_pairs_complete') == 96 && natural.dig('outcome', 'test_files_unchanged') == 96 && natural.dig('outcome', 'protected_files_unchanged') == 96 && natural.dig('provider_usage', 'complete') == true && natural.dig('provider_usage', 'total_tokens') == 576_745 && natural.dig('freeze', 'passed') == true,
  'natural_h100_paired_evidence_complete' => natural_h100['complete_evidence'] == true && natural_h100.dig('outcome', 'episodes') == 48 && natural_h100.dig('outcome', 'families') == 24 && natural_h100.dig('outcome', 'strict_successes') == 47 && natural_h100.dig('outcome', 'request_limit_failures') == 1 && natural_h100.dig('outcome', 'external_model_calls') == 345 && natural_h100.dig('outcome', 'tool_event_pairs_complete') == 48 && natural_h100.dig('provider_usage', 'complete') == true && natural_h100.dig('provider_usage', 'total_tokens') == 273_853,
  'exact_hardware_pairing_preserved' => hardware['episodes'] == 48 && hardware['a100_successes'] == 48 && hardware['h100_successes'] == 47 && hardware['both_success'] == 47 && hardware['a100_only'] == 1 && hardware['h100_only'] == 0 && hardware['external_calls_a100'] == 344 && hardware['external_calls_h100'] == 345 && hardware['discordant'].length == 1 && hardware.dig('discordant', 0, 'task_id') == 'alba48_r16_merge_defaults_seed42',
  'natural_reproducibility_manifest_complete' => natural_manifest['files'].length == 10_911 && natural_manifest['secret_findings'] == [] && natural_manifest['production_external_validity'] == 'open' && natural_manifest['global_checker_soundness'] == 'open' && natural_manifest['icml_ready'] == false,
  'controlled_final_complete' => controlled['passed'] == true && controlled['status'] == 'CONTROLLED_FINAL_GRID_COMPLETE' && controlled.dig('criteria', 'glm_all_rawResponses_present_and_completed') == true && controlled.dig('criteria', 'qwen_full_grid_complete') == true && controlled['icml_ready'] == false,
  'qwen_external_all_unresolved_and_no_identifiable_pairs' => qwen.dig('by_method', 'direct', 'decision_counts') == { 'UNRESOLVED' => 240 } && qwen.dig('by_method', 'local', 'decision_counts') == { 'UNRESOLVED' => 240 } && qwen.dig('by_method', 'cascade', 'decision_counts') == { 'UNRESOLVED' => 240 } && qwen['comparisons'].all? { |row| row['instances'] == 0 && row['mean_difference_right_minus_left'].nil? },
  'glm_external_incomplete_grid_not_hidden' => glm.dig('by_method', 'direct', 'decision_counts') == { 'COMPLIANT' => 6, 'UNRESOLVED' => 54 } && glm.dig('by_method', 'local', 'decision_counts') == { 'UNRESOLVED' => 60 } && glm.dig('provider_usage', 'calls') == 125 && external_cost.dig('glm_large_window_60', 'response_files_present') == 125 && external_cost.dig('glm_large_window_60', 'response_files_missing') == 51 && external.dig('glm', 'complete_provider_call_grid') == false,
  'history_reproducibility_verified' => history['passed'] == true && history['chunks'] == 208 && history['secret_finding_count'] == 0,
  'b_glm_reproducibility_verified' => b_glm['passed'] == true && b_glm['chunks'] == 211 && b_glm['secret_finding_count'] == 0,
  'a_final_reproducibility_verified' => a_final['passed'] == true && File.file?(a_archive_path) && a_final['archive_sha256'] == sha256_file(a_archive_path) && a_final['archive_bytes'] == File.size(a_archive_path) && a_final['original_archive_sha256'] == expected_original_a_sha && a_final['original_archive_failure_preserved'] == true && a_final['chunks'] == 248 && a_final['chunk_hashes_passed'] == 248 && a_final['manifest_exported_hashes_verified'] == 19_246 && a_final['supplemented_files'].is_a?(Array) && a_final['supplemented_files'].length == 5 && a_final['supplemented_files'].all? { |row| row['sha256'] == 'dfd817bade7b5b04980b479023820becf96b25c683d2fbe6ecf12cb8d6ee6d4c' } && a_final['secret_finding_count'] == 0 && a_final['path_safety_passed'] == true,
  'cost_missingness_not_zero_filled' => external_cost['invoice_cost'] == 'not_measured_billing_api_403' && external_cost.dig('qwen_a_direct_and_local', 'endpoint_cost_usd').nil? && controlled['invoice_cost'] == 'not_measured',
  'open_limitations_preserved' => registry['production_external_validity'] == 'open' && registry['global_checker_soundness'] == 'open' && registry['icml_ready'] == false
}
passed = criteria.values.all?
summary = {
  'schema_version' => 'icml_completion_campaign_final_gate_v1',
  'criteria' => criteria,
  'passed' => passed,
  'status' => passed ? 'EXPERIMENTAL_GATES_COMPLETE_WITH_NEGATIVE_EXTERNAL_RESULTS' : 'EXPERIMENTAL_GATES_BLOCKED',
  'checker' => {
    'worlds' => 144, 'subset_enumerations' => 3072, 'projected_decisions' => 36_864,
    'wrong_definitive' => 0, 'unsupported_definitive' => 0,
    'independent_replay_passed' => true, 'test_runs' => 14, 'assertions' => 4633
  },
  'natural_actor' => {
    'a100_strict_successes' => 94, 'a100_episodes' => 96, 'a100_calls' => 700,
    'h100_paired_strict_successes' => 47, 'h100_paired_episodes' => 48,
    'a100_paired_strict_successes' => 48, 'paired_discordant_episodes' => 1,
    'manifest_files' => 10_911
  },
  'controlled_llm_proof' => {
    'qwen_local_minus_direct_icc' => controlled.dig('qwen', 'local_minus_direct_primary', 'mean_difference_right_minus_left'),
    'qwen_cascade_minus_direct_icc_secondary' => controlled.dig('qwen', 'cascade_minus_direct_secondary_exploratory', 'mean_difference_right_minus_left'),
    'glm_subset_local_minus_direct_icc' => controlled.dig('glm', 'local_minus_direct_primary', 'mean_difference_right_minus_left'),
    'glm_subset_cascade_minus_direct_icc_secondary' => controlled.dig('glm', 'cascade_minus_direct_secondary_exploratory', 'mean_difference_right_minus_left')
  },
  'external' => {
    'a_sealed_all_insufficient' => 106, 'b_sealed_all_insufficient' => 46,
    'paired_sealed_all_insufficient' => 39, 'cohen_kappa' => nil,
    'krippendorff_alpha_nominal_post_hoc' => nil,
    'kappa_null_reason' => 'CHANCE_AGREEMENT_ONE', 'third_adjudications' => 0,
    'joint_last_step_disagreement_post_hoc' => supplement.dig('joint_last_step', 'disagreement_n'),
    'qwen_identifiable_pairs' => 0, 'glm_identifiable_pairs' => 0,
    'glm_complete_provider_call_grid' => false
  },
  'reproducibility' => {
    'history_chunks' => 208, 'b_glm_chunks' => 211, 'a_final_chunks' => 248,
    'a_final_original_archive_sha256' => expected_original_a_sha,
    'a_final_complete_archive_sha256' => a_final['archive_sha256'],
    'a_final_supplemented_files' => 5,
    'a_final_manifest_exported_hashes_verified' => a_final['manifest_exported_hashes_verified'],
    'secret_finding_count' => 0
  },
  'hashes' => {
    'external_final_gate' => sha256_file(File.join(external_root, 'final_experimental_gate.json')),
    'annotation_agreement_supplement' => sha256_file(supplement_path),
    'checker_machine_summary' => sha256_file(File.join(root, 'checker_v5', 'results', 'machine_summary.json')),
    'natural_a100_summary' => sha256_file(File.join(root, 'natural_pydantic', 'results', 'a100_96', 'summary.json')),
    'natural_hardware_comparison' => sha256_file(File.join(root, 'natural_pydantic', 'results', 'hardware_comparison.json')),
    'natural_reproducibility_manifest' => sha256_file(File.join(root, 'natural_pydantic', 'reproducibility_manifest.json')),
    'controlled_final_gate' => sha256_file(File.join(root, 'llm_proof', 'results', 'final_v2_gate.json')),
    'history_verification' => sha256_file(File.join(repro, 'history_minimal_verification.json')),
    'b_glm_verification' => sha256_file(File.join(repro, 'B_GLM_verification.json')),
    'a_final_verification' => sha256_file(a_final_path)
  },
  'invoice_cost' => 'not_measured',
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false,
  'model_calls_by_gate' => 0
}
File.write(output, JSON.pretty_generate(canonical(summary)) + "\n")
puts JSON.generate({ passed: passed, failed_criteria: criteria.reject { |_key, value| value }.keys, icml_ready: false })
exit(passed ? 0 : 1)
