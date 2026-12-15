-- One row per landed Previous Runs API response. Payload kept as raw JSON.
{{ bronze_envelope(source('landing', 'previous_runs')) }}
