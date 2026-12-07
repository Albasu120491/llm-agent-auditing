#!/usr/bin/env ruby
# frozen_string_literal: true

# Evaluate and freeze all fresh48 indexed direct/local/cascade candidates without references.
require 'json'
require 'digest'
require 'fileutils'
require 'open3'
require 'rbconfig'
require_relative 'indexed_v6_common'

def write_json(path, value)
  FileUtils.mkdir_p(File.dirname(path))
  File.write(path, JSON.pretty_generate(value) + "\n")
end

def missing_result(model, blind_id, stage, work_path)
  {
    'schema_version' => 'indexed_local_proof_evaluation_v6', 'blind_package_id' => blind_id,
    'stage' => stage, 'model' => model, 'operational_status' => 'NO_VALID_OUTPUT',
    'decision' => 'NO_VALID_OUTPUT', 'proof_valid' => false, 'unsupported_definitive' => false,
    'failure_class' => 'MISSING_RESPONSE', 'failure_reason' => 'planned indexed synthesis response missing',
    'source_work_sha256' => Digest::SHA256.file(work_path).hexdigest, 'source_response_sha256' => nil,
    'provider' => { 'usage' => nil, 'endpoint_reported_cost' => nil },
    'evidence_scope' => 'PUBLIC_CANDIDATE_INDEX',
    'model_calls_by_evaluator' => 0, 'icml_ready' => false
  }
end

abort 'usage: indexed_v6_freeze_grid.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '22_indexed_local_proof')
IndexedV6.verify_analysis_freeze(project)
manifest_path = File.join(root, 'protocol', 'input_manifest_v6.json')
manifest = JSON.parse(File.binread(manifest_path))
evaluator = File.join(__dir__, 'indexed_v6_evaluate_work.rb')
records = []
manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  eval_dir = File.join(root, 'results', 'evaluations_v6', model, blind_id)
  %w[direct local].each do |stage|
    work_path = File.join(root, 'work', blind_id, "#{stage}.json")
    response_path = File.join(root, 'results', 'responses', model, 'indexed_v6', blind_id, "#{stage}.json")
    eval_path = File.join(eval_dir, "#{stage}.json")
    next if File.file?(eval_path)
    if File.file?(response_path)
      stdout, stderr, status = Open3.capture3(RbConfig.ruby, evaluator, model, stage, work_path, response_path, eval_dir)
      warn stderr unless stderr.empty?
      warn stdout unless stdout.empty?
      raise "evaluator failed without a result for #{blind_id}/#{stage}" unless File.file?(eval_path)
      raise "independent implementation error for #{blind_id}/#{stage}" if status.exitstatus == 3
      raise "unexpected evaluator exit #{status.exitstatus} for #{blind_id}/#{stage}" unless [0, 1].include?(status.exitstatus)
    else
      write_json(eval_path, missing_result(model, blind_id, stage, work_path))
    end
  end
  direct = JSON.parse(File.binread(File.join(eval_dir, 'direct.json')))
  local = JSON.parse(File.binread(File.join(eval_dir, 'local.json')))
  route = ModelV5.cascade_route(direct, local)
  write_json(File.join(eval_dir, 'cascade.json'), {
    'schema_version' => 'indexed_local_proof_cascade_v6', 'blind_package_id' => blind_id, 'model' => model,
    'decision' => route['decision'],
    'operational_status' => route['decision'] == 'NO_VALID_OUTPUT' ? 'NO_VALID_OUTPUT' : 'OK',
    'cascade_path' => route['cascade_path'], 'proof_valid' => route['proof_valid'],
    'unsupported_definitive' => route['unsupported_definitive'], 'revalidation_status' => route['revalidation_status'],
    'proof_rejection_reason' => route['proof_rejection_reason'],
    'local_proof_valid' => local['proof_valid'], 'local_decision' => local['decision'], 'direct_decision' => direct['decision'],
    'routing_uses_gold_or_reference' => false,
    'routing_uses_native_information_hidden_from_model' => false,
    'evidence_scope' => 'PUBLIC_CANDIDATE_INDEX',
    'direct_sha256' => Digest::SHA256.file(File.join(eval_dir, 'direct.json')).hexdigest,
    'local_sha256' => Digest::SHA256.file(File.join(eval_dir, 'local.json')).hexdigest,
    'model_calls_by_evaluator' => 0, 'icml_ready' => false
  })
  records << {
    'blind_package_id' => blind_id, 'direct_operational' => direct['operational_status'],
    'local_operational' => local['operational_status'], 'cascade_decision' => route['decision'],
    'cascade_path' => route['cascade_path']
  }
end
completion = {
  'schema_version' => 'indexed_local_proof_grid_completion_v6', 'model' => model,
  'protocol_revision' => 'v6.1-pre-execution-public-evidence-repair',
  'planned_packages' => manifest['records'].length, 'completed_evaluation_packages' => records.length,
  'planned_direct_local_calls' => manifest['records'].length * 2,
  'response_artifacts_present' => records.sum do |row|
    %w[direct local].count do |stage|
      File.file?(File.join(root, 'results', 'responses', model, 'indexed_v6', row['blind_package_id'], "#{stage}.json"))
    end
  end,
  'direct_no_valid_output' => records.count { |row| row['direct_operational'] == 'NO_VALID_OUTPUT' },
  'local_no_valid_output' => records.count { |row| row['local_operational'] == 'NO_VALID_OUTPUT' },
  'implementation_errors' => records.count { |row| [row['direct_operational'], row['local_operational']].include?('IMPLEMENTATION_ERROR') },
  'records' => records, 'successful_subset_replaces_planned_denominator' => false,
  'reference_labels_read' => false, 'icml_ready' => false
}
completion_path = File.join(root, 'results', "grid_completion_v6_#{model}.json")
raise 'grid completion already exists' if File.exist?(completion_path)
write_json(completion_path, completion)

errors = []
rows = []
manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  eval_dir = File.join(root, 'results', 'evaluations_v6', model, blind_id)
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
    errors << "#{blind_id}: #{method} hidden native routing" if result['routing_uses_native_information_hidden_from_model'] == true
    next if method == 'cascade'

    work_path = File.join(root, 'work', blind_id, "#{method}.json")
    response_path = File.join(root, 'results', 'responses', model, 'indexed_v6', blind_id, "#{method}.json")
    errors << "#{blind_id}: #{method} work hash" unless File.file?(work_path) && Digest::SHA256.file(work_path).hexdigest == result['source_work_sha256']
    errors << "#{blind_id}: #{method} evidence scope" unless result['evidence_scope'] == 'PUBLIC_CANDIDATE_INDEX'
    if File.file?(response_path)
      errors << "#{blind_id}: #{method} response hash" unless Digest::SHA256.file(response_path).hexdigest == result['source_response_sha256']
    elsif result['failure_class'] != 'MISSING_RESPONSE'
      errors << "#{blind_id}: #{method} missing response provenance"
    end
    if result['operational_status'] == 'OK'
      errors << "#{blind_id}: #{method} incomplete usage" unless result.dig('provider', 'usage').is_a?(Hash) && %w[prompt_tokens completion_tokens total_tokens].all? { |key| result.dig('provider', 'usage', key).is_a?(Integer) && result.dig('provider', 'usage', key) >= 0 }
      if method == 'direct'
        errors << "#{blind_id}: direct raw decision masked" unless result.dig('candidate', 'vt_label') == result['decision']
      elsif result['proof_valid']
        errors << "#{blind_id}: invalid local proof sealed" unless %w[C V].include?(result['decision']) && result['revalidation_status'] == 'SEALED' && result.dig('candidate', 'coverage') == 'complete' && result.dig('candidate', 'uncertainties') == [] && result.dig('independent_result', 'label') == result['decision'] && result['public_proof_eligible'] == true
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
  errors << "#{blind_id}: cascade reference use" unless cascade['routing_uses_gold_or_reference'] == false
  %w[direct local cascade].each do |method|
    result = results[method]
    usage = result.dig('provider', 'usage')
    usage_complete = usage.is_a?(Hash) && %w[prompt_tokens completion_tokens total_tokens].all? { |key| usage[key].is_a?(Integer) && usage[key] >= 0 }
    rows << {
      'blind_package_id' => blind_id, 'instance_id' => record['instance_id'], 'pool_id' => record['pool_id'],
      'inclusion_weight' => record['inclusion_weight'], 'model' => model, 'method' => method, 'repeat' => 1,
      'decision' => result['decision'], 'operational_status' => result['operational_status'],
      'proof_valid' => result['proof_valid'], 'unsupported_definitive' => result['unsupported_definitive'],
      'public_oracle_valid' => result['public_oracle_valid'], 'public_proof_eligible' => result['public_proof_eligible'],
      'evidence_scope' => result['evidence_scope'] || 'PUBLIC_CANDIDATE_INDEX',
      'revalidation_status' => result['revalidation_status'], 'proof_rejection_reason' => result['proof_rejection_reason'],
      'cascade_path' => result['cascade_path'], 'provider_usage' => usage, 'usage_complete' => usage_complete,
      'endpoint_reported_cost' => result.dig('provider', 'endpoint_reported_cost'), 'latency_ms' => result.dig('provider', 'execution_time_ms'),
      'source_evaluation_sha256' => Digest::SHA256.file(File.join(eval_dir, "#{method}.json")).hexdigest
    }
  end
end
raise errors.join("\n") unless errors.empty?
raise 'candidate row count mismatch before baseline' unless rows.length == 144

direct_rows = rows.select { |row| row['method'] == 'direct' }
direct_definitive = direct_rows.count { |row| %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' }
cascade_definitive = rows.count { |row| row['method'] == 'cascade' && %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' }
baseline_status = cascade_definitive > direct_definitive ? 'INFEASIBLE_CASCADE_EXCEEDS_DIRECT' : 'FEASIBLE'
baseline_rows = []
if baseline_status == 'FEASIBLE'
  keep_ids = direct_rows.select { |row| %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' }.sort_by do |row|
    Digest::SHA256.hexdigest("indexed-v6|#{row['blind_package_id']}")
  end.take(cascade_definitive).map { |row| row['blind_package_id'] }
  baseline_rows = direct_rows.map do |row|
    abstain = %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' && !keep_ids.include?(row['blind_package_id'])
    row.merge({
      'method' => 'direct_coverage_matched_abstention', 'decision' => abstain ? 'INSUFFICIENT' : row['decision'],
      'baseline_abstained' => abstain, 'baseline_rule' => 'sha256(indexed-v6|blind_package_id)',
      'baseline_uses_reference' => false
    })
  end
  raise 'coverage baseline count mismatch' unless baseline_rows.count { |row| %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' } == cascade_definitive
  rows.concat(baseline_rows)
end
raise 'candidate row count mismatch' unless rows.length == (baseline_status == 'FEASIBLE' ? 192 : 144)
ndjson = rows.map { |row| JSON.generate(row) + "\n" }.join
rows_path = File.join(root, 'results', "candidate_rows_v6_#{model}.jsonl")
raise 'candidate rows already exist' if File.exist?(rows_path)
File.write(rows_path, ndjson)
freeze = {
  'schema_version' => 'indexed_local_proof_candidate_freeze_v6', 'model' => model,
  'protocol_revision' => 'v6.1-pre-execution-public-evidence-repair',
  'status' => 'CANDIDATES_FROZEN_REFERENCE_JOIN_AUTHORIZED', 'candidate_rows_sha256' => Digest::SHA256.hexdigest(ndjson),
  'candidate_row_count' => rows.length, 'package_count' => manifest['records'].length,
  'methods' => %w[direct local cascade] + (baseline_status == 'FEASIBLE' ? %w[direct_coverage_matched_abstention] : []),
  'repeat' => 1, 'grid_completion_sha256' => Digest::SHA256.file(completion_path).hexdigest,
  'input_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'reference_sample_sha256' => JSON.parse(File.binread(File.join(root, 'protocol', 'input_freeze_v6.json')))['sample_sha256'],
  'public_proof_eligible_packages' => manifest['records'].count { |row| row['public_proof_eligible'] },
  'native_information_hidden_from_model_used_for_routing' => false,
  'implementation_sha256' => Digest::SHA256.file(__FILE__).hexdigest,
  'coverage_matched_baseline' => {
    'status' => baseline_status, 'rule' => 'sha256(indexed-v6|blind_package_id)',
    'cascade_definitive_count' => cascade_definitive,
    'baseline_definitive_count' => baseline_rows.count { |row| %w[C V].include?(row['decision']) && row['operational_status'] == 'OK' },
    'uses_reference' => false
  },
  'decision_counts' => rows.group_by { |row| [row['method'], row['decision']] }.map { |key, values| { 'method' => key[0], 'decision' => key[1], 'count' => values.length } },
  'cascade_paths' => rows.select { |row| row['method'] == 'cascade' }.group_by { |row| row['cascade_path'] }.transform_values(&:length),
  'reference_labels_read' => false, 'official_results_read' => false, 'routing_uses_gold_or_reference' => false,
  'production_external_validity' => 'open', 'global_checker_soundness' => 'open', 'icml_ready' => false
}
freeze_path = File.join(root, 'results', "candidate_freeze_v6_#{model}.json")
raise 'candidate freeze already exists' if File.exist?(freeze_path)
write_json(freeze_path, freeze)
puts JSON.generate({ status: freeze['status'], packages: 48, rows: rows.length, baseline: baseline_status, candidate_rows_sha256: freeze['candidate_rows_sha256'] })
