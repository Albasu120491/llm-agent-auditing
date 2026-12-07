require "json"
require "net/http"
require "uri"

class LLMClient
  def initialize(base_url:, api_key:, retries: 2)
    @base_url = base_url.sub(%r{/$}, "")
    @api_key = api_key
    @retries = retries
  end

  def chat(payload)
    attempts = 0
    started = Time.now

    loop do
      attempts += 1
      begin
        uri = URI("#{@base_url}/chat/completions")
        http = Net::HTTP.new(uri.host, uri.port)
        http.use_ssl = true
        http.open_timeout = 20
        http.read_timeout = 180
        http.write_timeout = 30 if http.respond_to?(:write_timeout=)

        request = Net::HTTP::Post.new(uri.request_uri)
        request["Authorization"] = "Bearer #{@api_key}"
        request["Content-Type"] = "application/json"
        request["Accept"] = "application/json"
        request.body = JSON.generate(payload)

        response = http.request(request)
        body = begin
          JSON.parse(response.body)
        rescue JSON::ParserError
          { "raw_body" => response.body }
        end
        status = response.code.to_i
        result = {
          "http_status" => status,
          "response" => body,
          "seconds" => (Time.now - started).round(3),
          "attempts" => attempts
        }

        if retryable?(status) && attempts <= @retries
          sleep(2 * attempts)
          next
        end
        return result
      rescue StandardError => error
        if attempts <= @retries
          sleep(2 * attempts)
          next
        end
        return {
          "http_status" => nil,
          "response" => nil,
          "error" => "#{error.class}: #{error.message}",
          "seconds" => (Time.now - started).round(3),
          "attempts" => attempts
        }
      end
    end
  end

  private

  def retryable?(status)
    status == 429 || (status && status >= 500 && status <= 599)
  end
end
