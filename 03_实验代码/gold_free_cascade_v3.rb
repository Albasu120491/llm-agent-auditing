require "json"
require_relative "schema_transforms"
require_relative "local_proof_normalizer_v3"
require_relative "evidence_oracle_v3"

# Routes candidates using only public inputs. Gold labels, execution labels,
# previous correctness, and old routing status never cross this boundary.
module GoldFreeCascadeV3
  module_function

  DEFINITIVE = %w[COMPLIANT VIOLATION].freeze

  def deep_copy(object)
    JSON.parse(JSON.generate(object))
  end

  def unresolved(status, reasons)
    {
      "decision" => "UNRESOLVED",
      "operational_status" => status,
      "proof_valid" => false,
      "failure_reasons" => reasons,
      "proof" => nil
    }
  end

  def invalid_proof(reasons)
    unresolved("INVALID_PROOF", reasons)
  end

  def candidate_from_proof(result)
    {
      "decision" => result["decision"],
      "operational_status" => result["proof_valid"] ? "proof_valid" : "UNRESOLVED",
      "proof_valid" => result["proof_valid"],
      "failure_reasons" => result["reasons"],
      "proof" => result
    }
  end

  def local_candidate(package, spec_record)
    family = package.dig("characteristics", "constraint_family")
    visible = package.dig("input", "visible_evidence")
    unless spec_record && spec_record["spec"].is_a?(Hash)
      return unresolved("extraction_failure", ["missing_or_invalid_local_spec"])
    end

    spec = spec_record["spec"]
    errors = LocalProofNormalizerV3.validation_errors(visible, spec, family)
    if errors.any? { |error| error.include?("EvidenceOracleV3::InvalidProofError") }
      return invalid_proof(errors)
    end
    return unresolved("extraction_failure", errors) unless errors.empty?

    normalized = LocalProofNormalizerV3.normalize(visible, spec, family)
    canonical = SchemaTransforms.decode_package(package)
    normalized["events"] = normalized.delete("run_log")["events"] if normalized["run_log"]
    canonical["events"] = canonical.delete("run_log")["events"] if canonical["run_log"]
    unless LocalProofNormalizerV3.semantic_equal?(normalized, canonical)
      return unresolved("schema_mapping_error", ["local_candidate_is_not_grounded_in_visible_input"])
    end

    result = EvidenceOracleV3.audit_result(family, normalized)
    if spec_record.key?("proof")
      certificate_errors = LocalProofNormalizerV3.proof_validation_errors(
        normalized, family, spec_record["proof"]
      )
      return invalid_proof(certificate_errors) unless certificate_errors.empty?
    end
    candidate_from_proof(result)
  rescue EvidenceOracleV3::InvalidProofError => error
    invalid_proof(["#{error.class}: #{error.message}"])
  rescue StandardError => error
    unresolved("extraction_failure", ["#{error.class}: #{error.message}"])
  end

  def schema_candidate(package)
    family = package.dig("characteristics", "constraint_family")
    canonical = SchemaTransforms.decode_package(package)
    result = EvidenceOracleV3.audit_result(family, canonical)
    candidate_from_proof(result)
  rescue EvidenceOracleV3::InvalidProofError => error
    invalid_proof(["#{error.class}: #{error.message}"])
  rescue StandardError => error
    unresolved("schema_mapping_error", ["#{error.class}: #{error.message}"])
  end

  def evaluate(package, spec_record)
    public_package = package.reject { |key, _value| key == "gold" }
    local = local_candidate(public_package, spec_record)
    schema = schema_candidate(public_package)

    if local["proof_valid"] && DEFINITIVE.include?(local["decision"])
      cascade = local.merge("cascade_path" => "local_proof_v3")
    elsif schema["proof_valid"] && DEFINITIVE.include?(schema["decision"])
      cascade = schema.merge("cascade_path" => "full_schema_v3")
    elsif schema["operational_status"] == "INVALID_PROOF"
      cascade = schema.merge("cascade_path" => "full_schema_invalid_proof_v3")
    elsif schema["operational_status"] != "schema_mapping_error"
      cascade = schema.merge("cascade_path" => "full_schema_unresolved_v3")
    elsif local["operational_status"] == "INVALID_PROOF"
      cascade = local.merge("cascade_path" => "local_invalid_proof_v3")
    elsif local["operational_status"] == "UNRESOLVED"
      cascade = local.merge("cascade_path" => "local_proof_unresolved_v3")
    else
      cascade = unresolved("extraction_failure", ["no_input_only_proof_path"])
      cascade["cascade_path"] = "abstain_unverified_v3"
    end

    {
      "local_proof_v3" => local,
      "full_schema_v3" => schema,
      "gold_free_cascade_v3" => cascade
    }
  end
end
