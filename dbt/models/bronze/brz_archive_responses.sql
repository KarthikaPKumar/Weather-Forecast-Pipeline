-- One row per landed archive (actuals) API response. Payload kept as raw JSON.
{{ bronze_envelope(source('landing', 'archive')) }}
