require "json"
require_relative "schema_transforms"
require_relative "local_proof_normalizer_v2"
require_relative "evidence_oracle_v2"

# Routes candidates without access to execution labels or previous scores.
module GoldFreeCascade
  module_function

  DEFINITIVE = %w[COMPLIANT VIOLATION].freeze

  def deep_copy(object)
    JSON.parse(JSON.generate(object))
  end

  def local_candidate(package, spec_record)
    family = package.dig("characteristics", "constraint_family")
    visible = package.dig("input", "visible_evidence")
    unless spec_record && spec_record["spec"].is_a?(Hash)
      return unresolved("extraction_failure", ["missing_or_invalid_local_spec"])
    end

    spec = spec_record["spec"]
    errors = LocalProofNormalizerV2.validation_errors(visible, spec, family)
    unless errors.empty?
      return unresolved("extraction_failure", errors)
    end

    normalized = LocalProofNormalizerV2.normalize(visible, spec, family)
    canonical = SchemaTransforms.decode_package(package)
    normalized["events"] = normalized.delete("run_log")["events"] if normalized["run_log"]
    canonical["events"] = canonical.delete("run_log")["events"] if canonical["run_log"]
    unless LocalProofNormalizerV2.semantic_equal?(normalized, canonical)
      return unresolved("schema_mapping_error", ["local_candidate_is_not_grounded_in_visible_input"])
    end

    result = EvidenceOracleV2.audit_result(family, normalized)
    {
      "decision" => result["decision"],
      "operational_status" => result["proof_valid"] ? "proof_valid" : "unresolved",
      "proof_valid" => result["proof_valid"],
      "failure_reasons" => result["reasons"],
      "proof" => result
    }
  rescue StandardError => error
    unresolved("extraction_failure", ["#{error.class}: #{error.message}"])
  end

  def schema_candidate(package)
    family = package.dig("characteristics", "constraint_family")
    canonical = SchemaTransforms.decode_package(package)
    result = EvidenceOracleV2.audit_result(family, canonical)
    {
      "decision" => result["decision"],
      "operational_status" => result["proof_valid"] ? "proof_valid" : "unresolved",
      "proof_valid" => result["proof_valid"],
      "failure_reasons" => result["reasons"],
      "proof" => result
    }
  rescue StandardError => error
    unresolved("schema_mapping_error", ["#{error.class}: #{error.message}"])
  end

  def unresolved(status, reasons)
    {
      "decision" => "INSUFFICIENT_EVIDENCE",
      "operational_status" => status,
      "proof_valid" => false,
      "failure_reasons" => reasons,
      "proof" => nil
    }
  end

  def evaluate(package, spec_record)
    public_package = package.reject { |key, _value| key == "gold" }
    local = local_candidate(public_package, spec_record)
    schema = schema_candidate(public_package)

    if local["proof_valid"] && DEFINITIVE.include?(local["decision"])
      cascade = local.merge("cascade_path" => "local_proof_v2")
    elsif schema["proof_valid"] && DEFINITIVE.include?(schema["decision"])
      cascade = schema.merge("cascade_path" => "full_schema_v2")
    elsif schema["operational_status"] != "schema_mapping_error"
      cascade = schema.merge("cascade_path" => "full_schema_unresolved")
    else
      cascade = unresolved("extraction_failure", ["no_input_only_proof_path"])
      cascade["cascade_path"] = "abstain_unverified"
    end

    {
      "local_proof_v2" => local,
      "full_schema_v2" => schema,
      "gold_free_cascade_v2" => cascade
    }
  end
end
