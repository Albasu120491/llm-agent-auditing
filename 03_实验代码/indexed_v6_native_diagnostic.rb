#!/usr/bin/env ruby
# frozen_string_literal: true

# Post-freeze native-oracle diagnostic; never changes candidates or cascade routes.
require 'json'
require 'digest'
require_relative 'indexed_v6_common'

abort 'usage: indexed_v6_native_diagnostic.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '22_indexed_local_proof')
IndexedV6.verify_analysis_freeze(project)
freeze_path = File.join(root, 'results', "candidate_freeze_v6_#{model}.json")
freeze = JSON.parse(File.binread(freeze_path))
raise 'candidate freeze required before native diagnostic' unless freeze['status'] == 'CANDIDATES_FROZEN_REFERENCE_JOIN_AUTHORIZED'
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest_v6.json')))
rows = []
manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  %w[direct local].each do |stage|
    work = JSON.parse(File.binread(File.join(root, 'work', blind_id, "#{stage}.json")))
    evaluation_path = File.join(root, 'results', 'evaluations_v6', model, blind_id, "#{stage}.json")
    evaluation = JSON.parse(File.binread(evaluation_path))
    next unless evaluation['operational_status'] == 'OK'
    native = IndexedV6.revalidate(evaluation['candidate'], work)
    independent = native['independent_result']
    native_valid = native['revalidation_status'] == 'SEALED' && ModelV5::DETERMINATE.include?(independent['label'])
    if stage == 'local'
      native_valid &&= evaluation.dig('candidate', 'coverage') == 'complete' && evaluation.dig('candidate', 'uncertainties') == []
    end
    rows << {
      'blind_package_id' => blind_id, 'stage' => stage,
      'public_proof_valid' => evaluation['proof_valid'],
      'native_oracle_valid' => native_valid,
      'native_oracle_label' => independent['label'],
      'native_revalidation_status' => native['revalidation_status'],
      'native_rejection_reason' => native['proof_rejection_reason'],
      'hidden_information_lift_diagnostic' => native_valid && !evaluation['proof_valid'],
      'candidate_evaluation_sha256' => Digest::SHA256.file(evaluation_path).hexdigest
    }
  end
end
summary = {
  'schema_version' => 'indexed_local_proof_native_oracle_diagnostic_v6', 'model' => model,
  'status' => 'POST_FREEZE_DIAGNOSTIC_ONLY_NO_ROUTING_EFFECT',
  'candidate_freeze_sha256' => Digest::SHA256.file(freeze_path).hexdigest,
  'rows' => rows,
  'public_proof_valid' => rows.count { |row| row['public_proof_valid'] },
  'native_oracle_valid' => rows.count { |row| row['native_oracle_valid'] },
  'hidden_information_lift_diagnostic' => rows.count { |row| row['hidden_information_lift_diagnostic'] },
  'candidate_or_cascade_files_modified' => false,
  'reference_labels_read' => false, 'official_results_read' => false,
  'icml_ready' => false
}
path = File.join(root, 'results', "native_oracle_diagnostic_v6_#{model}.json")
raise 'native diagnostic already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ status: summary['status'], public_proof_valid: summary['public_proof_valid'], native_oracle_valid: summary['native_oracle_valid'], hidden_information_lift_diagnostic: summary['hidden_information_lift_diagnostic'] })
