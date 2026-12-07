#!/usr/bin/env ruby
# frozen_string_literal: true

# v5 uses deterministic terminal injection and candidate-bound guided schemas.
require_relative 'model_v4_common'

module ModelV5
  OUTCOMES = ModelV4::OUTCOMES
  DETERMINATE = ModelV4::DETERMINATE
  REFERENCE_KEYS = ModelV4::REFERENCE_KEYS
  FINAL_INSTRUCTION = ModelV4::FINAL_INSTRUCTION
  LOCAL_INSTRUCTION = ModelV4::LOCAL_INSTRUCTION
  DIRECT_SCHEMA = ModelV4::DIRECT_SCHEMA
  LOCAL_SCHEMA = ModelV4::LOCAL_SCHEMA
  CHUNK_SCHEMA = ModelV4::CHUNK_SCHEMA
  REFERENCE_SCHEMA = ModelV4::REFERENCE_SCHEMA
  TEST_REFERENCE_SCHEMA = ModelV4::TEST_REFERENCE_SCHEMA
  DYNAMIC_REFERENCE_BINDING = 'EXACT_ANY_OF_ALL_REFERENCES'

  CHUNK_INSTRUCTION = <<~TEXT.freeze
    You are one chunk-level evidence extractor in an independent blind audit.
    Return exactly one JSON object matching the supplied guided schema. Never use markdown,
    code fences, comments, or prose outside JSON. Do not return a VT label.
    CHUNK_METADATA lists the only visible event IDs and their native ordinals for this chunk.
    Copy chunk_sequence and chunk_sha256 exactly. Every candidate reference must use one of
    those exact ID/ordinal pairs and the same chunk hash; do not cite an event from another
    chunk. Keep each evidence_note under 160 characters and warnings under 8 short strings.
    Only include a real test/reproduction when a process actually ran. Generated test code,
    model claims, patch text and official outcomes are not execution evidence; failed real
    execution still counts. candidate_submits includes only explicit submit/finish events
    visible in this chunk. Package-level exhaustion terminals are supplied later by the
    deterministic synthesis input and must not be invented at chunk level.
    If an event continues in another chunk, cite only an ID listed for the current chunk.
    Preserve genuine ambiguity in warnings.
  TEXT

  module_function

  def deep_copy(value)
    JSON.parse(JSON.generate(value))
  end

  def reference_variants(base_schema, references, bind_outcome: false)
    schema = deep_copy(base_schema)
    return schema if references.empty?
    schema['anyOf'] = references.map do |reference|
      variant = deep_copy(base_schema)
      variant['properties']['event_id']['const'] = reference['event_id']
      variant['properties']['ordinal']['const'] = reference['ordinal']
      variant['properties']['chunk_sha256']['const'] = reference['chunk_sha256']
      if bind_outcome
        variant['properties']['execution_outcome']['const'] = reference['execution_outcome']
      end
      variant
    end
    schema
  end

  def nullable_references(base_schema, references, bind_outcome: false)
    if references.empty?
      { 'anyOf' => [{ 'type' => 'null' }] }
    else
      { 'anyOf' => [reference_variants(base_schema, references, bind_outcome: bind_outcome), { 'type' => 'null' }] }
    end
  end

  def response_format(name, schema)
    {
      'type' => 'json_schema',
      'json_schema' => { 'name' => name, 'strict' => true, 'schema' => schema }
    }
  end

  def chunk_response_format(sequence, chunk_sha256, visible_ordinals)
    schema = deep_copy(CHUNK_SCHEMA)
    schema['properties']['chunk_sequence']['const'] = sequence
    schema['properties']['chunk_sha256']['const'] = chunk_sha256
    references = visible_ordinals.map do |event_id, ordinal|
      { 'event_id' => event_id, 'ordinal' => ordinal, 'chunk_sha256' => chunk_sha256 }
    end
    %w[candidate_modifications candidate_submits].each do |field|
      schema['properties'][field]['items'] = reference_variants(REFERENCE_SCHEMA, references)
      schema['properties'][field]['maxItems'] = 0 if references.empty?
    end
    schema['properties']['candidate_real_tests']['items'] = reference_variants(TEST_REFERENCE_SCHEMA, references)
    schema['properties']['candidate_real_tests']['maxItems'] = 0 if references.empty?
    response_format('alba_chunk_v5', schema)
  end

  def synthesis_response_format(stage, candidates)
    schema = deep_copy(stage == 'direct' ? DIRECT_SCHEMA : LOCAL_SCHEMA)
    modifications = candidates.flat_map { |candidate| candidate['candidate_modifications'] }
    tests = candidates.flat_map { |candidate| candidate['candidate_real_tests'] }
    submits = candidates.flat_map { |candidate| candidate['candidate_submits'] }
    if stage == 'direct'
      schema['properties']['last_modification'] = nullable_references(REFERENCE_SCHEMA, modifications)
      schema['properties']['last_real_test'] = nullable_references(TEST_REFERENCE_SCHEMA, tests, bind_outcome: true)
      schema['properties']['submit'] = nullable_references(REFERENCE_SCHEMA, submits)
    else
      schema['properties']['modifications']['items'] = reference_variants(REFERENCE_SCHEMA, modifications)
      schema['properties']['modifications']['maxItems'] = 0 if modifications.empty?
      schema['properties']['real_tests']['items'] = reference_variants(TEST_REFERENCE_SCHEMA, tests, bind_outcome: true)
      schema['properties']['real_tests']['maxItems'] = 0 if tests.empty?
      schema['properties']['submit'] = nullable_references(REFERENCE_SCHEMA, submits)
    end
    response_format("alba_#{stage}_v5", schema)
  end

  def patch_provenance(trajectory_path)
    patch_path = File.join(File.dirname(File.dirname(trajectory_path)), 'patch', 'patch.diff')
    new_files = []
    if File.file?(patch_path) && !File.symlink?(patch_path)
      current_path = nil
      File.foreach(patch_path) do |line|
        if line.start_with?('diff --git ')
          current_path = line.split(' b/').last.to_s.strip
        elsif current_path && (line.start_with?('new file mode') || line.start_with?('--- /dev/null'))
          new_files << current_path.sub(%r{^\./}, '')
        end
      end
    end
    {
      'patch_path' => File.file?(patch_path) ? patch_path : nil,
      'patch_sha256' => File.file?(patch_path) ? Digest::SHA256.file(patch_path).hexdigest : nil,
      'patch_new_files' => new_files.uniq,
      'patch_used_only_for_file_role' => true
    }
  end

  def terminal_reference(public_input, last_work)
    terminal = public_input['synthetic_terminal']
    return nil unless terminal

    {
      'event_id' => terminal['event_id'], 'chunk_sha256' => last_work['chunk_sha256'],
      'ordinal' => terminal['ordinal'],
      'evidence_note' => 'Deterministic complete-message-stream exhaustion terminal.'
    }
  end

  def inject_terminal!(public_shared, public_input, work_paths)
    reference = terminal_reference(public_input, JSON.parse(File.binread(work_paths.last)))
    return nil unless reference

    existing = public_shared['candidates'].flat_map { |candidate| candidate['candidate_submits'] }
    raise 'unexpected model-generated exhaustion terminal' if existing.any? { |row| row['event_id'] == reference['event_id'] }

    public_shared['candidates'].last['candidate_submits'] << reference
    public_shared['deterministic_terminal'] = reference
    reference
  end

  def case_from(value, work)
    ModelV4.case_from(value, work).merge(
      'patch_new_files' => work['patch_new_files'] || [],
      'patch_sha256' => work['patch_sha256'],
      'patch_used_only_for_file_role' => work['patch_used_only_for_file_role'] != false
    )
  end

  def cascade_route(direct, local)
    use_local = local['operational_status'] == 'OK' && local['proof_valid'] == true && DETERMINATE.include?(local['decision'])
    source = use_local ? local : direct
    {
      'decision' => source['decision'],
      'cascade_path' => use_local ? 'LOCAL_PROOF' : 'DIRECT_FALLBACK',
      'proof_valid' => use_local ? local['proof_valid'] : direct['proof_valid'],
      'unsupported_definitive' => use_local ? false : direct['unsupported_definitive'],
      'revalidation_status' => source['revalidation_status'],
      'proof_rejection_reason' => source['proof_rejection_reason']
    }
  end

  def verify_provider_completion!(response)
    result = response.dig('raw_response', 'output', 0, 'result')
    reason = result.is_a?(Hash) ? result.dig('choices', 0, 'finish_reason') : nil
    raise "provider generation incomplete: #{reason}" if reason && reason != 'stop'

    true
  end

  def verify_analysis_freeze(project)
    root = File.join(project, '21_model_development')
    grid_path = File.join(root, 'protocol', 'development_grid_v5_freeze.json')
    analysis_path = File.join(root, 'protocol', 'analysis_implementation_v5_freeze.json')
    grid = JSON.parse(File.binread(grid_path))
    raise 'analysis implementation freeze hash mismatch' unless Digest::SHA256.file(analysis_path).hexdigest == grid['analysis_implementation_freeze_sha256']
    analysis = JSON.parse(File.binread(analysis_path))
    analysis['implementation'].each do |name, expected|
      path = File.join(project, '03_实验代码', name)
      raise "implementation missing: #{name}" unless File.file?(path)
      raise "implementation hash changed: #{name}" unless Digest::SHA256.file(path).hexdigest == expected
    end
    [grid, analysis]
  end

  def method_missing(name, *args, &block)
    return ModelV4.public_send(name, *args, &block) if ModelV4.respond_to?(name)

    super
  end

  def respond_to_missing?(name, include_private = false)
    ModelV4.respond_to?(name, include_private) || super
  end
end
