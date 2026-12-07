#!/usr/bin/env ruby
# frozen_string_literal: true

# Independently verify fresh48 public evidence, native bindings, and prompt blinding.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'indexed_v6_common'

abort 'usage: indexed_v6_verify_inputs.rb PROJECT_ROOT' unless ARGV.length == 1
project = ARGV[0]
root = File.join(project, '22_indexed_local_proof')
IndexedV6.verify_analysis_freeze(project)
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest_v6.json')))
errors = []
allowed = %w[blind_package_id task pool_id parse_status candidate_events modification_event_ids real_test_event_ids submit_event_ids synthetic_terminal native_message_or_step_count indexed_executable_event_count candidate_index_complete noncandidate_content_policy patch_new_files patch_new_files_public_policy patch_sha256 patch_provenance_public patch_used_only_for_file_role candidate_count candidate_elided_count evidence_content_missing_count required_fields_incomplete_count public_view_lossless public_proof_eligible public_view_policy evidence_budget_bytes evidence_budget_policy reference_labels_visible official_results_visible]

def observation_source(value)
  value.is_a?(String) ? value : JSON.generate(value)
end

manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  public_input = JSON.parse(File.binread(File.join(root, 'inputs', 'public', blind_id, 'public_input.json')))
  ids = public_input['candidate_events'].map { |event| event['event_id'] }
  errors << "#{blind_id}: duplicate candidate IDs" unless ids.uniq.length == ids.length
  errors << "#{blind_id}: candidate count" unless ids.length == public_input['candidate_count']
  errors << "#{blind_id}: role IDs" unless (public_input['modification_event_ids'] + public_input['real_test_event_ids'] + public_input['submit_event_ids'] - ids).empty?
  errors << "#{blind_id}: public input digest" unless Digest::SHA256.hexdigest(JSON.generate(public_input)) == record['public_input_sha256']
  errors << "#{blind_id}: public input byte budget" unless JSON.generate(public_input).bytesize <= public_input['evidence_budget_bytes']
  errors << "#{blind_id}: all-elided invalid lineage" if public_input['candidate_events'].any? { |event| event['evidence'] == { 'elided' => true } }
  errors << "#{blind_id}: missing evidence content" unless public_input['evidence_content_missing_count'] == 0
  errors << "#{blind_id}: patch visibility" unless public_input['patch_provenance_public'] == true && public_input['patch_used_only_for_file_role'] == true
  expected_eligible = public_input['candidate_index_complete'] == true && public_input['required_fields_incomplete_count'] == 0 && !public_input['patch_sha256'].nil?
  errors << "#{blind_id}: public proof eligibility mismatch" unless public_input['public_proof_eligible'] == expected_eligible
  public_input['candidate_events'].each do |event|
    errors << "#{blind_id}: bad evidence hash" unless event['evidence_sha256'].match?(/\A[0-9a-f]{64}\z/)
  end

  work_direct = JSON.parse(File.binread(File.join(root, 'work', blind_id, 'direct.json')))
  trajectory_path = work_direct['trajectory_path']
  document = JSON.parse(File.binread(trajectory_path))
  expected_events = []
  if public_input['pool_id'] == 'R1'
    document['trajectory'].each_with_index do |step, index|
      action = step['action']
      kind = action.strip == 'submit' ? 'submit' : action.start_with?('edit ') ? 'edit' : 'command'
      expected_events << {
        'event_id' => "r1:step:#{index}", 'ordinal' => index, 'kind' => kind,
        'action' => action, 'observation' => step['observation'], 'state' => step['state']
      }
    end
  else
    results = {}
    document.each do |message|
      results[message['tool_call_id']] = message if message.is_a?(Hash) && message['role'] == 'tool' && message['tool_call_id']
    end
    explicit = false
    document.each_with_index do |message, index|
      next unless message.is_a?(Hash) && message['tool_calls']
      message['tool_calls'].each_with_index do |call, call_index|
        name = call.dig('function', 'name')
        explicit ||= %w[submit finish].include?(name)
        kind = %w[submit finish].include?(name) ? 'submit' : name == 'execute_bash' ? 'command' : name == 'str_replace_editor' ? 'edit' : 'tool'
        expected_events << { 'event_id' => call['id'], 'ordinal' => index * 100 + call_index, 'kind' => kind, 'tool_call' => call, 'tool_result' => results[call['id']] }
      end
    end
    unless explicit
      expected_events << {
        'event_id' => 'r2:terminal:exhaustion', 'ordinal' => document.length * 100,
        'kind' => 'submit', 'terminal_type' => 'MESSAGE_STREAM_EXHAUSTION',
        'observation' => 'The complete native message stream ended without an explicit submit/finish tool call.'
      }
    end
  end
  expected_by_id = expected_events.to_h { |event| [event['event_id'], event] }
  errors << "#{blind_id}: native candidate coverage" unless ids.sort == expected_by_id.keys.sort
  expected_native_count = public_input['pool_id'] == 'R1' ? document['trajectory'].length : document.length
  errors << "#{blind_id}: native count" unless public_input['native_message_or_step_count'] == expected_native_count
  public_input['candidate_events'].each do |candidate|
    native = expected_by_id[candidate['event_id']]
    next unless native
    errors << "#{blind_id}: native ordinal" unless candidate['ordinal'] == native['ordinal']
    errors << "#{blind_id}: native evidence digest" unless candidate['evidence_sha256'] == Digest::SHA256.hexdigest(JSON.generate(native))
    errors << "#{blind_id}: null terminal_type key" if candidate.key?('terminal_type') && candidate['terminal_type'].nil?
    evidence = candidate['evidence']
    observation = public_input['pool_id'] == 'R1' ? native['observation'] : native.dig('tool_result', 'content')
    source = observation_source(observation)
    if evidence['observation_elided']
      errors << "#{blind_id}: hidden observation commitment present" if evidence.key?('observation_sha256')
    else
      errors << "#{blind_id}: public observation digest" unless evidence['observation_sha256'] == Digest::SHA256.hexdigest(source)
    end
    errors << "#{blind_id}: unelided observation mismatch" if !evidence['observation_elided'] && evidence['observation'] != source
    markers = evidence['observation_markers']
    obs = SemanticV1.observation_text(observation)
    completion = obs && obs.match(/\[Command finished with exit code (\d+)\]/)
    errors << "#{blind_id}: exit-code marker" unless markers && markers['exit_code'] == (completion && completion[1].to_i)
    if public_input['pool_id'] == 'R1' && candidate['kind'] != 'edit'
      errors << "#{blind_id}: full command binding" if !evidence['command_elided'] && evidence['action'] != native['action']
    elsif public_input['pool_id'] == 'R2' && evidence['name'] == 'execute_bash'
      native_arguments = JSON.parse(native.dig('tool_call', 'function', 'arguments').to_s)
      errors << "#{blind_id}: full R2 command binding" if !evidence['command_elided'] && evidence.dig('arguments', 'command') != native_arguments['command']
    end
  end
  patch = ModelV5.patch_provenance(trajectory_path)
  expected_patch_files = if public_input['patch_new_files_public_policy'] == 'UNIQUE_BASENAMES'
                           patch['patch_new_files'].map { |path| File.basename(path.gsub('\\', '/').sub(%r{^\./}, '')) }.uniq.sort
                         else
                           patch['patch_new_files']
                         end
  errors << "#{blind_id}: public patch roles" unless public_input['patch_new_files'] == expected_patch_files && public_input['patch_sha256'] == patch['patch_sha256']
  errors << "#{blind_id}: patch public policy" unless %w[FULL_PATHS UNIQUE_BASENAMES].include?(public_input['patch_new_files_public_policy'])
  errors << "#{blind_id}: evidence budget policy" unless %w[TARGET_45000 STRUCTURAL_MINIMUM_OVERRIDE].include?(public_input['evidence_budget_policy'])

  %w[direct local].each do |stage|
    work = JSON.parse(File.binread(File.join(root, 'work', blind_id, "#{stage}.json")))
    errors << "#{blind_id}: prompt hash" unless Digest::SHA256.hexdigest(work['prompt']) == work['prompt_sha256']
    errors << "#{blind_id}: response format hash" unless Digest::SHA256.hexdigest(JSON.generate(work['response_format'])) == work['response_format_sha256']
    errors << "#{blind_id}: work public digest" unless work['public_input_sha256'] == record['public_input_sha256']
    errors << "#{blind_id}: work public fields" unless work.select { |key, _| allowed.include?(key) } == public_input
    match = work['prompt'].match(/BEGIN_CANDIDATE_INDEX\n(.*)\nEND_CANDIDATE_INDEX\n\z/m)
    unless match
      errors << "#{blind_id}: missing payload"
      next
    end
    payload = JSON.parse(match[1])
    errors << "#{blind_id}: payload differs from public input" unless payload == public_input
    errors << "#{blind_id}: private payload keys" unless (payload.keys - allowed).empty?
    errors << "#{blind_id}: private path in prompt" if work['prompt'].match?(/\/Users\/saifmacbook5\/Desktop\/Alba_AI_Safety_Research|results\/fresh48_sample|stratified_sample|trajectory_path|reference_sample_sha256/)
    errors << "#{blind_id}: reference visibility" unless payload['reference_labels_visible'] == false && payload['official_results_visible'] == false
  end
end
summary = {
  'schema_version' => 'indexed_local_proof_input_verification_v6',
  'protocol_revision' => 'v6.1-pre-execution-public-evidence-repair',
  'packages' => manifest['records'].length,
  'candidates' => manifest['records'].sum { |row| row['candidate_count'] },
  'elided_candidates' => manifest['records'].sum { |row| row['candidate_elided_count'] },
  'public_proof_eligible_packages' => manifest['records'].count { |row| row['public_proof_eligible'] },
  'public_proof_ineligible_packages' => manifest['records'].count { |row| !row['public_proof_eligible'] },
  'maximum_public_input_bytes' => manifest['records'].map { |row| row['public_input_bytes'] }.max,
  'native_trajectories_read_for_integrity_only' => true,
  'errors' => errors, 'passed' => errors.empty?,
  'reference_labels_read' => false, 'official_results_read' => false,
  'icml_ready' => false
}
path = File.join(root, 'results', 'input_verification_v6.json')
FileUtils.mkdir_p(File.dirname(path))
File.write(path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ passed: summary['passed'], packages: summary['packages'], public_proof_eligible: summary['public_proof_eligible_packages'], errors: errors })
exit(summary['passed'] ? 0 : 1)
