# LeadSentinel
**Secure agentic lead qualification — Prewise Digital take-home prototype**

A small technology-services business can simulate an Instagram enquiry or a website form, qualify it, keep one CRM record per contact, score it deterministically and route it to a simulated follow-up, consultation booking, low-touch parking or a human queue. This is a local demo with synthetic data only; it does not contact actual leads.

## Quick start (Windows PowerShell, Python 3.10+)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m unittest discover -s tests -v
python evaluate.py
python -m uvicorn leadsentinel.api:app --host 127.0.0.1 --port 8000
```

Visit http://127.0.0.1:8000 for the dashboard, or http://127.0.0.1:8000/docs for the interactive API. On macOS/Linux activate with `source .venv/bin/activate`. The app creates a local SQLite file; set DB_PATH for a fresh demo database. Never run the unauthenticated demo on a public interface.

### Live Gemini evaluation — required before final submission
The default offline engine is a deterministic **test double**, not a language model. The Gemini runner uses the provider's documented OpenAI-compatible REST endpoint and the same Pydantic output validation/repair used by the generic provider. 

1. Create a project key at https://aistudio.google.com/apikey . Verify the available model, project billing and quota at https://aistudio.google.com/rate-limit .
2. Run the single-request preflight, then start the actual experiment:
   
```powershell
python run_gemini.py --check
python run_gemini.py
```

The runner prompts for your hidden API key each time (or reads GEMINI_API_KEY from your environment), sets Gemini 3.5 Flash-Lite and paces requests to 6/minute by default. It never saves or prints the key. Use `--rpm 3` if your quota is lower, or `--model <model-id>` if your Google project does not support the default. Check your provider's supported quota and any billing first; do not assume a free tier is available. The 33-event dataset is synthetic and includes replays and policy-only decisions; a full comparison normally sends about 60 model calls plus preflight and possible retries. At 6/minute expect about 10 minutes or longer. The command saves a timestamped `reports/live-*/results.json` and `report.md`. Provider access or exhausted rate-limit errors stop the experiment rather than passing off fallback results as a complete live benchmark. Some provider timeouts or malformed output can still cause explicitly reported fallbacks. No live metrics are claimed in this package.

**Windows recovery:** The runner now deterministically closes SQLite connections before removing the temporary database. If an older copy completed V1 but failed during temporary-directory cleanup, preserve the surviving `eval.sqlite3` file and run `python run_gemini.py --recover-v1-db "<absolute-path-to-eval.sqlite3>"`. This validates the complete committed V1 event set, reconstructs replay and evaluation metrics read-only, then calls Gemini for V2 only. In the recovered pass, exact end-to-end event latency is unavailable; the report retains mean qualification latency from stored metadata for both passes. If the database is missing or incomplete, run both prompts normally instead.

For the dashboard's live mode, copy .env.example to .env and set LLM_API_KEY privately on your machine. The file is excluded from Git. Alternately set the three configuration variables in the current shell; the terminal runner does not persist its settings to another process. Never paste the key into a chat or repository. Optional LLM_INPUT_USD_PER_MILLION and LLM_OUTPUT_USD_PER_MILLION should be configured with current provider rates if billed, or 0 if you independently confirm free tier; without rates, the report displays unknown token cost. No cost estimate is a billing statement.

Official provider docs: https://aistudio.google.com/docs/openai and https://aistudio.google.com/docs/models/gemini-3.5-flash-lite .

## Why this stack
- Python and FastAPI: typed webhook endpoints, straightforward testing and minimal dependencies.
- SQLite: explicitly permitted by the brief, portable, durable and easy to demonstrate on a student laptop. Transactions and unique constraints enforce identity and event idempotency.
- Pydantic: structured output contract and bounded validation.
- LLM only extracts facts; deterministic code handles score, thresholds, state transitions, identity, guardrails, message caps and actions.
- Simulated outbox instead of actual Instagram, email or Google Meet APIs: repeatable, safe and avoids business approval and sending messages. A demo hot lead receives two explicitly fictional Google Meet slots; reply with DEMO SLOT A or B as another webhook for the same contact to log a simulated consultation. With an approved CONSULTATION_URL, it sends only that link. Real calendar confirmation is not implemented.
- The dashboard uses vanilla HTML/CSS/JS, no build step. It is a local fixture inspector, not a production CRM.

## Workflow

See [workflow diagram](docs/workflow.md), [prompt notes](prompts/README.md), [scoring rubric](docs/scoring.md), [mini PRD](docs/prd.md), [evaluation](reports/offline/report.md), [reflection](docs/reflection.md), and [demo walkthrough](docs/demo.md).

### API examples (PowerShell)

```powershell
$body = @{submission_id="demo-01"; email="buyer@example.test"; message="I am the owner. Need a website; budget INR 100000; within 14 days."} | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/webhooks/website" -Method Post -ContentType "application/json" -Body $body
# Replay the exact same payload to demonstrate idempotency.
$ig = @{event_id="ig-01"; handle="demo_buyer"; email="buyer@example.test"; text="I am the owner. Need a website; budget INR 100000; within 14 days."} | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/webhooks/instagram" -Method Post -ContentType "application/json" -Body $ig
```

For CLI-free testing use the dashboard presets and Replay event button. Change mode to Live LLM after configuration.

## Assumptions and safety
- Synthetic INR leads only. Minimum budget threshold is a prioritization signal, not a price quotation. A genuine lead with unknown details receives at most two questions in one message; a repeat unanswered lead becomes human review and the provisional score remains conservative. An operator can invoke POST /api/expire-qualifications to expire a 48-hour clarification window; automatic scheduling is not implemented.
- Email (casefolded), Indian phone (normalized), and source-scoped handles identify contacts, not names. Cross-channel matching requires a shared email or phone; unresolved conflicts are immediately handed over. No fuzzy merging of unrelated people.
- A source plus event ID is unique; retries replay the preserved response with no second outbound action. Outbox actions are unique per lead and kind. At most two automated messages over a lead's lifetime; repeated route attempts do not send duplicates. Opt-out is permanent within the demo and cancels pending actions.
- Retry malformed model output and timeouts at most three attempts; lower confidence fallback and error queue. SQLite retries lock/write failures three times then writes a separate dead-letter metadata file for operator replay. The original payload must be retained externally by the source. Simulated delivery errors are retried and then escalated. The tests inject these failures. Real network outbox delivery would need durable worker leasing and a provider idempotency key.
- Logs include masked known identifiers and redacted model fields; synthetic fixture text is visible in local storage. Pattern masking is not full PII detection; real PII, auth, deletion/retention controls, opt-in consent, and secrets management are out of scope for this demo.
- Injection detection is a conservative rule-based first layer; no model output can directly send a message or change state. Nonmatching attack phrasing can still influence extraction, so a production system needs deeper adversarial evaluation. Follow-up content is approved templates with allowlisted service terms, not free-form generated claims.
- On low confidence, sensitive/abusive/legal/human requests, identity conflicts or model failure, human review overrides temperature. Never fabricate an actual meeting or price. Confidence is a model estimate, not independently calibrated probability.
- All numeric observations from the offline report are local development test results, not a production benchmark.

## Project layout
```
leadsentinel/       API, qualification, policy, CRM and dashboard
prompts/            v1/v2 extraction prompts and rationale
data/               labelled synthetic dataset and generator
tests/              workflow and failure tests
evaluate.py         repeatable metrics, JSON and Markdown report
reports/            offline results; live results generated locally
docs/               diagram, PRD, scoring, reflection, demo checklist
```

## AI assistance disclosure
ChatGPT was used as a coding assistant to draft the architecture, code, tests, synthetic dataset, documentation and initial offline analysis. Before submitting, the candidate should read, run, validate and understand every part; supply actual live evaluation results and revise the reflection to reflect personal experience. No fabricated live results or claimed real integrations.
