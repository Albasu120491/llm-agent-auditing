#!/usr/bin/env ruby
# frozen_string_literal: true

source = '/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/03_实验代码/model_v5_score.rb'
destination = '/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/03_实验代码/indexed_v6_score.rb'
raise 'destination exists' if File.exist?(destination)
text = File.binread(source)
text = text.gsub('model_v5_common', 'indexed_v6_common')
text = text.gsub('ModelV5.verify_analysis_freeze', 'IndexedV6.verify_analysis_freeze')
text = text.gsub('21_model_development', '22_indexed_local_proof')
text = text.gsub('development_grid_v5_freeze', 'development_grid_v6_freeze')
text = text.gsub('20_v_enriched_extension', '22_indexed_local_proof')
text = text.gsub('stratified_sample.json', 'fresh48_sample.json')
text = text.gsub("results', 'fresh48_sample.json", "protocol', 'fresh48_sample.json")
text = text.gsub('candidate_freeze_v5_', 'candidate_freeze_v6_')
text = text.gsub('candidate_rows_v5_', 'candidate_rows_v6_')
text = text.gsub('scored_rows_v5_', 'scored_rows_v6_')
text = text.gsub('scored_summary_v5_', 'scored_summary_v6_')
text = text.gsub('model_development_', 'indexed_local_proof_')
text = text.gsub('agreement_summary.json', 'native_review_agreement_v6.json')
text = text.gsub('full_72_native_cases_individually_reviewed', 'full_48_native_cases_individually_reviewed')
text = text.gsub("review['cases'] == 72", "review['cases'] == 48")
text = text.gsub('rows.length == 288', 'rows.length == 192')
text = text.gsub('rows.length == 216', 'rows.length == 144')
text = text.gsub('72 stratified development packages, 36 C + 36 V', '48 fresh development packages, 24 C + 24 V')
text = text.gsub('20261126', '20261127')
File.write(destination, text)
puts destination
