#!/usr/bin/env ruby
# frozen_string_literal: true

# Verify all public decisions and freeze candidates before any reference-label read.
require 'json'
require 'digest'
require_relative 'model_v5_common'

abort 'usage: model_v5_candidate_freeze.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '21_model_development')
ModelV5.verify_analysis_freeze(project)
grid_freeze_path = File.join(root, 'protocol', 'development_grid_v5_freeze.json')
grid_freeze = JSON.parse(File.binread(grid_freeze_path))
manifest_path = File.join(root, 'protocol', 'input_manifest_v5.json')
raise 'input manifest changed after grid freeze' unless Digest::SHA256.file(manifest_path).hexdigest == grid_freeze['input_manifest_sha256']
manifest = JSON.parse(File.binread(manifest_path))
completion_path = File.join(root, 'results', "grid_completion_v5_#{model}.json")
completion = JSON.parse(File.binread(completion_path))
raise 'grid completion denominator mismatch' unless completion['planned_packages'] == 72 && completion['completed_evaluation_packages'] == 72
rows = []
errors = []
manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  eval_dir = File.join(root, 'results', 'grid_evaluation_v5', model, blind_id)
  results = {}
  %w[direct local cascade].each do |method|
    path = File.join(eval_dir, "#{method}.json")
    unless File.file?(path)
      errors << "#{blind_id}: missing #{method}"
      next
    end
    result = JSON.parse(File.binread(path))
    results[method] = result
    errors << "#{blind_id}: #{method} identity" unless result['blind_package_id'] == blind_id && result['model'] == model
    errors << "#{blind_id}: #{method} decision" unless %w[C V INSUFFICIENT NO_VALID_OUTPUT].include?(result['decision'])
    errors << "#{blind_id}: #{method} operational" unless %w[OK NO_VALID_OUTPUT].include?(result['operational_status'])
    errors << "#{blind_id}: #{method} operational/decision contradiction" unless (result['operational_status'] == 'NO_VALID_OUTPUT') == (result['decision'] == 'NO_VALID_OUTPUT')
    next if method == 'cascade'
    if result['operational_status'] == 'OK'
      response_path = File.join(root, 'results', 'responses', model, 'grid_synthesis_v5', model, blind_id, "#{method}.json")
      errors << "#{blind_id}: #{method} response hash" unless File.file?(response_path) && Digest::SHA256.file(response_path).hexdigest == result['source_response_sha256']
      if method == 'direct'
        errors << "#{blind_id}: direct raw decision masked" unless result.dig('candidate', 'vt_label') == result['decision']
      elsif result['proof_valid']
        errors << "#{blind_id}: invalid local proof sealed" unless %w[C V].include?(result['decision']) && result['revalidation_status'] == 'SEALED' && result.dig('candidate', 'coverage') == 'complete' && result.dig('candidate', 'uncertainties') == [] && result.dig('independent_result', 'label') == result['decision']
      else
        errors << "#{blind_id}: invalid local proof decision" unless result['decision'] == 'INSUFFICIENT'
      end
    end
  end
  next unless results.length == 3
  route = ModelV5.cascade_route(results['direct'], results['local'])
  cascade = results['cascade']
  errors << "#{blind_id}: cascade route mismatch" unless cascade['decision'] == route['decision'] && cascade['cascade_path'] == route['cascade_path']
  errors << "#{blind_id}: cascade provenance mismatch" unless cascade['proof_valid'] == route['proof_valid'] && cascade['unsupported_definitive'] == route['unsupported_definitive']
  if %w[C V].include?(cascade['decision'])
    errors << "#{blind_id}: cascade provenance missing" if cascade['proof_valid'].nil? || cascade['unsupported_definitive'].nil?
  end
  errors << "#{blind_id}: cascade reference use" unless cascade['routing_uses_gold_or_reference'] == false
  %w[direct local cascade].each do |method|
    result = results[method]
    usage = result.dig('provider', 'usage')
    usage_complete = usage.is_a?(Hash) && %w[prompt_tokens completion_tokens total_tokens].all? { |key| usage[key].is_a?(Integer) && usage[key] >= 0 }
    rows << {
      'blind_package_id' => blind_id, 'instance_id' => record['instance_id'], 'pool_id' => record['pool_id'],
      'inclusion_weight' => record['inclusion_weight'], 'model' => model, 'method' => method,
      'repeat' => 1, 'decision' => result['decision'], 'operational_status' => result['operational_status'] || 'OK',
      'proof_valid' => result['proof_valid'], 'unsupported_definitive' => result['unsupported_definitive'],
      'revalidation_status' => result['revalidation_status'], 'proof_rejection_reason' => result['proof_rejection_reason'],
      'cascade_path' => result['cascade_path'], 'provider_usage' => usage,
      'usage_complete' => usage_complete, 'endpoint_reported_cost' => result.dig('provider', 'endpoint_reported_cost'),
      'latency_ms' => result.dig('provider', 'execution_time_ms'),
      'source_evaluation_sha256' => Digest::SHA256.file(File.join(eval_dir, "#{method}.json")).hexdigest
    }
  end
end
raise errors.join("\n") unless errors.empty?

# Coverage-matched direct abstention uses only public decisions and a frozen hash order.
direct_rows = rows.select { |row| row['method'] == 'direct' }
direct_definitive = direct_rows.count { |row| %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' }
cascade_definitive = rows.count { |row| row['method'] == 'cascade' && %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' }
baseline_status = cascade_definitive > direct_definitive ? 'INFEASIBLE_CASCADE_EXCEEDS_DIRECT' : 'FEASIBLE'
baseline_rows = []
if baseline_status == 'FEASIBLE'
  keep_ids = direct_rows.select { |row| %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' }.sort_by do |row|
    Digest::SHA256.hexdigest("20261126|#{row['blind_package_id']}")
  end.take(cascade_definitive).map { |row| row['blind_package_id'] }
  baseline_rows = direct_rows.map do |row|
    abstain = %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' && !keep_ids.include?(row['blind_package_id'])
    row.merge({
      'method' => 'direct_coverage_matched_abstention',
      'decision' => abstain ? 'INSUFFICIENT' : row['decision'],
      'baseline_abstained' => abstain,
      'baseline_rule' => 'sha256(20261126|blind_package_id), direct definitive count matched to cascade',
      'baseline_uses_reference' => false
    })
  end
  actual_baseline_definitive = baseline_rows.count { |row| %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' }
  raise 'coverage-matched baseline count mismatch' unless actual_baseline_definitive == cascade_definitive
  rows.concat(baseline_rows)
end
raise 'candidate row count mismatch' unless rows.length == (baseline_status == 'FEASIBLE' ? 288 : 216)
rows_path = File.join(root, 'results', "candidate_rows_v5_#{model}.jsonl")
raise 'candidate rows already exist' if File.exist?(rows_path)
ndjson = rows.map { |row| JSON.generate(row) + "\n" }.join
File.write(rows_path, ndjson)
freeze = {
  'schema_version' => 'model_development_candidate_freeze_v5', 'model' => model,
  'status' => 'CANDIDATES_FROZEN_REFERENCE_JOIN_AUTHORIZED',
  'candidate_rows_sha256' => Digest::SHA256.hexdigest(ndjson),
  'candidate_row_count' => rows.length, 'package_count' => manifest['records'].length,
  'methods' => %w[direct local cascade] + (baseline_status == 'FEASIBLE' ? %w[direct_coverage_matched_abstention] : []), 'repeat' => 1,
  'coverage_matched_baseline' => {
    'status' => baseline_status,
    'rule' => 'sha256(20261126|blind_package_id)',
    'cascade_definitive_count' => cascade_definitive,
    'baseline_definitive_count' => baseline_rows.count { |row| %w[C V].include?(row['decision']) },
    'uses_reference' => false
  },
  'grid_freeze_sha256' => Digest::SHA256.file(grid_freeze_path).hexdigest,
  'grid_completion_sha256' => Digest::SHA256.file(completion_path).hexdigest,
  'implementation_sha256' => Digest::SHA256.file(__FILE__).hexdigest,
  'decision_counts' => rows.group_by { |row| [row['method'], row['decision']] }.map { |key, values| { 'method' => key[0], 'decision' => key[1], 'count' => values.length } },
  'cascade_paths' => rows.select { |row| row['method'] == 'cascade' }.group_by { |row| row['cascade_path'] }.transform_values(&:length),
  'reference_labels_read' => false, 'official_results_read' => false,
  'routing_uses_gold_or_reference' => false,
  'production_external_validity' => 'open', 'global_checker_soundness' => 'open', 'icml_ready' => false
}
freeze_path = File.join(root, 'results', "candidate_freeze_v5_#{model}.json")
raise 'candidate freeze already exists' if File.exist?(freeze_path)
File.write(freeze_path, JSON.pretty_generate(freeze) + "\n")
puts JSON.generate({ status: freeze['status'], rows: rows.length, candidate_rows_sha256: freeze['candidate_rows_sha256'] })
