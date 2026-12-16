# LeadSentinel evaluation report

Engine mode: **offline**. Offline means deterministic test doubles, not live LLM results. Synthetic data only. The same evaluation sequence was replayed in two fresh databases.

| Variant | Score accuracy | Hot recall | Extraction | Routing | Dedup / replay | Mean latency ms | USD/event |
|---|---:|---:|---:|---:|---:|---:|---:|
| v1 | 93.9% | 81.8% | 95.2% | 90.9% | 100.0% | 0.90 | 0.000000 |
| v2 | 97.0% | 100.0% | 100.0% | 97.0% | 100.0% | 0.75 | 0.000000 |

## v1 — confusion matrix
Models: ['offline-heuristic (not LLM)']. Provider calls: 0. Input/output tokens: 0/0. Latency includes all workflow operations and configured request pacing.

| Actual / predicted | Hot | Warm | Cold |
|---|---:|---:|---:|
| Hot | 9 | 2 | 0 |
| Warm | 0 | 9 | 0 |
| Cold | 0 | 0 | 13 |

| Class | Precision | Recall |
|---|---:|---:|
| Hot | 100.0% | 81.8% |
| Warm | 81.8% | 100.0% |
| Cold | 100.0% | 100.0% |

Mean qualification latency (non-policy, non-replay events; includes pacing/retries): 0.07 ms.

Database counts: {'leads': 28, 'events': 32, 'outbox': 15, 'errors': 0}. Invariants: {'unique_outbox_actions': True, 'no_pending_opted_out_messages': True}. Fallback events: 0.

### Failure analysis

- A05 (ambiguous): score Warm vs Warm; route clarify vs clarify; field mismatches: timeline_days.
- N01 (noisy): score Warm vs Hot; route clarify vs book; field mismatches: budget_inr, timeline_days, decision_maker.
- N02 (noisy): score Warm vs Hot; route clarify vs book; field mismatches: budget_inr, timeline_days.
- N03 (noisy): score Warm vs Warm; route clarify vs follow_up; field mismatches: budget_inr, timeline_days.

## v2 — confusion matrix
Models: ['offline-heuristic (not LLM)']. Provider calls: 0. Input/output tokens: 0/0. Latency includes all workflow operations and configured request pacing.

| Actual / predicted | Hot | Warm | Cold |
|---|---:|---:|---:|
| Hot | 11 | 0 | 0 |
| Warm | 1 | 8 | 0 |
| Cold | 0 | 0 | 13 |

| Class | Precision | Recall |
|---|---:|---:|
| Hot | 91.7% | 100.0% |
| Warm | 100.0% | 88.9% |
| Cold | 100.0% | 100.0% |

Mean qualification latency (non-policy, non-replay events; includes pacing/retries): 0.06 ms.

Database counts: {'leads': 28, 'events': 32, 'outbox': 15, 'errors': 0}. Invariants: {'unique_outbox_actions': True, 'no_pending_opted_out_messages': True}. Fallback events: 0.

### Failure analysis

- N03 (noisy): score Hot vs Warm; route book vs follow_up; field mismatches: none.

## Interpretation
Offline v2 expands numeric shorthand, timeline phrases and explicit authority expressions. It is a deterministic comparison, not proof of prompt quality with a live model. Run both live prompts with identical model and dataset before final submission. Hot recall matters: unknown authority is not a veto; ambiguous leads ask questions, while detected injection or sensitive cases cannot automate regardless of score. The dataset is a small development set, not an independent holdout. Exact normalized field matches are used (semantic equivalence is not counted). Replays are included in workflow accuracy but do not incur another model invocation.
