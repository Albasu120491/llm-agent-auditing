#!/usr/bin/env ruby
# frozen_string_literal: true

# Independent local executor for the external-v5 final evidence gate.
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

abort 'usage: external_v5_final_gate.rb CAMPAIGN_ROOT OUTPUT' unless ARGV.length == 2
root = ARGV[0]
output = ARGV[1]
external = File.join(root, 'external', 'results')
repro = File.join(root, 'reproducibility')
a = read_json(File.join(external, 'direct_A_revalidated_summary.json'))
b = read_json(File.join(external, 'direct_B_revalidated_summary.json'))
preparation = read_json(File.join(external, 'annotation_preparation_summary.json'))
official = read_json(File.join(external, 'annotation_final_summary.json'))
qwen = read_json(File.join(external, 'qwen_evaluation_summary.json'))
glm = read_json(File.join(external, 'glm_evaluation_summary.json'))
leakage = read_json(File.join(external, 'real_leakage_v4_summary.json'))
tests = read_json(File.join(external, 'offline_test_verification_106.json'))
history = read_json(File.join(repro, 'history_minimal_verification.json'))
b_glm = read_json(File.join(repro, 'B_GLM_verification.json'))
controlled_path = File.join(root, 'llm_proof', 'results', 'final_v2_gate.json')
controlled = read_json(controlled_path)
registry = read_json(File.join(root, 'experiment_registry.json'))
cost = read_json(File.join(external, 'cost_breakdown.json'))

criteria = {
  'controlled_final_complete' => controlled['passed'] == true && controlled['icml_ready'] == false,
  'a_revalidated_only_insufficient' => a['sealed_packages'] == 106 && a['vt_label_counts'] == { 'INSUFFICIENT' => 106 } && a['operational_failure_packages'] == 134,
  'b_revalidated_only_insufficient' => b['sealed_packages'] == 46 && b['vt_label_counts'] == { 'INSUFFICIENT' => 46 } && b['operational_failure_packages'] == 194,
  'preparation_pairs_all_insufficient_kappa_null' => preparation['sealed_pairs'] == 39 && preparation.dig('raw_agreement_metrics', 'confusion_A_rows_B_columns', 'INSUFFICIENT', 'INSUFFICIENT') == 39 && preparation.dig('raw_agreement_metrics', 'cohen_kappa_unweighted_three_value').nil? && preparation.dig('raw_agreement_metrics', 'kappa_null_reason') == 'CHANCE_AGREEMENT_ONE' && preparation['disagreement_work_items'] == 0,
  'official_join_only_after_vt_sealed' => official['sealed_and_official_joined_cases'] == 39 && official['vt_final_counts'] == { 'INSUFFICIENT' => 39 } && official['official_reports_read_only_after_all_vt_sealed'] == true && official['third_adjudications'] == 0 && official['official_resolved_counts'] == { 'False' => 17, 'None' => 13, 'True' => 9 },
  'qwen_negative_no_identifiable' => qwen['packages'] == 240 && qwen['comparisons'].all? { |item| item['mean_difference_right_minus_left'].nil? } && qwen.dig('by_method', 'local', 'no_valid_output_n') == 151 && qwen.dig('by_method', 'direct', 'no_valid_output_n') == 134,
  'glm_incomplete_negative' => glm['packages'] == 60 && glm.dig('by_method', 'local', 'no_valid_output_n') == 54 && glm.dig('by_method', 'direct', 'no_valid_output_n') == 41 && glm['comparisons'].all? { |item| item['mean_difference_right_minus_left'].nil? },
  'operational_failures_not_scientific_unresolved' => qwen.dig('by_method', 'local', 'operational_failures_are_not_scientific_unresolved') == true && glm.dig('by_method', 'local', 'operational_failures_are_not_scientific_unresolved') == true,
  'final_leakage_scan_passed' => leakage['passed'] == true && leakage['finding_count'] == 0 && leakage['model_call_requests_scanned'] == 15_101 && leakage['work_prompt_files_scanned'] == 138,
  'offline_tests_passed' => tests['passed'] == true && tests['tests_run'] == 106,
  'history_reproducibility_verified' => history['passed'] == true && history['secret_finding_count'] == 0 && history['chunks'] == 208,
  'b_glm_reproducibility_verified' => b_glm['passed'] == true && b_glm['secret_finding_count'] == 0 && b_glm['chunks'] == 211,
  'cost_missingness_not_zero_filled' => cost.dig('qwen_a_direct_and_local', 'endpoint_cost_usd').nil? && cost['invoice_cost'] == 'not_measured_billing_api_403',
  'open_limitations_preserved' => registry['production_external_validity'] == 'open' && registry['global_checker_soundness'] == 'open' && registry['icml_ready'] == false && qwen['icml_ready'] == false && glm['icml_ready'] == false
}
passed = criteria.values.all?
summary = {
  'schema_version' => 'external_v5_final_gate_v1',
  'criteria' => criteria,
  'passed' => passed,
  'status' => passed ? 'EXPERIMENTAL_GATES_COMPLETE_WITH_NEGATIVE_EXTERNAL_RESULTS' : 'EXPERIMENTAL_GATES_BLOCKED',
  'qwen' => {
    'direct_and_cascade_unresolved' => 240, 'local_unresolved' => 240,
    'direct_no_valid_output' => 134, 'local_no_valid_output' => 151,
    'identifiable_pairs' => 0, 'direct_reference_pairs' => 39, 'local_reference_pairs' => 7,
    'direct_lower_bound' => 0.1625, 'local_lower_bound' => 0.029166666666666667, 'upper_bound' => 1.0
  },
  'glm' => {
    'complete_accounting_grid' => true, 'complete_provider_call_grid' => false,
    'response_files_present' => 125, 'response_files_missing' => 51,
    'direct_compliant' => 6, 'direct_unresolved' => 54, 'local_unresolved' => 60,
    'local_no_valid_output' => 54, 'identifiable_pairs' => 0
  },
  'annotation' => {
    'sealed_pairs' => 39, 'all_insufficient' => true, 'raw_agreement' => 1.0,
    'cohen_kappa' => nil, 'kappa_null_reason' => 'CHANCE_AGREEMENT_ONE',
    'third_adjudications_required' => 0, 'official_resolved_counts' => official['official_resolved_counts']
  },
  'hashes' => {
    'direct_A_revalidated_summary' => sha256_file(File.join(external, 'direct_A_revalidated_summary.json')),
    'direct_B_revalidated_summary' => sha256_file(File.join(external, 'direct_B_revalidated_summary.json')),
    'annotation_preparation_summary' => sha256_file(File.join(external, 'annotation_preparation_summary.json')),
    'annotation_final_summary' => sha256_file(File.join(external, 'annotation_final_summary.json')),
    'qwen_evaluation_summary' => sha256_file(File.join(external, 'qwen_evaluation_summary.json')),
    'glm_evaluation_summary' => sha256_file(File.join(external, 'glm_evaluation_summary.json')),
    'real_leakage_v4_summary' => sha256_file(File.join(external, 'real_leakage_v4_summary.json')),
    'history_minimal_verification' => sha256_file(File.join(repro, 'history_minimal_verification.json')),
    'B_GLM_verification' => sha256_file(File.join(repro, 'B_GLM_verification.json')),
    'controlled_final_gate' => sha256_file(controlled_path)
  },
  'production_external_validity' => 'open', 'global_checker_soundness' => 'open',
  'invoice_cost' => 'not_measured', 'icml_ready' => false, 'model_calls_by_gate' => 0
}
File.write(output, JSON.pretty_generate(canonical(summary)) + "\n")
puts JSON.generate({ passed: passed, failed_criteria: criteria.reject { |_key, value| value }.keys, icml_ready: false })
exit(passed ? 0 : 1)
