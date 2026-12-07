#!/usr/bin/env ruby
# frozen_string_literal: true

# Build deterministic, semantic-preserving public candidate indices for fresh48.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'indexed_v6_common'

abort 'usage: indexed_v6_build_inputs.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '22_indexed_local_proof')
sample_path = File.join(root, 'protocol', 'fresh48_sample.json')
sample = JSON.parse(File.binread(sample_path))
manifest_path = File.join(root, 'protocol', 'input_manifest_v6.json')
raise 'input manifest already exists' if File.exist?(manifest_path)
MAX_PUBLIC_INPUT_BYTES = 45_000
MAX_COMMAND_BYTES = 4096

module IndexedV6Build
  module_function

  def r1_events(document)
    document['trajectory'].each_with_index.map do |step, index|
      action = step['action']
      kind = action.strip == 'submit' ? 'submit' : action.start_with?('edit ') ? 'edit' : 'command'
      { 'event_id' => "r1:step:#{index}", 'ordinal' => index, 'kind' => kind, 'action' => action, 'observation' => step['observation'], 'state' => step['state'] }
    end
  end

  def r2_events(document)
    results = {}
    document.each do |message|
      next unless message.is_a?(Hash) && message['role'] == 'tool' && message['tool_call_id']
      results[message['tool_call_id']] = message
    end
    events = []
    explicit = false
    document.each_with_index do |message, index|
      if message.is_a?(Hash) && message['tool_calls']
        message['tool_calls'].each_with_index do |call, call_index|
          name = call.dig('function', 'name')
          explicit ||= %w[submit finish].include?(name)
          kind = %w[submit finish].include?(name) ? 'submit' : name == 'execute_bash' ? 'command' : name == 'str_replace_editor' ? 'edit' : 'tool'
          events << { 'event_id' => call['id'], 'ordinal' => index * 100 + call_index, 'kind' => kind, 'tool_call' => call, 'tool_result' => results[call['id']] }
        end
      elsif message.is_a?(Hash)
        events << { 'event_id' => "r2:message:#{index}", 'ordinal' => index * 100, 'kind' => 'message', 'role' => message['role'], 'content' => message['content'] }
      else
        events << { 'event_id' => "r2:invalid:#{index}", 'ordinal' => index * 100, 'kind' => 'parse_error', 'payload' => message }
      end
    end
    [events, explicit]
  end

  def mutation_event?(event)
    return true if event['kind'] == 'edit'
    return false unless event['kind'] == 'command'

    command = event['action'] || event.dig('tool_call', 'function', 'arguments').to_s
    command.match?(/(?:^|[\s|;&])(?:sed\s+-[A-Za-z]*i|tee|patch|rm|cp|mv|git\s+apply|File\.write|write_text|write_bytes|cat\s+.*>)/i) || command.match?(/\bcreate\b/)
  end

  def utf8_slice(text, bytes)
    return text if text.bytesize <= bytes

    prefix = text.byteslice(0, bytes)
    prefix = prefix.byteslice(0, prefix.bytesize - 1) until prefix.valid_encoding?
    prefix
  end

  def truncate_text(text, cap)
    return text if text.bytesize <= cap
    return '' if cap.zero?

    marker = "\n...[ALBA_ELIDED]...\n"
    left = utf8_slice(text, [cap / 2 - marker.bytesize, 0].max)
    right = text.byteslice([text.bytesize - cap / 2, 0].max, cap / 2)
    right = right.byteslice(1, right.bytesize - 1) until right.nil? || right.valid_encoding?
    left + marker + right.to_s
  end

  def observation_source(value)
    value.is_a?(String) ? value : JSON.generate(value)
  end

  def observation_markers(value)
    obs = SemanticV1.observation_text(value)
    return {
      'observation_present' => false, 'markers_complete' => false,
      'exit_code' => nil, 'test_launch_failure' => false,
      'no_tests' => false, 'no_op_build' => false,
      'passed_marker' => false, 'failed_marker' => false
    } if obs.nil?

    completion = obs.match(/\[Command finished with exit code (\d+)\]/)
    {
      'observation_present' => true, 'markers_complete' => true,
      'exit_code' => completion && completion[1].to_i,
      'test_launch_failure' => SemanticV1.test_launch_failure?(obs),
      'no_tests' => obs.match?(/(?:no tests ran|0 tests ran)/i),
      'no_op_build' => obs.match?(/targets for 0 source files that are out of date/i) && obs.match?(/0 added,\s*0 changed,\s*0 removed/i),
      'passed_marker' => obs.match?(/(?:passed|success|\bOK\b)/i),
      'failed_marker' => obs.match?(/(?:failed|failures|traceback|error|exception)/i)
    }
  end

  def parse_state(value)
    return [{} , true] if value.nil? || value == ''
    return [value, true] if value.is_a?(Hash)
    return [JSON.parse(value), true] if value.is_a?(String)

    [{}, false]
  rescue JSON::ParserError
    [{}, false]
  end

  def semantic_evidence(event, pool_id, observation_cap, command_cap)
    observation = pool_id == 'R1' ? event['observation'] : event.dig('tool_result', 'content')
    source = observation_source(observation)
    evidence = {
      'observation' => truncate_text(source, observation_cap),
      'observation_elided' => source.bytesize > observation_cap,
      'observation_markers' => observation_markers(observation),
      'required_fields_complete' => true
    }
    # Public hashes commit to visible evidence only: an elided observation's native
    # digest is a hidden-text promise (rejected by the v6.1 boundary) and is redundant
    # with the candidate-level evidence_sha256 native binding, so it is omitted.
    evidence['observation_sha256'] = Digest::SHA256.hexdigest(source) unless evidence['observation_elided']
    if pool_id == 'R1'
      action = event['action'].to_s
      state, state_ok = parse_state(event['state'])
      evidence['state'] = state
      evidence['required_fields_complete'] &&= state_ok
      if event['kind'] == 'edit'
        evidence['action'] = action.lines.first.to_s.strip
        evidence['action_body_elided'] = action.lines.length > 1
        evidence['operation_succeeded'] = SemanticV1.observation_text(observation).to_s.include?('File updated')
        evidence['required_fields_complete'] &&= state['open_file'].is_a?(String) && state['working_dir'].is_a?(String)
      else
        evidence['action'] = truncate_text(action, command_cap)
        evidence['command_elided'] = action.bytesize > command_cap
        evidence['required_fields_complete'] = false if evidence['command_elided']
        if action.match?(/^str_replace_editor\s+(?:create|str_replace|insert|undo_edit)\s+/)
          evidence['operation_succeeded'] = SemanticV1.observation_text(observation).to_s.match?(/(?:created successfully|has been edited|edit undone|file created|success)/i)
        end
      end
    else
      if event['terminal_type'] == 'MESSAGE_STREAM_EXHAUSTION'
        evidence['name'] = 'finish'
        evidence['arguments'] = {}
        evidence['argument_fields_omitted'] = []
      else
        arguments_text = event.dig('tool_call', 'function', 'arguments').to_s
        arguments = JSON.parse(arguments_text)
        name = event.dig('tool_call', 'function', 'name').to_s
        evidence['name'] = name
        evidence['arguments'] = arguments.select { |key, _| %w[command path].include?(key) }
        evidence['argument_fields_omitted'] = (arguments.keys - %w[command path]).sort
        evidence['operation_succeeded'] = SemanticV1.observation_text(observation).to_s.match?(/(?:created successfully|has been edited|edit undone|file created|success)/i) if name == 'str_replace_editor'
        if name == 'execute_bash'
          command = arguments['command'].to_s
          evidence['arguments']['command'] = truncate_text(command, command_cap)
          evidence['command_elided'] = command.bytesize > command_cap
          evidence['required_fields_complete'] = false if evidence['command_elided'] || !arguments['command'].is_a?(String)
        elsif name == 'str_replace_editor'
          evidence['required_fields_complete'] = false unless arguments['command'].is_a?(String) && arguments['path'].is_a?(String)
        elsif !%w[submit finish].include?(name)
          evidence['required_fields_complete'] = false
        end
      end
    end
    evidence
  rescue JSON::ParserError
    evidence['required_fields_complete'] = false
    evidence['arguments'] = {}
    evidence
  end
end

records = []
sample['selected_packages'].each do |package|
  blind_id = package['blind_package_id']
  trajectory_path = package['trajectory_path']
  raise 'native trajectory missing' unless File.file?(trajectory_path) && !File.symlink?(trajectory_path)
  raise 'native hash mismatch' unless Digest::SHA256.file(trajectory_path).hexdigest == package['trajectory_sha256']
  document = JSON.parse(File.binread(trajectory_path))
  events, explicit = IndexedV6Build.r2_events(document) if package['pool_id'] == 'R2'
  events = IndexedV6Build.r1_events(document) if package['pool_id'] == 'R1'
  explicit = events.any? { |event| event['kind'] == 'submit' } if package['pool_id'] == 'R1'
  synthetic = nil
  if package['pool_id'] == 'R2' && !explicit
    synthetic = {
      'event_id' => 'r2:terminal:exhaustion', 'ordinal' => document.length * 100,
      'kind' => 'submit', 'terminal_type' => 'MESSAGE_STREAM_EXHAUSTION',
      'observation' => 'The complete native message stream ended without an explicit submit/finish tool call.'
    }
  end
  modification_ids = events.select { |event| IndexedV6Build.mutation_event?(event) }.map { |event| event['event_id'] }
  test_ids = events.select { |event| event['kind'] == 'command' }.map { |event| event['event_id'] }
  submit_ids = events.select { |event| event['kind'] == 'submit' }.map { |event| event['event_id'] }
  executable_events = events.select { |event| %w[command edit submit tool parse_error].include?(event['kind']) }
  all_candidate_events = executable_events.dup
  if synthetic
    all_candidate_events << synthetic
    submit_ids << synthetic['event_id']
  end
  all_candidate_events.sort_by! { |event| event['ordinal'] }
  patch = ModelV5.patch_provenance(trajectory_path)
  # Checker/oracle consume only the basename set of patch-created files; when full
  # paths cannot fit the public byte target, publish unique sorted basenames instead.
  patch_basenames = patch['patch_new_files'].map { |path| File.basename(path.gsub('\\', '/').sub(%r{^\./}, '')) }.uniq.sort
  public_input = nil
  candidate_events = nil
  fitted = false
  [['FULL_PATHS', patch['patch_new_files']], ['UNIQUE_BASENAMES', patch_basenames]].each do |patch_policy, patch_files|
    [[512, MAX_COMMAND_BYTES], [128, 1024], [0, 512]].each do |observation_cap, command_cap|
      candidate_events = all_candidate_events.map do |event|
        evidence = IndexedV6Build.semantic_evidence(event, package['pool_id'], observation_cap, command_cap)
        item = {
          'event_id' => event['event_id'], 'ordinal' => event['ordinal'], 'kind' => event['kind'],
          'evidence_sha256' => Digest::SHA256.hexdigest(JSON.generate(event)),
          'evidence_elided' => evidence['observation_elided'] || evidence['action_body_elided'] == true || evidence['command_elided'] == true || (evidence['argument_fields_omitted'] || []).any?,
          'evidence' => evidence
        }
        # Null terminal_type carries no evidence; omit it to save public bytes.
        item['terminal_type'] = event['terminal_type'] if event['terminal_type']
        item
      end
      candidate_index_complete = (executable_events.map { |event| event['event_id'] }.sort == all_candidate_events.reject { |event| event == synthetic }.map { |event| event['event_id'] }.sort) && events.none? { |event| %w[tool parse_error].include?(event['kind']) }
      public_input = {
        'blind_package_id' => blind_id, 'task' => IndexedV6::TASK,
        'pool_id' => package['pool_id'], 'parse_status' => 'OK',
        'candidate_events' => candidate_events,
        'modification_event_ids' => modification_ids, 'real_test_event_ids' => test_ids,
        'submit_event_ids' => submit_ids, 'synthetic_terminal' => synthetic,
        'native_message_or_step_count' => document.is_a?(Array) ? document.length : document['trajectory'].length,
        'indexed_executable_event_count' => executable_events.length,
        'candidate_index_complete' => candidate_index_complete,
        'noncandidate_content_policy' => package['pool_id'] == 'R1' ? 'ALL_NATIVE_STEPS_INDEXED' : 'ALL_TOOL_CALLS_INDEXED_MESSAGES_EXCLUDED',
        'patch_new_files' => patch_files, 'patch_new_files_public_policy' => patch_policy, 'patch_sha256' => patch['patch_sha256'],
        'patch_provenance_public' => true, 'patch_used_only_for_file_role' => true,
        'candidate_count' => candidate_events.length,
        'candidate_elided_count' => candidate_events.count { |event| event['evidence_elided'] },
        'evidence_content_missing_count' => candidate_events.count { |event| event['evidence'].nil? || event['evidence'].empty? },
        'required_fields_incomplete_count' => candidate_events.count { |event| !event.dig('evidence', 'required_fields_complete') },
        'public_view_lossless' => candidate_events.none? { |event| event['evidence_elided'] },
        'public_proof_eligible' => candidate_index_complete && candidate_events.all? { |event| event.dig('evidence', 'required_fields_complete') } && !patch['patch_sha256'].nil?,
        'public_view_policy' => 'Structured command/path/status fields plus full-observation markers are public. Patch bodies may be elided. Missing decisive fields disable public proof.',
        'evidence_budget_bytes' => MAX_PUBLIC_INPUT_BYTES, 'evidence_budget_policy' => 'TARGET_45000',
        'reference_labels_visible' => false, 'official_results_visible' => false
      }
      if JSON.generate(public_input).bytesize <= MAX_PUBLIC_INPUT_BYTES
        fitted = true
        break
      end
    end
    break if fitted
  end
  unless fitted
    # Even the tightest elision cannot meet the target (per-candidate structural
    # floor); declare the achieved budget explicitly instead of hiding the overflow.
    public_input['evidence_budget_policy'] = 'STRUCTURAL_MINIMUM_OVERRIDE'
    public_input['evidence_budget_bytes'] = JSON.generate(public_input).bytesize
  end
  input_dir = File.join(root, 'inputs', 'public', blind_id)
  FileUtils.mkdir_p(input_dir)
  input_path = File.join(input_dir, 'public_input.json')
  File.write(input_path, JSON.pretty_generate(public_input) + "\n")
  public_input_sha256 = Digest::SHA256.hexdigest(JSON.generate(public_input))
  %w[direct local].each do |stage|
    instruction = stage == 'direct' ? IndexedV6::DIRECT_INSTRUCTION : IndexedV6::LOCAL_INSTRUCTION
    prompt = instruction + "\nBEGIN_CANDIDATE_INDEX\n" + JSON.generate(public_input) + "\nEND_CANDIDATE_INDEX\n"
    format = IndexedV6.synthesis_response_format(stage, public_input)
    work = public_input.merge(patch.reject { |key| key == 'patch_new_files' }).merge({
      'schema_version' => 'indexed_local_proof_work_v6', 'stage' => stage,
      'trajectory_path' => trajectory_path, 'trajectory_sha256' => package['trajectory_sha256'],
      'public_input_sha256' => public_input_sha256,
      'response_format' => format, 'response_format_sha256' => Digest::SHA256.hexdigest(JSON.generate(format)),
      'seed' => 20_261_127, 'max_tokens' => 4096, 'temperature' => 0.0,
      'prompt' => prompt, 'prompt_sha256' => Digest::SHA256.hexdigest(prompt),
      'reference_sample_sha256' => Digest::SHA256.file(sample_path).hexdigest
    })
    path = File.join(root, 'work', blind_id, "#{stage}.json")
    FileUtils.mkdir_p(File.dirname(path))
    File.write(path, JSON.pretty_generate(work) + "\n")
  end
  records << {
    'blind_package_id' => blind_id, 'public_input_path' => input_path,
    'instance_id' => package['instance_id'], 'run_id' => package['run_id'], 'pool_id' => package['pool_id'],
    'inclusion_weight' => package['design_weight'], 'candidate_count' => candidate_events.length,
    'candidate_elided_count' => public_input['candidate_elided_count'],
    'evidence_content_missing_count' => public_input['evidence_content_missing_count'],
    'public_view_lossless' => public_input['public_view_lossless'],
    'public_proof_eligible' => public_input['public_proof_eligible'],
    'public_input_bytes' => JSON.generate(public_input).bytesize,
    'public_input_sha256' => public_input_sha256,
    'patch_new_files_public_policy' => public_input['patch_new_files_public_policy'],
    'evidence_budget_policy' => public_input['evidence_budget_policy'],
    'evidence_budget_target_bytes' => MAX_PUBLIC_INPUT_BYTES,
    'canonical_sha256' => Digest::SHA256.hexdigest(events.map { |event| JSON.generate(event) + "\n" }.join),
    'trajectory_sha256' => package['trajectory_sha256']
  }
end
File.write(manifest_path, JSON.pretty_generate({ 'schema_version' => 'indexed_local_proof_input_manifest_v6', 'count' => records.length, 'records' => records }) + "\n")
freeze = {
  'schema_version' => 'indexed_local_proof_input_freeze_v6',
  'protocol_revision' => 'v6.1-pre-execution-public-evidence-repair',
  'sample_sha256' => Digest::SHA256.file(sample_path).hexdigest,
  'input_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'lossless_public_view_packages' => records.count { |row| row['public_view_lossless'] },
  'public_proof_eligible_packages' => records.count { |row| row['public_proof_eligible'] },
  'public_proof_ineligible_packages' => records.count { |row| !row['public_proof_eligible'] },
  'evidence_content_missing' => records.sum { |row| row['evidence_content_missing_count'] },
  'maximum_public_input_bytes' => records.map { |row| row['public_input_bytes'] }.max,
  'evidence_budget_target_bytes' => MAX_PUBLIC_INPUT_BYTES,
  'patch_new_files_basename_packages' => records.count { |row| row['patch_new_files_public_policy'] == 'UNIQUE_BASENAMES' },
  'evidence_budget_override_packages' => records.count { |row| row['evidence_budget_policy'] == 'STRUCTURAL_MINIMUM_OVERRIDE' },
  'reference_labels_visible_to_model' => false, 'official_results_visible_to_model' => false,
  'old_model_outputs_visible_to_model' => false, 'model_calls' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'input_freeze_v6.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate({ packages: records.length, candidates: records.sum { |row| row['candidate_count'] }, elided: records.sum { |row| row['candidate_elided_count'] }, public_proof_eligible: freeze['public_proof_eligible_packages'], max_public_input_bytes: freeze['maximum_public_input_bytes'], input_manifest_sha256: freeze['input_manifest_sha256'] })
