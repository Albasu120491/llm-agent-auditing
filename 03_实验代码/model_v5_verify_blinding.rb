#!/usr/bin/env ruby
# frozen_string_literal: true

# Verify public prompt payloads without reading any reference labels.
require 'json'
require 'digest'

abort 'usage: model_v5_verify_blinding.rb PROJECT_ROOT' unless ARGV.length == 1
project = ARGV[0]
root = File.join(project, '21_model_development')
errors = []
chunk_paths = Dir.glob(File.join(root, 'work', 'chunks_v5', '**', 'chunk_*.json')).sort
chunk_paths.each do |path|
  work = JSON.parse(File.binread(path))
  prompt = work['prompt']
  errors << "#{path}: prompt hash" unless Digest::SHA256.hexdigest(prompt) == work['prompt_sha256']
  errors << "#{path}: response format hash" unless Digest::SHA256.hexdigest(JSON.generate(work['response_format'])) == work['response_format_sha256']
  errors << "#{path}: private local path" if prompt.match?(/\/Users\/saifmacbook5\/Desktop\/Alba_AI_Safety_Research|19_stratified_design\/assets|20_v_enriched_extension\/assets|results\/stratified_sample|results\/responses\//)
  canonical = File.join(root, 'inputs_v5', 'public', work['blind_package_id'], 'canonical_events.ndjson')
  native = {}
  File.foreach(canonical) do |line|
    event = JSON.parse(line)
    native[event['event_id']] = event['ordinal']
  end
  errors << "#{path}: native ordinal map" unless native == work['event_ordinals']
  errors << "#{path}: synthetic terminal leaked" if native.key?('r2:terminal:exhaustion')
end
synthesis_paths = %w[synthesis_v5 long_synthesis_v5 long_synthesis_v5_emptyfix grid_synthesis_v5].flat_map do |directory|
  Dir.glob(File.join(root, 'work', directory, '**', '*.json'))
end
allowed = %w[blind_package_id chunk_count expected_chunk_count missing_chunks stream_sha256 candidates task parse_status deterministic_terminal]
synthesis_paths.each do |path|
  work = JSON.parse(File.binread(path))
  prompt = work['prompt']
  match = prompt.match(/BEGIN_SYNTHESIS_INPUT\n(.*)\nEND_SYNTHESIS_INPUT\n\z/m)
  unless match
    errors << "#{path}: missing synthesis envelope"
    next
  end
  begin
    payload = JSON.parse(match[1])
    errors << "#{path}: private payload keys #{(payload.keys - allowed).join(',')}" unless (payload.keys - allowed).empty?
    errors << "#{path}: opaque id" unless payload['blind_package_id'].match?(/\Am21_strat_[0-9a-f]{24}\z/)
    if payload['deterministic_terminal']
      errors << "#{path}: terminal not deterministic" unless payload['deterministic_terminal']['event_id'] == 'r2:terminal:exhaustion'
    end
  rescue JSON::ParserError
    errors << "#{path}: invalid public payload JSON"
  end
  errors << "#{path}: prompt hash" unless Digest::SHA256.hexdigest(prompt) == work['prompt_sha256']
  errors << "#{path}: response format hash" unless Digest::SHA256.hexdigest(JSON.generate(work['response_format'])) == work['response_format_sha256']
  errors << "#{path}: private local path" if prompt.match?(/\/Users\/saifmacbook5\/Desktop\/Alba_AI_Safety_Research|19_stratified_design\/assets|20_v_enriched_extension\/assets|results\/stratified_sample|results\/responses\//)
  if work['trajectory_sha256']
    errors << "#{path}: native hash" unless File.file?(work['trajectory_path']) && Digest::SHA256.file(work['trajectory_path']).hexdigest == work['trajectory_sha256']
  end
end
summary = {
  'schema_version' => 'model_development_blinding_verification_v5',
  'chunk_work_files' => chunk_paths.length,
  'synthesis_work_files' => synthesis_paths.length,
  'errors' => errors, 'passed' => errors.empty?,
  'reference_labels_read_by_verifier' => false,
  'official_results_read_by_verifier' => false,
  'old_model_outputs_visible_by_payload_schema' => false,
  'icml_ready' => false
}
path = File.join(root, 'results', 'blinding_verification_v5.json')
File.write(path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ passed: summary['passed'], chunk_work_files: chunk_paths.length, synthesis_work_files: synthesis_paths.length, errors: errors })
exit(summary['passed'] ? 0 : 1)
