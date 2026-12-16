# Workflow
```mermaid
flowchart TD
  I[Instagram simulator] --> N[Normalize and validate]
  W[Website simulator] --> N
  N --> K{Seen event ID?}
  K -->|Yes| R[Replay prior result]
  K -->|No| D[Resolve identity and CRM]
  D --> G{Policy gate}
  G -->|Opt out| O[Opted-out / block messages]
  G -->|Sensitive or injection| H[Human review]
  G -->|Normal| E[LLM fact extraction]
  E --> V{Schema valid?}
  V -->|Retry / repair| E
  V -->|Attempts exhausted| Q[Error queue / conservative fallback]
  Q --> H
  V -->|Valid| S[Deterministic scoring + reason + confidence]
  S -->|Low confidence| H
  S -->|Missing info| C[Clarify with at most 2 questions]
  C -->|No reply 48h| H
  C -->|Reply| N
  S -->|Hot| B[Simulated consultation conversation]
  B -->|Accept demo slot| M[Simulated reservation]
  S -->|Warm| F[Approved follow-up template]
  S -->|Cold| P[Park]
  B --> A[Unique outbox action]
  C --> A
  F --> A
  A -->|Delivery retry exhausted| Q
  D -->|Write retry exhausted| X[Local dead-letter]
  H --> L[Audit / activity log]
  O --> L
  P --> L
  A --> L
  M --> L
```
All scoring decisions happen in Python. An early policy gate is applied before outbound decisions; non-opt-out sensitive inputs may still be qualified for human context. No external outbound tools are exposed to the LLM.
