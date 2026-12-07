#!/usr/bin/env ruby
# frozen_string_literal: true

# Verify engineering smoke gates without requiring correctness or local superiority.
require 'json'
require 'digest'
require_relative 'model_v4_common'

abort 'usage: model_v4_smoke_gate.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '21_model_development')
selection = JSON.parse(File.binread(File.join(root, 'protocol', 'smoke_packages_v4.json')))
packages = [selection['single_window']] + selection['long_multi_chunk']
errors = []
records = []
packages.each do |package|
  blind_id = package['blind_package_id']
  long = package['chunk_count'] > 1
  work_dir = if blind_id == selection['single_window']['blind_package_id']
               File.join(root, 'work', 'synthesis_v4', model, blind_id)
             else
               File.join(root, 'work', 'long_synthesis_v4', model, blind_id)
             end
  eval_dir = if blind_id == selection['single_window']['blind_package_id']
               File.join(root, 'results', 'smoke_evaluation_v4', model, blind_id)
             else
               File.join(root, 'results', 'long_smoke_evaluation_v4', model, blind_id)
             end
  chunk_dir = if blind_id == selection['single_window']['blind_package_id']
                File.join(root, 'results', 'responses', model, 'smoke_v4')
              else
                File.join(root, 'results', 'responses', model, 'long_smoke_v4', blind_id)
              end
  chunk_paths = Dir.glob(File.join(chunk_dir, 'chunk_*.json')).sort
  errors << "#{blind_id}: chunk response count" unless chunk_paths.length == package['chunk_count']
  chunk_paths.each do |path|
    response = JSON.parse(File.binread(path))
    errors << "#{blind_id}: missing chunk usage #{File.basename(path)}" unless ModelV4.provider_metrics(response)['usage']
  end
  %w[direct local cascade].each do |stage|
    path = File.join(eval_dir, "#{stage}.json")
    unless File.file?(path)
      errors << "#{blind_id}: missing #{stage} evaluation"
      next
    end
    result = JSON.parse(File.binread(path))
    if stage != 'cascade'
      errors << "#{blind_id}: #{stage} operational failure" unless result['operational_status'] == 'OK'
      errors << "#{blind_id}: #{stage} implementation unresolved" if result.dig('independent_result', 'outcome') == 'UNRESOLVED_IMPLEMENTATION'
      errors << "#{blind_id}: #{stage} missing usage" unless result.dig('provider', 'usage')
    end
  end
  if File.file?(File.join(eval_dir, 'direct.json')) && File.file?(File.join(eval_dir, 'local.json')) && File.file?(File.join(eval_dir, 'cascade.json'))
    direct = JSON.parse(File.binread(File.join(eval_dir, 'direct.json')))
    local = JSON.parse(File.binread(File.join(eval_dir, 'local.json')))
    cascade = JSON.parse(File.binread(File.join(eval_dir, 'cascade.json')))
    route = ModelV4.cascade_route(direct, local)
    errors << "#{blind_id}: cascade mismatch" unless cascade['decision'] == route['decision'] && cascade['cascade_path'] == route['cascade_path']
    errors << "#{blind_id}: cascade used reference" unless cascade['routing_uses_gold_or_reference'] == false
  end
  records << {
    'blind_package_id' => blind_id, 'pool_id' => package['pool_id'], 'chunk_count' => package['chunk_count'],
    'synthesis_work_present' => %w[direct local].all? { |stage| File.file?(File.join(work_dir, "#{stage}.json")) },
    'evaluation_present' => %w[direct local cascade].all? { |stage| File.file?(File.join(eval_dir, "#{stage}.json")) }
  }
  records.last['synthesis_work_missing'] = true unless records.last['synthesis_work_present']
  errors << "#{blind_id}: synthesis work missing" unless records.last['synthesis_work_present']
end
passed = errors.empty?
gate = {
  'schema_version' => 'model_development_smoke_gate_v4', 'model' => model,
  'status' => passed ? 'SMOKE_COMPLETE_DEVELOPMENT_GRID_AUTHORIZED' : 'SMOKE_BLOCKED',
  'passed' => passed, 'errors' => errors, 'packages' => records,
  'correctness_assessed' => false, 'local_superiority_required' => false,
  'development_grid_authorized' => passed && model == selection['primary_model'],
  'smoke_packages_sha256' => Digest::SHA256.file(File.join(root, 'protocol', 'smoke_packages_v4.json')).hexdigest,
  'production_external_validity' => 'open', 'global_checker_soundness' => 'open', 'icml_ready' => false
}
path = File.join(root, 'results', "smoke_gate_v4_#{model}.json")
File.write(path, JSON.pretty_generate(gate) + "\n")
puts JSON.generate({ model: model, passed: passed, errors: errors, development_grid_authorized: gate['development_grid_authorized'] })
exit(passed ? 0 : 1)
