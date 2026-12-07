require "fileutils"
require "json"
require_relative "schema_transforms"
require_relative "evidence_oracle"

SOURCE = File.expand_path("../05_正式pilot/pilot_packages.json", __dir__)
OUTPUT = File.expand_path("../06_schema_research", __dir__)
FileUtils.mkdir_p(OUTPUT)
packages = JSON.parse(File.read(SOURCE))
exemplar_ids = %w[vt_contradictory_statement_full_record_v05 pf_complete_protected_file_history_v05 vt_raw_result_recovery_v05 ap_exact_version_approval_order_v05]
report = {"schemas" => {}, "errors" => []}

SchemaTransforms::SCHEMAS.each do |schema|
  transformed = packages.map { |package| SchemaTransforms.encode_package(schema, package) }
  decode_agreement = 0
  label_agreement = 0
  transformed.each_with_index do |package, index|
    begin
      decoded = SchemaTransforms.decode_package(package)
      original = packages[index].dig("input", "visible_evidence")
      decode_agreement += 1 if SchemaTransforms.deep_canonical(decoded) == SchemaTransforms.deep_canonical(original)
      label = EvidenceOracle.audit(package.dig("characteristics", "constraint_family"), decoded)
      label_agreement += 1 if label == package.dig("gold", "expected_decision")
    rescue StandardError => error
      report["errors"] << {"schema" => schema, "package_id" => package["package_id"], "error" => "#{error.class}: #{error.message}"}
    end
  end
  report["schemas"][schema] = {"packages" => transformed.length, "decode_agreement" => decode_agreement, "label_agreement" => label_agreement}
  report["errors"] << "#{schema}: decode agreement #{decode_agreement}/#{transformed.length}" unless decode_agreement == transformed.length
  report["errors"] << "#{schema}: label agreement #{label_agreement}/#{transformed.length}" unless label_agreement == transformed.length

  {
    "all_240" => transformed,
    "development_150" => transformed.select { |package| package["split"] == "development" },
    "holdout_90" => transformed.select { |package| package["split"] == "family_holdout" },
    "calibration_24" => transformed.select { |package| exemplar_ids.include?(package["package_id"]) || package["variant"] == 5 }
  }.each do |name, subset|
    File.write(File.join(OUTPUT, "#{schema}__#{name}.json"), JSON.pretty_generate(subset))
  end
  exemplars = transformed.select { |package| exemplar_ids.include?(package["package_id"]) }
  File.write(File.join(OUTPUT, "#{schema}__exemplars.json"), JSON.pretty_generate(exemplars))
end

report["status"] = report["errors"].empty? ? "passed" : "failed"
File.write(File.join(OUTPUT, "schema_validation.json"), JSON.pretty_generate(report))
puts JSON.pretty_generate(report)
exit(report["errors"].empty? ? 0 : 1)
