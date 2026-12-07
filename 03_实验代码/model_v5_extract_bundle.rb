#!/usr/bin/env ruby
# frozen_string_literal: true

# Safely extract a hash-bound result archive without links or path traversal.
require 'json'
require 'digest'
require 'fileutils'
require 'pathname'
require 'zlib'
require 'rubygems/package'

abort 'usage: model_v5_extract_bundle.rb ARCHIVE DESTINATION [EXPECTED_SHA256]' unless (2..3).cover?(ARGV.length)
archive, destination, expected = ARGV
raise 'archive missing' unless File.file?(archive)
actual = Digest::SHA256.file(archive).hexdigest
raise 'archive digest mismatch' if expected && actual != expected
raise 'destination already exists' if File.exist?(destination)
FileUtils.mkdir_p(destination)
count = 0
skipped_metadata = 0
Zlib::GzipReader.open(archive) do |gzip|
  Gem::Package::TarReader.new(gzip).each do |entry|
    name = entry.full_name
    pathname = Pathname.new(name)
    raise 'absolute archive member' if pathname.absolute? || name.start_with?('/')
    raise 'archive path traversal' if pathname.each_filename.to_a.include?('..')
    raise 'unsupported archive link/device' unless entry.file? || entry.directory?
    relative = pathname.each_filename.to_a.reject { |part| part == '.' }.join('/')
    next if relative.empty?
    if File.basename(relative).start_with?('._')
      skipped_metadata += 1
      next
    end
    target = File.join(destination, relative)
    if entry.directory?
      FileUtils.mkdir_p(target)
    else
      FileUtils.mkdir_p(File.dirname(target))
      File.binwrite(target, entry.read)
      count += 1
    end
  end
end
puts JSON.generate({ extracted_files: count, skipped_appledouble: skipped_metadata, archive_sha256: actual })
