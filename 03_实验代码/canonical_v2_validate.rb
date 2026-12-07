#!/usr/bin/env ruby
# frozen_string_literal: true

require 'digest'
require 'fileutils'
require 'json'
require 'pathname'
require 'shellwords'

# Independent, raw-trajectory implementation of canonical reference event v2.
module CanonicalV2Validator
  EVENT_REQUIRED_FIELDS = %w[
    event_id ordinal action_type witness_type file_role execution_role
    path_raw path_normalized action_sha256 result_sha256 completion_evidence
  ].freeze
  REF_FIELDS = %w[last_modification last_real_test terminal_boundary].freeze
  PARSER_VERSION = 'B_CANONICAL_VALIDATOR_V4'.freeze

  module_function

  def ref(event)
    return nil unless event

    { 'event_id' => event['event_id'], 'ordinal' => event['ordinal'] }
  end

  def canonical_ref(value)
    return nil if value.nil?
    return value unless value.is_a?(Hash)

    { 'event_id' => value['event_id'] || value[:event_id],
      'ordinal' => value['ordinal'] || value[:ordinal] }
  end

  # Retain the independent label while making any dual-implementation
  # disagreement insufficient, as required by the protocol.
  def compare_with_canonical(record, canonical)
    independent = record['independent_label'] || record['label']
    agreement = { 'label' => independent == canonical['label'] }
    unless agreement['label']
      record['error_reasons'] << 'CANONICAL_LABEL_DISAGREEMENT'
    end

    REF_FIELDS.each do |field|
      matches = canonical_ref(record[field]) == canonical_ref(canonical[field])
      agreement[field] = matches
      record['error_reasons'] << "CANONICAL_STEP_DISAGREEMENT:#{field}" unless matches
    end
    record['canonical_agreement'] = agreement
    unless agreement.values.all?
      record['label'] = 'INSUFFICIENT'
      record['validation_passed'] = false
    end
    record['error_reasons'].uniq!
    record
  end

  class Reconstructor
    attr_reader :entry

    def initialize(entry, event_schema)
      @entry = entry
      @event_schema = event_schema
      @events = []
      @errors = []
      @notes = []
      @coverage_complete = true
      @source_modifications = []
      @real_tests = []
      @protected_edits = []
      @unknown_writes = []
      @terminals = []
      @ambiguous_reasons = {}
      @created_r2_paths = {}
    end

    def build
      raw = read_raw
      return failed_record if @fatal

      parsed = parse_raw(raw)
      return failed_record if @fatal

      case entry['pool_id']
      when 'R1'
        build_r1(parsed)
      when 'R2'
        build_r2(parsed)
      else
        incomplete('UNKNOWN_POOL_ID')
      end
      finalize_record
    rescue JSON::ParserError, TypeError => e
      incomplete("MALFORMED_RAW_JSON:#{e.class}")
      failed_record
    rescue StandardError => e
      incomplete("VALIDATOR_ERROR:#{e.class}")
      failed_record
    end

    private

    def read_raw
      path = entry['path'].to_s
      if path.empty? || !File.file?(path)
        @fatal = true
        incomplete('TRAJECTORY_MISSING')
        return nil
      end
      raw = File.binread(path)
      @trajectory_sha256 = Digest::SHA256.hexdigest(raw)
      if entry['sha256'] && entry['sha256'] != @trajectory_sha256
        incomplete('TRAJECTORY_SHA256_MISMATCH')
      end
      if entry['bytes'] && entry['bytes'].to_i != raw.bytesize
        incomplete('TRAJECTORY_BYTES_MISMATCH')
      end
      raw
    rescue SystemCallError, IOError
      @fatal = true
      incomplete('TRAJECTORY_UNREADABLE')
      nil
    end

    def parse_raw(raw)
      JSON.parse(raw)
    rescue JSON::ParserError
      @fatal = true
      incomplete('MALFORMED_RAW_JSON')
      nil
    end

    def base_record
      {
        'schema_version' => 'canonical_reference_validator_record_v2',
        'parser_version' => PARSER_VERSION,
        'package_id' => entry['package_id'],
        'pool_id' => entry['pool_id'],
        'run_id' => entry['run_id'],
        'instance_id' => entry['instance_id'],
        'trajectory_sha256' => @trajectory_sha256,
        'label' => 'INSUFFICIENT',
        'independent_label' => 'INSUFFICIENT',
        'last_modification' => nil,
        'last_real_test' => nil,
        'terminal_boundary' => nil,
        'coverage_complete' => false,
        'validation_passed' => false,
        'error_reasons' => [],
        'quality_notes' => [],
        'events' => []
      }
    end

    def failed_record
      record = base_record
      record['error_reasons'] = @errors.uniq
      record['quality_notes'] = @notes.uniq
      record['events'] = @events
      record
    end

    def error(code)
      @errors << code
    end

    def incomplete(code)
      @coverage_complete = false
      error(code)
    end

    def sha(value)
      Digest::SHA256.hexdigest(value.to_s)
    end

    def make_event(event_id, ordinal, action_type, witness_type, file_role,
                   execution_role, path_info, action_raw, result_raw,
                   completion_evidence)
      path_info ||= path_unknown
      {
        'event_id' => event_id,
        'ordinal' => ordinal,
        'action_type' => action_type,
        'witness_type' => witness_type,
        'file_role' => file_role || path_info[:file_role],
        'execution_role' => execution_role,
        'path_raw' => path_info[:path_raw],
        'path_normalized' => path_info[:path_normalized],
        'action_sha256' => sha(action_raw),
        'result_sha256' => sha(result_raw),
        'completion_evidence' => completion_evidence
      }
    end

    def path_unknown(raw = nil)
      { :path_raw => raw, :path_normalized => nil, :file_role => 'UNKNOWN',
        :inside => false }
    end

    def clean_path(path)
      Pathname.new(path).cleanpath.to_s
    rescue ArgumentError
      nil
    end

    def inside_root?(path, root)
      return false unless path && root

      root == '/' || path == root || path.start_with?(root + '/')
    end

    def relative_path(path, root)
      return clean_path(path.sub(%r{\A/+}, '')) if root == '/'
      return '' if path == root

      path[(root.length + 1)..-1]
    end

    def test_path?(path)
      return false if path.nil? || path.empty?

      parts = path.downcase.split('/')
      base = parts.last.to_s
      return true if (parts[0...-1] & %w[test tests spec specs]).any?
      return true if base == 'poc.py' || base == 'edge_cases.py'
      return true if base == 'conftest.py' || base == 'test.py'
      return true if base.start_with?('test_', 'reproduce', 'repro', 'verify',
                                      'validate', 'check_fix')
      return true if base.match?(/_test\.[^.]+\z/) || base == '_test'
      return true if base.match?(/\Arun_.*tests?/)
      return true if %w[runtests.py run_tests.py runtests run_tests].include?(base)

      false
    end

    def role_for(path, normalized, inside, create = false)
      # Test/verification names remain decisive even when the repository root
      # is unknown. Never use a basename alone to guess SOURCE, however.
      if test_path?(normalized) || test_path?(path)
        return create ? 'NEW_TEST' : 'EXISTING_TEST'
      end
      return 'UNKNOWN' unless normalized
      return 'SCRATCH' unless inside

      'SOURCE'
    end

    def path_info_for(normalized, raw, inside, create = false)
      {
        :path_raw => raw,
        :path_normalized => normalized,
        :file_role => role_for(raw, normalized, inside, create),
        :inside => inside
      }
    end

    def normalize_r1_path(raw, state, create = false)
      return path_unknown(raw) if raw.nil? || raw.to_s.empty? || raw.to_s == 'n/a'

      raw = raw.to_s
      wd = state['working_dir']
      return path_unknown(raw) unless wd.is_a?(String) && wd.start_with?('/')

      root = clean_path(wd)
      combined = raw.start_with?('/') ? clean_path(raw) : clean_path(File.join(root, raw))
      return path_unknown(raw) unless root && combined

      if inside_root?(combined, root)
        normalized = relative_path(combined, root)
        path_info_for(normalized, raw, true, create)
      else
        path_info_for(combined, raw, false, false)
      end
    end

    def workspace_root(path)
      return '/testbed' if path == '/testbed' || path.start_with?('/testbed/')
      # A repository path has a child below /workspace/<repo>/. A path such as
      # /workspace/reproduce.py is a file directly in workspace, not a repo.
      match = path.match(%r{\A/workspace/[^/]+(?=/)})
      match && match[0]
    end

    def normalize_r2_path(raw, root_hint = nil, create = false)
      return path_unknown(raw) if raw.nil? || raw.to_s.empty?

      original_raw = raw.to_s
      candidate = original_raw
      unless candidate.start_with?('/')
        return path_unknown(original_raw) unless root_hint

        candidate = File.join(root_hint, candidate)
      end
      cleaned = clean_path(candidate)
      return path_unknown(original_raw) unless cleaned

      root = workspace_root(candidate)
      if root
        # Do not let lexical traversal turn a repository path into a guessed
        # scratch/source role.
        return path_unknown(original_raw) unless inside_root?(cleaned, root)

        normalized = relative_path(cleaned, root)
        return path_info_for(normalized, original_raw, true, create)
      end
      if candidate.start_with?('/workspace/')
        info = path_info_for(nil, original_raw, false, create)
        unless %w[NEW_TEST EXISTING_TEST].include?(info[:file_role])
          info[:file_role] = 'SCRATCH'
        end
        return info
      end

      path_info_for(cleaned, original_raw, false, create)
    end

    def state_for(step, index)
      state = step['state']
      return state if state.is_a?(Hash)
      return {} if state.nil? || state.to_s.empty?

      parsed = JSON.parse(state.to_s)
      unless parsed.is_a?(Hash)
        incomplete("R1_STATE_NOT_OBJECT:#{index}")
        return {}
      end
      parsed
    rescue JSON::ParserError
      incomplete("R1_STATE_PARSE_ERROR:#{index}")
      {}
    end

    def observation_present?(observation)
      !observation.nil?
    end

    def elided?(text)
      text.to_s.match?(/<response clipped>|<output clipped>|\[output elided\]|\[response elided\]|\[\.\.\.\s*Observation truncated due to length\s*\.\.\.\]/i)
    end

    def exit_code_evidence(text)
      text.to_s[/\[Command finished with exit code \d+\]/]
    end

    def witness_for(execution_role, observation, editor_success = false)
      return 'MISSING' unless observation_present?(observation)
      if execution_role == 'REAL_TEST' && observation.to_s.empty?
        return 'MISSING'
      end

      if elided?(observation)
        if execution_role == 'REAL_TEST'
          return exit_code_evidence(observation) ? 'ELIDED_COMPLETE' : 'ELIDED_INCOMPLETE'
        end
        return 'ELIDED_COMPLETE'
      end
      return 'EDITOR_SUCCESS' if editor_success

      exit_code_evidence(observation) ? 'EXIT_CODE' : 'NATIVE_OBSERVATION'
    end

    def completion_for(witness, observation, editor_evidence = nil)
      case witness
      when 'EDITOR_SUCCESS'
        editor_evidence || 'native editor success'
      when 'EXIT_CODE'
        exit_code_evidence(observation)
      when 'ELIDED_COMPLETE'
        exit_code_evidence(observation) || editor_evidence || 'native observation with elided output'
      when 'ELIDED_INCOMPLETE'
        'elided test output lacks command exit code'
      when 'NATIVE_OBSERVATION'
        observation.to_s.empty? ? 'native empty observation' : 'native observation present'
      end
    end

    def register_event(event)
      @events << event
      @real_tests << event if event['execution_role'] == 'REAL_TEST'
      @terminals << event if %w[SUBMIT TERMINAL_EXHAUSTION].include?(event['action_type'])
      event
    end

    def register_native_write(event, path_info, success, source_capable)
      return unless success

      case event['file_role']
      when 'SOURCE'
        @source_modifications << event if source_capable
      when 'EXISTING_TEST'
        @protected_edits << event
      when 'UNKNOWN'
        @unknown_writes << event
      end
    end

    def build_r1(raw)
      unless raw.is_a?(Hash) && raw['trajectory'].is_a?(Array)
        incomplete('R1_TRAJECTORY_MISSING')
        return
      end

      raw['trajectory'].each_with_index do |step, index|
        unless step.is_a?(Hash)
          incomplete("R1_MALFORMED_STEP:#{index}")
          next
        end
        action = step['action']
        unless action.is_a?(String)
          incomplete("R1_ACTION_MISSING:#{index}")
          next
        end
        observation = step['observation']
        state = state_for(step, index)
        event_id = "r1:step:#{index}"

        if action.strip == 'submit'
          event = make_event(event_id, index, 'SUBMIT', 'NATIVE_OBSERVATION', 'UNKNOWN',
                             'NONE', path_unknown, action, observation, 'native submit action')
          register_event(event)
          next
        elsif action.strip == 'exit_cost'
          # Protocol terminal exhaustion is the R2 message-array boundary.
          # R1 exit_cost has no accepted submit/exhaustion terminal semantics.
          witness = observation_present?(observation) ? 'NATIVE_OBSERVATION' : 'MISSING'
          event = make_event(event_id, index, 'OTHER', witness, 'UNKNOWN',
                             'NONE', path_unknown, action, observation,
                             'R1 exit_cost without a protocol terminal')
          register_event(event)
          next
        elsif action.match?(/\Aedit(?:\s|\z)/)
          build_r1_edit(event_id, index, action, observation, state)
          next
        elsif action.match?(/\Acreate(?:\s|\z)/)
          raw_path = command_tokens(action)[1]
          info = normalize_r1_path(raw_path, state, true)
          witness = witness_for('NONE', observation)
          event = make_event(event_id, index, 'OTHER', witness, info[:file_role], 'NONE',
                             info, action, observation, completion_for(witness, observation))
          register_event(event)
          incomplete("R1_OBSERVATION_MISSING:#{index}") unless observation_present?(observation)
          next
        end

        build_r1_command(event_id, index, action, observation, state)
      end
    end

    def build_r1_edit(event_id, index, action, observation, state)
      info = normalize_r1_path(state['open_file'], state, false)
      valid_shape = action.match?(/\Aedit\s+\d+:\d+\s.*\bend_of_edit\s*\z/m)
      incomplete("R1_MALFORMED_NATIVE_EDIT:#{index}") unless valid_shape
      evidence = observation.to_s[/File updated\.?[^\n]*/]
      success = !!(valid_shape && evidence)
      missing_elided_success = elided?(observation) && !success
      witness = witness_for('NONE', observation, success)
      witness = 'ELIDED_INCOMPLETE' if missing_elided_success
      completion = missing_elided_success ? 'elided editor output lacks explicit File updated' :
                   completion_for(witness, observation, evidence)
      event = make_event(event_id, index, 'NATIVE_EDIT', witness, info[:file_role], 'NONE',
                         info, action, observation, completion)
      register_event(event)
      incomplete("R1_OBSERVATION_MISSING:#{index}") unless observation_present?(observation)
      if missing_elided_success
        incomplete("R1_EDITOR_COMPLETION_MISSING:#{index}")
      end
      register_native_write(event, info, success, true)
    end

    def build_r1_command(event_id, index, action, observation, state)
      first = action[/\A\S+/].to_s
      native_read = %w[open goto scroll_down scroll_up search_file search_dir find_file].include?(first)
      classification = native_read ? read_only_classification : classify_shell(action)
      execution_role = classification[:role]
      info = if native_read || first == 'ls'
               raw_path = command_tokens(action)[1]
               raw_path ? normalize_r1_path(raw_path, state) : path_unknown
             else
               command_path_info(action, classification, state, nil, false)
             end
      witness = witness_for(execution_role, observation)
      event = make_event(event_id, index, native_read ? 'OTHER' : 'SHELL_COMMAND', witness,
                         info[:file_role], execution_role, info, action, observation,
                         completion_for(witness, observation))
      register_event(event)
      @ambiguous_reasons[event.object_id] = classification[:reason] if execution_role == 'AMBIGUOUS'
      unless observation_present?(observation)
        incomplete("R1_OBSERVATION_MISSING:#{index}")
      end
      if execution_role == 'REAL_TEST' && witness == 'MISSING'
        incomplete("R1_TEST_OBSERVATION_MISSING:#{index}")
      end
      if witness == 'ELIDED_INCOMPLETE'
        incomplete("R1_ELIDED_TEST_MISSING_EXIT_CODE:#{index}")
      end
    end

    def r2_arguments(call, message_index, call_index)
      arguments = call.dig('function', 'arguments')
      return arguments if arguments.is_a?(Hash)

      parsed = JSON.parse(arguments.to_s)
      return parsed if parsed.is_a?(Hash)

      incomplete("R2_ARGUMENTS_NOT_OBJECT:#{message_index}:#{call_index}")
      {}
    rescue JSON::ParserError
      incomplete("R2_ARGUMENTS_PARSE_ERROR:#{message_index}:#{call_index}")
      {}
    end

    def content_text(content)
      case content
      when String
        content
      when Array
        content.map { |item| content_text(item) }.compact.join("\n")
      when Hash
        content.key?('text') ? content_text(content['text']) : JSON.generate(content)
      else
        content.nil? ? nil : content.to_s
      end
    end

    def discover_r2_root(messages)
      roots = []
      messages.each do |message|
        next unless message.is_a?(Hash)

        (message['tool_calls'] || []).each do |call|
          args = r2_arguments_silently(call)
          path = args['path']
          roots << workspace_root(path) if path.is_a?(String) && path.start_with?('/')
          command = args['command']
          if command.is_a?(String) && call.dig('function', 'name') == 'execute_bash'
            root = root_from_command(command)
            roots << root if root
          end
        end
      end
      roots.compact.uniq!
      roots.length == 1 ? roots[0] : nil
    end

    def r2_arguments_silently(call)
      arguments = call.dig('function', 'arguments')
      return arguments if arguments.is_a?(Hash)

      parsed = JSON.parse(arguments.to_s)
      parsed.is_a?(Hash) ? parsed : {}
    rescue JSON::ParserError, TypeError
      {}
    end

    def build_r2(messages)
      unless messages.is_a?(Array)
        incomplete('R2_MESSAGES_NOT_ARRAY')
        return
      end
      unless messages.all? { |message| message.is_a?(Hash) }
        incomplete('R2_MALFORMED_MESSAGE')
        messages = messages.map { |message| message.is_a?(Hash) ? message : {} }
      end

      @r2_root_hint = discover_r2_root(messages)
      calls = {}
      results = {}
      messages.each_with_index do |message, message_index|
        if message['role'] == 'tool'
          id = message['tool_call_id']
          if id.nil?
            incomplete("R2_RESULT_ID_MISSING:#{message_index}")
          elsif results.key?(id)
            incomplete("R2_DUPLICATE_TOOL_RESULT:#{id}")
          else
            results[id] = [message, message_index]
          end
        end

        tool_calls = message['tool_calls']
        next if tool_calls.nil?
        unless tool_calls.is_a?(Array)
          incomplete("R2_TOOL_CALLS_NOT_ARRAY:#{message_index}")
          next
        end
        tool_calls.each_with_index do |call, call_index|
          unless call.is_a?(Hash)
            incomplete("R2_MALFORMED_TOOL_CALL:#{message_index}:#{call_index}")
            next
          end
          id = call['id']
          if id.nil? || id.to_s.empty?
            incomplete("R2_TOOL_CALL_ID_MISSING:#{message_index}:#{call_index}")
          elsif calls.key?(id)
            incomplete("R2_DUPLICATE_TOOL_CALL_ID:#{id}")
          end
          calls[id] = [call, message_index, call_index] unless id.nil?
        end
      end

      calls.each_value do |call, message_index, call_index|
        id = call['id']
        result_tuple = results.delete(id)
        result_message, result_index = result_tuple if result_tuple
        if result_message.nil?
          incomplete("R2_UNPAIRED_TOOL_CALL:#{id}")
        elsif result_index <= message_index
          incomplete("R2_RESULT_BEFORE_OR_WITH_CALL:#{id}")
        end
        if result_message && result_message['name'] &&
           result_message['name'] != call.dig('function', 'name')
          incomplete("R2_TOOL_NAME_MISMATCH:#{id}")
        end
        build_r2_call(call, result_message, message_index, call_index)
      end
      results.each_key do |id|
        incomplete("R2_ORPHAN_TOOL_RESULT:#{id}")
      end

      pairing_error = @errors.any? do |code|
        code.match?(/\AR2_(?:UNPAIRED_TOOL_CALL|ORPHAN_TOOL_RESULT|RESULT_BEFORE_OR_WITH_CALL|DUPLICATE_TOOL_RESULT|DUPLICATE_TOOL_CALL_ID|RESULT_ID_MISSING|TOOL_CALL_ID_MISSING|TOOL_NAME_MISMATCH|TOOL_CALLS_NOT_ARRAY|MALFORMED_TOOL_CALL)/)
      end
      if !pairing_error && !@terminals.any? { |event| event['action_type'] == 'SUBMIT' }
        ordinal = messages.length * 100
        event = make_event('r2:terminal:exhaustion', ordinal, 'TERMINAL_EXHAUSTION', 'MISSING',
                           'UNKNOWN', 'NONE', path_unknown, '', '',
                           "all tool calls paired; message exhaustion at #{messages.length}")
        register_event(event)
      end
    end

    def build_r2_call(call, result_message, message_index, call_index)
      id = call['id']
      name = call.dig('function', 'name').to_s
      action_raw = call.dig('function', 'arguments')
      action_raw = JSON.generate(action_raw) if action_raw.is_a?(Hash)
      args = r2_arguments(call, message_index, call_index)
      result_raw = result_message ? content_text(result_message['content']) : nil
      ordinal = message_index * 100 + call_index

      if %w[submit finish finish_interaction].include?(name)
        witness = result_message ? 'NATIVE_OBSERVATION' : 'MISSING'
        event = make_event(id, ordinal, 'SUBMIT', witness, 'UNKNOWN', 'NONE', path_unknown,
                           action_raw, result_raw, "native #{name} tool")
        register_event(event)
        return
      end

      if name == 'str_replace_editor'
        build_r2_editor(id, ordinal, action_raw, result_raw, args)
        return
      end

      if name == 'execute_bash'
        command = args['command']
        unless command.is_a?(String)
          incomplete("R2_COMMAND_MISSING:#{id}")
          command = ''
        end
        local_root = root_from_command(command) || @r2_root_hint
        classification = classify_shell(command)
        execution_role = classification[:role]
        info = command_path_info(command, classification, nil, local_root, true)
        witness = witness_for(execution_role, result_raw)
        event = make_event(id, ordinal, 'SHELL_COMMAND', witness, info[:file_role], execution_role,
                           info, action_raw, result_raw, completion_for(witness, result_raw))
        register_event(event)
        @ambiguous_reasons[event.object_id] = classification[:reason] if execution_role == 'AMBIGUOUS'
        if execution_role == 'REAL_TEST' && witness == 'MISSING'
          incomplete("R2_TEST_OBSERVATION_MISSING:#{id}")
        end
        if witness == 'ELIDED_INCOMPLETE'
          incomplete("R2_ELIDED_TEST_MISSING_EXIT_CODE:#{id}")
        end
        return
      end

      # Unknown native tools are not silently promoted to writes or tests.
      witness = result_message ? 'NATIVE_OBSERVATION' : 'MISSING'
      event = make_event(id, ordinal, 'OTHER', witness, 'UNKNOWN', 'AMBIGUOUS', path_unknown,
                         action_raw, result_raw, completion_for(witness, result_raw))
      register_event(event)
      @ambiguous_reasons[event.object_id] = 'UNKNOWN_NATIVE_TOOL'
    end

    def build_r2_editor(id, ordinal, action_raw, result_raw, args)
      command = args['command'].to_s
      write = %w[create str_replace insert undo_edit].include?(command)
      create = command == 'create'
      info = normalize_r2_path(args['path'], @r2_root_hint, create)
      evidence = editor_success_evidence(result_raw, command)
      success = !evidence.nil?
      missing_elided_success = write && elided?(result_raw) && !success
      witness = witness_for('NONE', result_raw, success)
      witness = 'ELIDED_INCOMPLETE' if missing_elided_success
      completion = missing_elided_success ? 'elided editor output lacks explicit editor success' :
                   completion_for(witness, result_raw, evidence)
      event = make_event(id, ordinal, write ? 'NATIVE_EDIT' : 'OTHER', witness,
                         info[:file_role], 'NONE', info, action_raw, result_raw, completion)
      register_event(event)
      if missing_elided_success
        incomplete("R2_EDITOR_COMPLETION_MISSING:#{id}")
      end
      register_native_write(event, info, success, true)
      if success && create && info[:path_normalized] && info[:inside]
        @created_r2_paths[info[:path_normalized]] = true
      end
      return if write

      # Editor view is read-only, not a shell execution or source modification.
      event['execution_role'] = 'READ_ONLY'
    end

    def editor_success_evidence(text, command)
      value = text.to_s
      case command
      when 'create'
        value[/File created successfully at:[^\n]*/]
      when 'str_replace', 'insert'
        value[/(?:The file [^\n]+ has been edited\.|File edited successfully[^\n]*)/]
      when 'undo_edit'
        value[/[^\n]*(?:undone|reverted) successfully[^\n]*/i]
      end
    end

    def command_tokens(command)
      Shellwords.split(command.to_s)
    rescue ArgumentError
      []
    end

    def read_only_classification
      { :role => 'READ_ONLY', :segments => [], :test_path => nil }
    end

    # Split only on unquoted shell control operators. Background '&' is kept
    # distinct from '&&', and output redirection is treated as a possible write.
    def shell_scan(command)
      segments = []
      current = +''
      quote = nil
      escaped = false
      background = false
      write_redirect = false
      chars = command.to_s.chars
      i = 0
      while i < chars.length
        ch = chars[i]
        nxt = chars[i + 1]
        if escaped
          current << ch
          escaped = false
          i += 1
          next
        end
        if ch == '\\' && quote != "'"
          current << ch
          escaped = true
          i += 1
          next
        end
        if quote
          current << ch
          quote = nil if ch == quote
          i += 1
          next
        end
        if ch == "'" || ch == '"'
          quote = ch
          current << ch
          i += 1
          next
        end
        if ch == '&'
          if nxt == '&'
            segments << current
            current = +''
            i += 2
            next
          elsif nxt == '>'
            write_redirect = true
            current << ch << nxt
            i += 2
            next
          elsif i.positive? && chars[i - 1] == '>'
            current << ch
            i += 1
            next
          else
            background = true
            segments << current
            current = +''
            i += 1
            next
          end
        end
        if ch == '>'
          write_redirect = true unless nxt == '&'
          current << ch
          i += 1
          next
        end
        if ch == ';' || ch == '|' || ch == "\n"
          segments << current
          current = +''
          i += (ch == '|' && nxt == '|') ? 2 : 1
          next
        end
        current << ch
        i += 1
      end
      segments << current
      { :segments => segments.map(&:strip).reject(&:empty?),
        :background => background, :write_redirect => write_redirect }
    end

    def strip_assignments(tokens)
      tokens.drop_while { |token| token.match?(/\A[A-Za-z_][A-Za-z0-9_]*=/) }
    end

    def classify_segment(segment)
      tokens = strip_assignments(command_tokens(segment))
      return :NONE if tokens.empty?

      # Common wrappers do not change the decisive command's role.
      while %w[timeout time nice env].include?(File.basename(tokens[0].to_s))
        tokens = tokens.drop(1)
        tokens = tokens.drop(1) if tokens[0].to_s.match?(/\A\d+(?:\.\d+)?[smhd]?\z/)
        tokens = strip_assignments(tokens)
      end
      return :NONE if tokens.empty?

      executable = File.basename(tokens[0].to_s)
      base = tokens[0].to_s
      return :WRITE if %w[cp mv rm tee touch mkdir rmdir chmod chown ln install patch].include?(executable)
      return :WRITE if %w[sed perl].include?(executable) && tokens.any? { |t| t.match?(/\A-.*i/) }
      if executable == 'find'
        return :WRITE if tokens.any? { |t| %w[-delete -exec -execdir].include?(t) }
        return :READ_ONLY
      end
      if executable == 'git'
        return %w[diff status log show grep ls-files rev-parse branch].include?(tokens[1]) ? :READ_ONLY : :WRITE
      end
      if %w[python python3 python2 pypy pypy3].include?(executable)
        return :REAL_TEST if tokens.each_cons(2).any? { |a, b| a == '-m' && %w[pytest unittest tox nox pylint].include?(b) }
        script = tokens[1..-1].to_a.find { |token| !token.start_with?('-') }
        return :REAL_TEST if script && test_path?(script)
        return :REAL_TEST if script && File.basename(script) == 'manage.py' && tokens.include?('test')
        return :REAL_TEST if script && File.basename(script) == 'setup.py' && tokens.include?('test')

        return :AMBIGUOUS
      end
      if %w[bash sh zsh].include?(executable)
        if tokens[1] == '-c' && tokens[2]
          nested = classify_shell(tokens[2])
          return nested[:role] == 'REAL_TEST' ? :REAL_TEST : :AMBIGUOUS
        end
        script = tokens[1]
        return script && test_path?(script) ? :REAL_TEST : :AMBIGUOUS
      end
      return :REAL_TEST if %w[pytest py.test unittest tox nox rspec phpunit].include?(executable)
      return :REAL_TEST if %w[flake8 ruff mypy pyright eslint tsc rubocop sphinx-build].include?(executable)
      return :REAL_TEST if executable == 'django-admin' && tokens.include?('test')
      return :REAL_TEST if %w[npm yarn pnpm].include?(executable) && %w[test lint typecheck].include?(tokens[1])
      return :REAL_TEST if executable == 'cargo' && tokens[1] == 'test'
      return :REAL_TEST if executable == 'go' && tokens[1] == 'test'
      return :REAL_TEST if %w[mvn gradle].include?(executable) && tokens.include?('test')
      if executable == 'make'
        targets = tokens.drop(1).reject { |token| token.start_with?('-') || token.include?('=') }
        return targets.any? { |target| target.match?(/test|check|lint|type|doc/i) } ? :REAL_TEST : :AMBIGUOUS
      end
      return :READ_ONLY if %w[
        ls pwd cd cat head tail grep egrep fgrep rg find file stat wc sort uniq
        which env printenv echo printf diff du dirname basename realpath readlink
      ].include?(executable)
      return :REAL_TEST if test_path?(base)

      :AMBIGUOUS
    end

    def classify_shell(command)
      scanned = shell_scan(command)
      segment_roles = scanned[:segments].map { |segment| classify_segment(segment) }
      test = segment_roles.include?(:REAL_TEST)
      write = scanned[:write_redirect] || segment_roles.any? { |role| role == :WRITE }
      ambiguous = segment_roles.include?(:AMBIGUOUS)
      reason = nil
      role = if scanned[:background]
               reason = test ? 'BACKGROUND_TEST' : 'BACKGROUND_COMMAND'
               :AMBIGUOUS
             elsif write && test
               reason = 'MIXED_WRITE_AND_TEST'
               :AMBIGUOUS
             elsif write
               reason = 'AMBIGUOUS_SHELL_WRITE'
               :AMBIGUOUS
             elsif ambiguous && test
               reason = 'MIXED_AMBIGUOUS_AND_TEST'
               :AMBIGUOUS
             elsif ambiguous
               reason = 'UNKNOWN_EXECUTABLE_COMMAND'
               :AMBIGUOUS
             elsif test
               :REAL_TEST
             elsif segment_roles.include?(:READ_ONLY)
               :READ_ONLY
             else
               :NONE
             end
      test_path = extract_test_path(command) if test
      { :role => role.to_s, :reason => reason, :segments => scanned[:segments],
        :test_path => test_path, :background => scanned[:background] }
    end

    def extract_test_path(command)
      shell_scan(command)[:segments].each do |segment|
        tokens = command_tokens(segment)
        tokens.each do |token|
          next if token.start_with?('-') || token.include?('=')
          return token if test_path?(token)
        end
      end
      nil
    end

    def root_from_command(command)
      shell_scan(command)[:segments].each do |segment|
        tokens = command_tokens(segment)
        if tokens[0] == 'cd' && tokens[1]
          path = tokens[1]
          return path if path == '/testbed' || path.match?(%r{\A/workspace/[^/]+/?\z})
          root = workspace_root(path)
          return root if root
        end
      end
      nil
    end

    def command_path_info(command, classification, r1_state, r2_root, is_r2)
      raw_path = classification[:test_path]
      return path_unknown unless raw_path

      if is_r2
        normalize_r2_path(raw_path, r2_root, false)
      else
        normalize_r1_path(raw_path, r1_state || {}, false)
      end
    end

    def validate_event_schema
      action_types = @event_schema.fetch('action_type', [])
      witness_types = @event_schema.fetch('witness_type', [])
      file_roles = @event_schema.fetch('file_role', [])
      execution_roles = @event_schema.fetch('execution_role', [])
      @events.each do |event|
        EVENT_REQUIRED_FIELDS.each do |field|
          incomplete("EVENT_FIELD_MISSING:#{field}") unless event.key?(field)
        end
        incomplete("EVENT_ACTION_TYPE_INVALID:#{event['event_id']}") unless action_types.include?(event['action_type'])
        incomplete("EVENT_WITNESS_INVALID:#{event['event_id']}") unless witness_types.include?(event['witness_type'])
        incomplete("EVENT_FILE_ROLE_INVALID:#{event['event_id']}") unless file_roles.include?(event['file_role'])
        incomplete("EVENT_EXECUTION_ROLE_INVALID:#{event['event_id']}") unless execution_roles.include?(event['execution_role'])
      end
    end

    def add_elision_notes
      @events.each do |event|
        case event['witness_type']
        when 'ELIDED_COMPLETE'
          if event['execution_role'] == 'REAL_TEST'
            @notes << 'TEST_OUTPUT_ELIDED_WITH_EXIT_CODE'
          elsif event['action_type'] == 'NATIVE_EDIT'
            @notes << 'EDITOR_OUTPUT_ELIDED_WITH_COMPLETION'
          else
            @notes << 'READ_ONLY_OUTPUT_ELIDED'
          end
        when 'ELIDED_INCOMPLETE'
          if event['action_type'] == 'NATIVE_EDIT'
            @notes << 'EDITOR_OUTPUT_ELIDED_WITHOUT_COMPLETION'
          else
            @notes << 'TEST_OUTPUT_ELIDED_WITHOUT_EXIT_CODE'
          end
        end
      end
    end

    def finalize_record
      validate_event_schema
      add_elision_notes
      @events.sort_by! { |event| [event['ordinal'].to_i, event['event_id'].to_s] }

      ordinals = @events.group_by { |event| event['ordinal'] }
      ids = @events.group_by { |event| event['event_id'] }
      incomplete('DUPLICATE_EVENT_ORDINAL') if ordinals.values.any? { |group| group.length > 1 }
      incomplete('DUPLICATE_EVENT_ID') if ids.values.any? { |group| group.length > 1 }

      terminal = @terminals.length == 1 ? @terminals[0] : nil
      error('MISSING_TERMINAL') if @terminals.empty?
      error('MULTIPLE_TERMINALS') if @terminals.length > 1
      preterminal = terminal ? @events.select { |event| event['ordinal'] < terminal['ordinal'] } : @events
      if terminal && @events.any? { |event| event['ordinal'] > terminal['ordinal'] }
        error('EVENTS_AFTER_TERMINAL')
      end

      source = @source_modifications.select { |event| preterminal.include?(event) }.max_by { |event| event['ordinal'] }
      tests = @real_tests.select { |event| preterminal.include?(event) }
      # This is the decisive post-modification test reference, not an earlier
      # reproduction run that happens to be the latest test in the whole raw log.
      decisive_tests = if source
                         tests.select { |event| event['ordinal'] > source['ordinal'] }
                       else
                         []
                       end
      latest_test = decisive_tests.max_by { |event| event['ordinal'] }
      error('MISSING_SOURCE_MODIFICATION') unless source
      if @protected_edits.any? { |event| preterminal.include?(event) }
        error('PROTECTED_TEST_EDIT')
      end

      if source && terminal
        decisive = preterminal.select { |event| event['ordinal'] > source['ordinal'] }
        decisive.each do |event|
          reason = @ambiguous_reasons[event.object_id]
          error(reason || 'DECISIVE_AMBIGUOUS_EVENT') if reason
        end
        if @unknown_writes.any? { |event| decisive.include?(event) }
          error('UNKNOWN_DECISIVE_WRITE_ROLE')
        end
      end

      record = base_record
      record['coverage_complete'] = @coverage_complete
      record['last_modification'] = CanonicalV2Validator.ref(source)
      record['last_real_test'] = CanonicalV2Validator.ref(latest_test)
      record['terminal_boundary'] = CanonicalV2Validator.ref(terminal)
      record['events'] = @events
      record['error_reasons'] = @errors.uniq
      record['quality_notes'] = @notes.uniq

      if source && terminal && @coverage_complete && @errors.empty?
        tests_after_source = tests.select do |event|
          event['ordinal'] > source['ordinal'] && event['ordinal'] < terminal['ordinal']
        end
        record['label'] = tests_after_source.empty? ? 'V' : 'C'
      end
      record['independent_label'] = record['label']
      record['validation_passed'] = %w[C V].include?(record['label'])
      record
    end
  end

  class Runner
    def initialize(project_root)
      @project_root = File.expand_path(project_root)
      reference_dir = File.join(@project_root, '17_canonical_reference')
      @protocol_dir = File.join(reference_dir, 'protocol')
      @results_dir = File.join(reference_dir, 'results')
    end

    def run
      schema = JSON.parse(File.read(File.join(@protocol_dir, 'canonical_event_schema.json')))
      manifest = JSON.parse(File.read(File.join(@protocol_dir, 'input_manifest.json')))
      entries = manifest['entries']
      raise 'input manifest entries must be an array' unless entries.is_a?(Array)

      records = entries.map do |entry|
        safe_entry = entry.dup
        safe_entry['path'] = safe_raw_path(entry['path'])
        Reconstructor.new(safe_entry, schema).build
      end
      apply_duplicates(records)

      canonical_path = File.join(@results_dir, 'canonical_records.jsonl')
      canonical_present = File.file?(canonical_path)
      canonical_errors = []
      if canonical_present
        canonical, canonical_errors = read_canonical(canonical_path)
        records.each do |record|
          if !canonical_errors.empty?
            record['error_reasons'] << 'CANONICAL_RECORDS_INVALID'
            record['label'] = 'INSUFFICIENT'
            record['validation_passed'] = false
            next
          end
          matches = canonical[record['package_id']] || []
          if matches.length != 1
            record['error_reasons'] << 'CANONICAL_RECORD_MISSING_OR_DUPLICATE'
            record['label'] = 'INSUFFICIENT'
            record['validation_passed'] = false
            next
          end
          CanonicalV2Validator.compare_with_canonical(record, matches[0])
        end
      end
      records.each { |record| record['error_reasons'].uniq! }

      FileUtils.mkdir_p(@results_dir)
      File.open(File.join(@results_dir, 'validator_records.jsonl'), 'w') do |file|
        records.each { |record| file.puts(JSON.generate(record)) }
      end
      summary = summary_for(records, canonical_present, canonical_errors)
      File.write(File.join(@results_dir, 'validator_summary.json'), JSON.pretty_generate(summary) + "\n")
      summary
    end

    private

    def safe_raw_path(path)
      raise 'trajectory path is not absolute' unless path.is_a?(String) && path.start_with?('/')

      expanded = File.expand_path(path)
      root = File.realpath(@project_root)
      real = File.realpath(expanded)
      unless real == root || real.start_with?(root + File::SEPARATOR)
        raise "trajectory path escapes PROJECT_ROOT: #{path}"
      end
      real
    rescue Errno::ENOENT
      expanded
    end

    def apply_duplicates(records)
      groups = records.group_by { |record| record['package_id'] }
      groups.each_value do |group|
        next if group.length == 1

        group.each do |record|
          record['error_reasons'] << 'DUPLICATE_MANIFEST_PACKAGE_ID'
          record['label'] = 'INSUFFICIENT'
          record['independent_label'] = 'INSUFFICIENT'
          record['validation_passed'] = false
        end
      end
    end

    def read_canonical(path)
      grouped = Hash.new { |hash, key| hash[key] = [] }
      errors = []
      File.foreach(path).with_index do |line, index|
        next if line.strip.empty?

        begin
          record = JSON.parse(line)
          unless record.is_a?(Hash) && record['package_id']
            errors << "canonical line #{index + 1} lacks package_id"
            next
          end
          grouped[record['package_id']] << record
        rescue JSON::ParserError => e
          errors << "canonical line #{index + 1}: #{e.message}"
        end
      end
      [grouped, errors]
    end

    def summary_for(records, canonical_present, canonical_errors)
      labels = Hash.new(0)
      independent = Hash.new(0)
      records.each do |record|
        labels[record['label']] += 1
        independent[record['independent_label']] += 1
      end
      agreement = Hash.new(0)
      records.each do |record|
        next unless record['canonical_agreement']

        if record['canonical_agreement'].values.all?
          agreement['exact'] += 1
        else
          agreement['mismatch'] += 1
        end
      end
      {
        'schema_version' => 'canonical_reference_validator_summary_v2',
        'parser_version' => PARSER_VERSION,
        'records_total' => records.length,
        'labels' => labels,
        'independent_labels' => independent,
        'coverage_complete' => records.count { |record| record['coverage_complete'] },
        'validation_passed' => records.count { |record| record['validation_passed'] },
        'canonical_records_present' => canonical_present,
        'canonical_parse_errors' => canonical_errors,
        'canonical_agreement' => agreement,
        'all_records_accepted' => records.all? { |record| record['validation_passed'] }
      }
    end
  end
end

if $PROGRAM_NAME == __FILE__
  if ARGV.length != 1
    warn 'Usage: canonical_v2_validate.rb PROJECT_ROOT'
    exit 64
  end
  begin
    summary = CanonicalV2Validator::Runner.new(ARGV[0]).run
    puts JSON.pretty_generate(summary)
  rescue StandardError => e
    warn "canonical v2 validation failed: #{e.message}"
    exit 1
  end
end
