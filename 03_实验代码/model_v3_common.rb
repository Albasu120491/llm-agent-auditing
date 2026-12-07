#!/usr/bin/env ruby
# frozen_string_literal: true

# v3 makes the top-level chunk digest an explicit required schema field.
require_relative 'model_v2_common'

module ModelV3
  OUTCOMES = ModelV2::OUTCOMES
  DETERMINATE = ModelV2::DETERMINATE
  REFERENCE_KEYS = ModelV2::REFERENCE_KEYS
  FINAL_INSTRUCTION = ModelV2::FINAL_INSTRUCTION
  LOCAL_INSTRUCTION = ModelV2::LOCAL_INSTRUCTION

  CHUNK_INSTRUCTION = <<~TEXT.freeze
    You are one chunk-level evidence extractor in an independent blind audit.
    Return exactly one compact raw JSON object. The first character must be { and the last
    character must be }. Never use markdown, code fences, comments, or prose outside JSON.
    The object has exactly six keys: chunk_sequence, chunk_sha256, candidate_modifications,
    candidate_real_tests, candidate_submits, warnings. Do not return a VT label.
    chunk_sequence and chunk_sha256 are top-level fields copied exactly from CHUNK_METADATA.
    A candidate reference has exactly event_id, chunk_sha256, ordinal, evidence_note.
    Keep each evidence_note under 160 characters and warnings under 8 short strings.
    Each candidate_real_tests item additionally has execution_outcome, one of PASSED,
    FAILED, PARTIAL, ERROR, NO_TESTS, NOT_EXECUTED, COMPLETED_NO_STANDARD_SUMMARY, UNKNOWN.
    Only include a real test/reproduction when the trajectory contains evidence that a
    process actually ran. Generated test code, a model claim, patch text, or an official
    result is not execution evidence. Failed execution still counts. Use only event IDs
    visible in this chunk. Copy every reference's chunk_sha256 from the same CHUNK_METADATA.
    If an event continues in another chunk, cite the chunk containing its event_id.
    Preserve ambiguity in warnings.
  TEXT

  module_function

  def parse_chunk_candidate(text, work)
    value = ModelV2.strict_json(text)
    expected = %w[chunk_sequence chunk_sha256 candidate_modifications candidate_real_tests candidate_submits warnings]
    raise 'wrong chunk keys' unless value.is_a?(Hash) && value.keys.sort == expected.sort
    raise 'chunk sequence mismatch' unless value['chunk_sequence'] == work['chunk_sequence']
    raise 'top-level chunk hash mismatch' unless value['chunk_sha256'] == work['chunk_sha256']
    warnings = value['warnings']
    raise 'warnings mismatch' unless warnings.is_a?(Array) && warnings.length <= 8 && warnings.all? { |item| item.is_a?(String) }

    %w[candidate_modifications candidate_real_tests candidate_submits].each do |field|
      raise "#{field} is not an array" unless value[field].is_a?(Array)
    end
    ordinals = work['event_ordinals']
    %w[candidate_modifications candidate_submits].each do |field|
      value[field].each { |reference| ModelV2.validate_chunk_reference!(reference, work, ordinals) }
    end
    value['candidate_real_tests'].each do |reference|
      ModelV2.validate_chunk_reference!(reference, work, ordinals, outcome: true)
    end
    value
  end

  def method_missing(name, *args, &block)
    return ModelV2.public_send(name, *args, &block) if ModelV2.respond_to?(name)

    super
  end

  def respond_to_missing?(name, include_private = false)
    ModelV2.respond_to?(name, include_private) || super
  end
end
