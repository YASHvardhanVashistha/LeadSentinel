# Mini PRD — LeadSentinel
## Problem and users
A small software-services business currently receives Instagram and website enquiries manually. Its sales owner spends time copying messages, answering repetitive questions and identifying ready-to-buy customers. The operator needs a single lead view and confidence that no opted-out or sensitive lead receives an automated reply.

Primary users: sales operator (triage and human review), sales manager (pipeline and metrics), service buyer (receives relevant, restrained communication).

## Scope
1. Normalize two sample channel payloads into one record and identify matching contacts.
2. Extract need, budgets, timeline and authority with a schema-constrained LLM; unknown fields remain unknown.
3. Store qualified leads, deterministic score, reason, confidence, and history.
4. Hot → simulated consultation conversation; Warm → templated follow-up or clarification; Cold → park; sensitive, low-confidence and failed → human review.
5. Enforce opt-out, deduplication, route limits and valid state transitions in code.
6. Evidence: repeatable evaluation, audit logs, dashboard and failure queue.

Out of scope: real contact collection, live Instagram and calendar approval, production authentication, payment, pricing or autonomous contract negotiation.

## Human handoff
The operator sees lead ID, score signals and decision rationale, updates the CRM, decides whether a human should contact them and confirms any actual reservation. An ambiguous lead is kept visible instead of silently discarded. A sensitive or opted-out user is never automatically contacted.

## Success metrics (targets, not observed production performance)
- Speed-to-lead: measure p50/p95 from receipt to committed action; target p95 <10 s under expected model latency.
- Hot-lead recall: target ≥90% on independently labelled holdout before launch.
- Routing correctness: target ≥95% across normal and adversarial cases; zero unauthorized actions in challenge suite.
- Duplicate lead and message rate: zero for repeated webhook IDs and shared valid contact keys in acceptance tests.
- Handover acceptance: percentage of review cases acknowledged by human within one business day; metric requires operator adoption.
- Conversion to booked consultation: monitor with real consent-based integration later; no conversion claims from simulation.

## Risks and mitigations
Hallucinated qualification → schema, fact-only prompts and conservative confidence. Prompt injection → untrusted-input policy, automated routing outside model, adversarial tests. Duplicate/outbound retries → unique constraints and simulated delivery. Lost hot leads → priority recall and human review for uncertainty. Data misuse → synthetic data only; actual deployment requires privacy, authentication, retention and consent. Model latency/cost → instrument usage and retry budget, evaluate prompt variants on a held-out dataset before choosing one.
