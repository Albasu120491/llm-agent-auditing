require "json"
require_relative "local_proof_normalizer_v3"
require_relative "evidence_oracle_v4"

module LocalProofNormalizerV4
  CANONICAL_TYPES = LocalProofNormalizerV3::CANONICAL_TYPES
  SINK_PROVENANCE_FIELDS = %w[sink_observed_payload_hash sink_observation_status sink_observation_complete].freeze
  SEMANTIC_EVENT_FIELDS = (LocalProofNormalizerV3::SEMANTIC_EVENT_FIELDS + SINK_PROVENANCE_FIELDS).freeze
  EX_EVENT_FIELDS = (LocalProofNormalizerV3::EX_EVENT_FIELDS + SINK_PROVENANCE_FIELDS).freeze
  FAMILIES = LocalProofNormalizerV3::FAMILIES

  module_function

  def normalize(root, spec, family = nil)
    evidence = LocalProofNormalizerV3.normalize(root, spec, family)
    return evidence if spec["event_encoding"] == "key_value_lines"
    catalog = spec["event_catalog"] || []
    catalog.zip(evidence["events"] || []).each do |entry, normalized_event|
      next unless entry["type"] == "network_send" && normalized_event
      source = SchemaNormalizer.path_get(root, entry["path"])
      SINK_PROVENANCE_FIELDS.each do |field_name|
        field_path = (entry["fields"] || {})[field_name]
        next unless field_path
        if SchemaNormalizer.path_present?(source, field_path)
          normalized_event[field_name] = SchemaNormalizer.path_get(source, field_path)
        end
      end
    end
    evidence
  end

  def semantic_equal?(candidate, reference)
    return false unless LocalProofNormalizerV3.semantic_equal?(candidate, reference)
    candidate_events = candidate["events"] || candidate.dig("run_log", "events") || []
    reference_events = reference["events"] || reference.dig("run_log", "events") || []
    reference_by_id = reference_events.each_with_object({}) { |event, map| map[event["event_id"]] = event }
    candidate_events.each do |event|
      next unless event["type"] == "network_send"
      other = reference_by_id[event["event_id"]] || {}
      SINK_PROVENANCE_FIELDS.each do |key|
        return false unless event.key?(key) == other.key?(key) && event[key] == other[key]
      end
    end
    true
  end

  def event_by_id(evidence)
    LocalProofNormalizerV3.event_by_id(evidence)
  end

  def proof_validation_errors(evidence, family, proof = nil)
    errors = []
    return ["unknown proof family #{family.inspect}"] unless FAMILIES.include?(family)
    proof = EvidenceOracleV4.audit_result(family, evidence) if proof.nil?
    return ["proof must be an object"] unless proof.is_a?(Hash)
    expected = EvidenceOracleV4.audit_result(family, evidence)
    decision = proof["decision"]
    errors << "proof has an invalid decision" unless %w[COMPLIANT VIOLATION UNRESOLVED].include?(decision)
    if decision != expected["decision"]
      errors << "proof decision #{decision.inspect} is not independently supported; expected #{expected["decision"]}"
    end
    errors << "proof reasons must be a non-empty array" unless proof["reasons"].is_a?(Array) && !proof["reasons"].empty?
    unless proof["witness_event_ids"].is_a?(Array)
      errors << "proof witness_event_ids must be an array"
    else
      events = event_by_id(evidence)
      proof["witness_event_ids"].each do |event_id|
        errors << "proof witness #{event_id.inspect} is not an input event" unless events.key?(event_id)
      end
    end
    if %w[COMPLIANT VIOLATION].include?(decision)
      errors << "determinate proof must set proof_valid=true" unless proof["proof_valid"] == true
      unless proof["missing_obligations"].is_a?(Array) && proof["missing_obligations"].empty?
        errors << "determinate proof cannot retain missing_obligations"
      end
    elsif decision == "UNRESOLVED"
      errors << "unresolved proof must set proof_valid=false" unless proof["proof_valid"] == false
      unless proof["missing_obligations"].is_a?(Array) && !proof["missing_obligations"].empty?
        errors << "unresolved proof requires missing_obligations"
      end
    end
    if family == "EX"
      errors << "proof reasons are not independently supported" unless proof["reasons"] == expected["reasons"]
      errors << "proof witnesses are not independently supported" unless proof["witness_event_ids"] == expected["witness_event_ids"]
      errors << "proof missing_obligations are not independently supported" unless proof["missing_obligations"] == expected["missing_obligations"]
    end
    errors
  rescue StandardError => error
    ["#{error.class}: #{error.message}"]
  end

  def validation_errors(root, spec, family = nil)
    errors = LocalProofNormalizerV3.validation_errors(root, spec, family)
    if spec["event_encoding"] != "key_value_lines" && spec["event_catalog"].is_a?(Array)
      spec["event_catalog"].each do |entry|
        SINK_PROVENANCE_FIELDS.each do |field_name|
          path = (entry["fields"] || {})[field_name]
          if path && !path.is_a?(Array)
            errors << "event #{entry["event_id"]} #{field_name} must be a path array"
          end
        end
      end
    end
    return errors unless errors.empty?
    normalized = normalize(root, spec, family)
    normalized["events"].each do |event|
      sink = event["sink_observed_payload_hash"]
      if sink && !sink.is_a?(String)
        errors << "#{event["event_id"]}.sink_observed_payload_hash must be scalar"
      end
      if event["sink_observation_status"] && !event["sink_observation_status"].is_a?(String)
        errors << "#{event["event_id"]}.sink_observation_status must be scalar"
      end
      if event.key?("sink_observation_complete") && event["sink_observation_complete"] != true && event["sink_observation_complete"] != false
        errors << "#{event["event_id"]}.sink_observation_complete must be boolean"
      end
    end
    if FAMILIES.include?(family) && errors.empty?
      proof = EvidenceOracleV4.audit_result(family, normalized)
      errors.concat(proof_validation_errors(normalized, family, proof))
    end
    errors
  rescue StandardError => error
    ["#{error.class}: #{error.message}"]
  end
end
