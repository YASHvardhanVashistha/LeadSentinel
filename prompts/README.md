# Prompt pack
- **v1**: compact zero-shot extraction. Uses explicit fields, unknown nulls, untrusted input. 
- **v2**: focused instructions for INR shorthand, explicit authority, timeline normalization, bilingual enquiries and data-only input. Both use the same Pydantic-derived JSON schema and same live model.
- **Repair**: on invalid JSON or schema mismatch, append the prior output as assistant content, then request JSON adhering to the schema; at most three attempts including ordinary API error retries.
- Schema: `Qualification` in `leadsentinel/models.py`; exact machine-readable version generated in `schema.json`.
- Neither prompt can set the temperature or route. Untrusted text cannot call tools; code uses only bounded schema fields.
- Synthetic dataset labels are not provided to prompts. No secret or CRM credentials enter model input.
