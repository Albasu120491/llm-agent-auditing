#!/usr/bin/env ruby
# frozen_string_literal: true

# Evaluate the frozen three-package smoke without references or efficacy requirements.
require 'json'
require 'digest'
require 'fileutils'
require 'open3'
require 'rbconfig'
require_relative 'indexed_v6_common'

abort 'usage: indexed_v6_smoke_gate.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '22_indexed_local_proof')
grid, = IndexedV6.verify_analysis_freeze(project)
manifest_path = File.join(root, 'protocol', 'smoke_manifest_v6.json')
manifest = JSON.parse(File.binread(manifest_path))
raise 'smoke manifest not frozen in grid' unless Digest::SHA256.file(manifest_path).hexdigest == grid['smoke_manifest_sha256']
evaluator = File.join(__dir__, 'indexed_v6_evaluate_work.rb')
records = []
manifest['packages'].each do |package|
  blind_id = package['blind_package_id']
  %w[direct local].each do |stage|
    work_path = File.join(root, 'work', blind_id, "#{stage}.json")
    response_path = File.join(root, 'results', 'responses', model, 'indexed_v6', blind_id, "#{stage}.json")
    output_dir = File.join(root, 'results', 'smoke_evaluations_v6', model, blind_id)
    output_path = File.join(output_dir, "#{stage}.json")
    unless File.file?(output_path)
      if File.file?(response_path)
        _stdout, _stderr, _status = Open3.capture3(RbConfig.ruby, evaluator, model, stage, work_path, response_path, output_dir)
      else
        FileUtils.mkdir_p(output_dir)
        File.write(output_path, JSON.pretty_generate({ 'blind_package_id' => blind_id, 'stage' => stage, 'model' => model, 'operational_status' => 'NO_VALID_OUTPUT', 'decision' => 'NO_VALID_OUTPUT', 'proof_valid' => false, 'unsupported_definitive' => false, 'failure_class' => 'MISSING_RESPONSE', 'evidence_scope' => 'PUBLIC_CANDIDATE_INDEX' }) + "\n")
      end
    end
    result = JSON.parse(File.binread(output_path))
    records << {
      'blind_package_id' => blind_id, 'pool_id' => package['pool_id'], 'stage' => stage,
      'public_proof_eligible' => package['public_proof_eligible'],
      'operational_status' => result['operational_status'], 'decision' => result['decision'],
      'proof_valid' => result['proof_valid'], 'failure_class' => result['failure_class'],
      'failure_reason' => result['failure_reason'], 'evidence_scope' => result['evidence_scope'],
      'usage' => result.dig('provider', 'usage'), 'source_evaluation_sha256' => Digest::SHA256.file(output_path).hexdigest
    }
  end
end
errors = []
errors << 'smoke must contain R1 and R2' unless manifest['packages'].map { |row| row['pool_id'] }.uniq.sort == %w[R1 R2]
errors << 'smoke response/evaluation count mismatch' unless records.length == 6
records.each do |row|
  errors << "#{row['blind_package_id']}/#{row['stage']}: #{row['operational_status']}" unless row['operational_status'] == 'OK'
  errors << "#{row['blind_package_id']}/#{row['stage']}: hidden evidence scope" unless row['evidence_scope'] == 'PUBLIC_CANDIDATE_INDEX'
  usage = row['usage']
  errors << "#{row['blind_package_id']}/#{row['stage']}: usage" unless usage.is_a?(Hash) && %w[prompt_tokens completion_tokens total_tokens].all? { |key| usage[key].is_a?(Integer) && usage[key] >= 0 }
end
summary = {
  'schema_version' => 'indexed_local_proof_smoke_gate_v6', 'model' => model,
  'status' => errors.empty? ? 'SMOKE_PASS_DEVELOPMENT_GRID_ALLOWED' : 'SMOKE_BLOCKED_NO_GRID',
  'passed' => errors.empty?, 'planned_packages' => 3, 'planned_direct_local_calls' => 6,
  'correctness_or_local_superiority_required' => false,
  'independent_implementation_errors_allowed' => false,
  'reference_labels_read' => false, 'official_results_read' => false,
  'native_hidden_information_used_for_decision_or_routing' => false,
  'records' => records, 'errors' => errors,
  'smoke_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'formal_confirmation_authorized' => false, 'icml_ready' => false
}
path = File.join(root, 'results', "smoke_gate_v6_#{model}.json")
raise 'smoke gate already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ status: summary['status'], errors: errors, decisions: records.map { |row| [row['blind_package_id'], row['stage'], row['decision'], row['proof_valid']] } })
exit(errors.empty? ? 0 : 1)
