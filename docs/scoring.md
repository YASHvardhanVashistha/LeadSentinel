# Scoring rubric — services business
| Signal | Points | Rationale |
|---|---:|---|
| Service fit | 30 | A request for software/web/AI/security services |
| Defined need | 15 | Concrete service need, in scope |
| Budget | 20 (≥ INR 20k); 10 (positive but lower); otherwise 0 | Economic readiness, not a quoted price |
| Timeline | 15 (≤30 days); 5 (≤90 days); otherwise 0 | Near-term urgency |
| Authority | 10 for explicit decision-maker | Reduces qualification friction |
| Reachability | 10 if validated email, phone or Instagram handle | A legitimate reply route |
| **Maximum** | **100** | |

**Hot:** ≥80, in scope, positive known budget, known timeline. Unknown authority alone does not veto a good opportunity.
**Warm:** ≥35 but not Hot; often needs budget/timeline clarification.
**Cold:** <35, or explicitly out of scope regardless of points.
**Confidence:** separate from score; <0.60 → human review; model confidence is not a calibrated probability. Overrides (opt-out, sensitive, detected injection, conflicting identity) are independent of score. Missing critical information triggers one clarification message with at most two questions; if no response, retain provisional score and hand to a human on expiry.
The current offline v2 false-positive N03 highlights one drawback: a small budget plus a short tentative timeline can cross the Hot threshold despite explicitly lacking authority. Consider a negative-authority penalty or stronger evidence requirement, then validate with an untouched test set rather than tuning on the evaluation set.
