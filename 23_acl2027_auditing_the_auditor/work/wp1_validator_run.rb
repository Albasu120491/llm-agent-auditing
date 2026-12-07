#!/usr/bin/env ruby
# frozen_string_literal: true
# WP1 step 3: run full semantic B_v4 validator (CanonicalV2Validator, with round-18
# fixes) on the 14 semantic-dispute packages. 0 model calls, blind to v6 outputs.
# Produces independent executable label/steps WITHOUT canonical comparison; the
# three-way adjudication (B_v4 vs reference A vs model-assisted B) is done in Python.
require 'json'
require 'digest'
require 'fileutils'
require_relative '../../03_实验代码/canonical_v2_validate'

project = File.expand_path('../..', __dir__)
d23 = File.join(project, '23_acl2027_auditing_the_auditor')
manifest = JSON.parse(File.binread(File.join(d23, 'protocol', 'wp1_case_manifest_v1.json')))

proto = File.join(d23, 'protocol', 'wp1_validator')
results = File.join(d23, 'results', 'wp1_validator')
FileUtils.mkdir_p(proto); FileUtils.mkdir_p(results)

# copy frozen canonical event schema
FileUtils.cp(File.join(project, '17_canonical_reference', 'protocol', 'canonical_event_schema.json'),
             File.join(proto, 'canonical_event_schema.json'))

entries = manifest['cases'].map do |c|
  path = c['trajectory_path']
  {
    'package_id' => c['blind_package_id'], 'blind_package_id' => c['blind_package_id'],
    'pool_id' => c['pool_id'], 'run_id' => c['run_id'], 'instance_id' => c['instance_id'],
    'repository' => c['repository'], 'path' => path,
    'sha256' => c['trajectory_sha256'], 'bytes' => File.file?(path) ? File.size(path) : nil
  }
end
File.write(File.join(proto, 'input_manifest.json'),
           JSON.pretty_generate({ 'schema_version' => 'canonical_reference_input_v2', 'entries' => entries }) + "\n")

# NO canonical_records.jsonl in results -> pure independent B_v4 derivation
File.delete(File.join(results, 'canonical_records.jsonl')) if File.exist?(File.join(results, 'canonical_records.jsonl'))

runner = CanonicalV2Validator::Runner.new(project)
runner.instance_variable_set(:@protocol_dir, proto)
runner.instance_variable_set(:@results_dir, results)
summary = runner.run
puts JSON.generate({ parser: 'B_CANONICAL_VALIDATOR_V4', records: summary['records_total'],
                     independent_labels: summary['independent_labels'],
                     coverage_complete: summary['coverage_complete'],
                     validation_passed: summary['validation_passed'], model_calls: 0 })