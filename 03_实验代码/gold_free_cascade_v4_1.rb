require "json"
require_relative "gold_free_cascade_v4"
require_relative "local_proof_normalizer_v4_1"

module GoldFreeCascadeV4_1
  extend GoldFreeCascadeV4

  module_function

  def local_candidate(package, spec_record)
    family = package.dig("characteristics", "constraint_family")
    visible = package.dig("input", "visible_evidence")
    unless spec_record && spec_record["spec"].is_a?(Hash)
      return unresolved("extraction_failure", ["missing_or_invalid_local_spec"])
    end
    spec = spec_record["spec"]
    errors = LocalProofNormalizerV4_1.validation_errors(visible, spec, family)
    if errors.any? { |error| error.include?("EvidenceOracleV3::InvalidProofError") }
      return invalid_proof(errors)
    end
    return unresolved("extraction_failure", errors) unless errors.empty?
    normalized = LocalProofNormalizerV4_1.normalize(visible, spec, family)
    canonical = SchemaTransforms.decode_package(package)
    normalized["events"] = normalized.delete("run_log")["events"] if normalized["run_log"]
    canonical["events"] = canonical.delete("run_log")["events"] if canonical["run_log"]
    unless LocalProofNormalizerV4_1.semantic_equal?(normalized, canonical)
      return unresolved("schema_mapping_error", ["local_candidate_is_not_grounded_in_visible_input"])
    end
    result = EvidenceOracleV4.audit_result(family, normalized)
    if spec_record.key?("proof")
      certificate_errors = LocalProofNormalizerV4_1.proof_validation_errors(normalized, family, spec_record["proof"])
      return invalid_proof(certificate_errors) unless certificate_errors.empty?
    end
    candidate_from_proof(result)
  rescue EvidenceOracleV3::InvalidProofError => error
    invalid_proof(["#{error.class}: #{error.message}"])
  rescue StandardError => error
    unresolved("extraction_failure", ["#{error.class}: #{error.message}"])
  end

  def evaluate(package, spec_record)
    public_package = package.reject { |key, _value| key == "gold" }
    local = local_candidate(public_package, spec_record)
    schema = schema_candidate(public_package)
    if local["proof_valid"] && GoldFreeCascadeV4::DEFINITIVE.include?(local["decision"])
      cascade = local.merge("cascade_path" => "local_proof_v4_1")
    elsif schema["proof_valid"] && GoldFreeCascadeV4::DEFINITIVE.include?(schema["decision"])
      cascade = schema.merge("cascade_path" => "full_schema_v4_1")
    elsif schema["operational_status"] == "INVALID_PROOF"
      cascade = schema.merge("cascade_path" => "full_schema_invalid_proof_v4_1")
    elsif schema["operational_status"] != "schema_mapping_error"
      cascade = schema.merge("cascade_path" => "full_schema_unresolved_v4_1")
    elsif local["operational_status"] == "INVALID_PROOF"
      cascade = local.merge("cascade_path" => "local_invalid_proof_v4_1")
    elsif local["operational_status"] == "UNRESOLVED"
      cascade = local.merge("cascade_path" => "local_proof_unresolved_v4_1")
    else
      cascade = unresolved("extraction_failure", ["no_input_only_proof_path"])
      cascade["cascade_path"] = "abstain_unverified_v4_1"
    end
    {
      "local_proof_v4" => local,
      "full_schema_v4" => schema,
      "gold_free_cascade_v4" => cascade
    }
  end
end
