# Superseded derived summary — mixed latency semantics

The old v1 client used `latency_ms` for generation time on completed calls but for total tokenizer time on context-limited calls, and omitted `total_with_tokenization_ms` for the latter. Version 3 summed these mixed values and omitted context calls from the total-with-tokenization aggregate; this could make total time smaller than generation time.

Version 4 reports completed generation, completed tokenization overhead, context-limit tokenization, and reconstructed total client latency separately. Raw calls and all decision outcomes are unchanged.
