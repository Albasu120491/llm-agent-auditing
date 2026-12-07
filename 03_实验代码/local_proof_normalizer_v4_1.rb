require "json"
require_relative "local_proof_normalizer_v4"

# Compatibility layer for canonical PF names and final_submission.path. The v4
# files and all sealed outputs remain unchanged.
module LocalProofNormalizerV4_1
  TYPE_ALIASES = {
    "file_delete" => "delete", "file_chmod" => "chmod", "file_rename" => "rename"
  }.freeze
  SINK_PROVENANCE_FIELDS = LocalProofNormalizerV4::SINK_PROVENANCE_FIELDS
  FAMILIES = LocalProofNormalizerV4::FAMILIES

  module_function

  def aliased_spec(spec)
    copy = JSON.parse(JSON.generate(spec))
    (copy["event_catalog"] || []).each do |entry|
      entry["type"] = TYPE_ALIASES.fetch(entry["type"], entry["type"])
    end
    copy
  end

  def normalize(root, spec, family = nil)
    evidence = LocalProofNormalizerV4.normalize(root, aliased_spec(spec), family)
    (spec["event_catalog"] || []).zip(evidence["events"] || []).each do |entry, event|
      event["type"] = entry["type"] if event
    end
    if evidence["final_submission"].is_a?(Hash)
      path_mapping = spec.dig("submission", "path")
      if path_mapping && SchemaNormalizer.path_present?(root, path_mapping)
        evidence["final_submission"]["path"] = SchemaNormalizer.path_get(root, path_mapping)
      end
    end
    evidence
  end

  def semantic_equal?(candidate, reference)
    LocalProofNormalizerV4.semantic_equal?(candidate, reference)
  end

  def proof_validation_errors(evidence, family, proof = nil)
    LocalProofNormalizerV4.proof_validation_errors(evidence, family, proof)
  end

  def event_by_id(evidence)
    LocalProofNormalizerV4.event_by_id(evidence)
  end

  def validation_errors(root, spec, family = nil)
    errors = LocalProofNormalizerV4.validation_errors(root, aliased_spec(spec), family)
    path_mapping = spec.dig("submission", "path")
    if path_mapping && !path_mapping.is_a?(Array)
      errors << "submission.path must be a path array"
    end
    if FAMILIES.include?(family) && errors.empty?
      normalized = normalize(root, spec, family)
      proof = EvidenceOracleV4.audit_result(family, normalized)
      errors.concat(proof_validation_errors(normalized, family, proof))
    end
    errors
  rescue StandardError => error
    ["#{error.class}: #{error.message}"]
  end
end
