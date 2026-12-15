-- One row per landed forecast API response. Payload kept as raw JSON.
{{ bronze_envelope(source('landing', 'forecast')) }}
