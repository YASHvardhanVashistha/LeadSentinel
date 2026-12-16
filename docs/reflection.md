# Reflection draft — revise after your own walkthrough
The useful engineering distinction in this prototype is between language understanding and business control. A language model extracts messy facts; a small explicit scoring rubric makes the decision understandable, and the application rather than the prompt controls responsibility for outbound actions. Transactions and event keys matter as much as the model when an enquiry arrives twice.

The offline development run exposed a trade-off: increasing tolerance for shorthand and natural-language urgency improved Hot recall but allowed one hesitant lead to look too promising. That is the sort of failure an operator should be able to inspect and override, rather than hiding it behind a confident label. Offline inference is cheap and fast but does not measure live model performance. Provider pricing, actual latency and a live v1/v2 comparison must be collected before a final evaluation claim.

For a production service, add authenticated webhook verification, consent enforcement, a persistent asynchronous outbox, real delivery idempotency, calendar free/busy integration, stronger PII handling, richer multilingual/injection holdouts, calibrated uncertainty, human disposition feedback and monitoring. Optimize for missed valuable leads while preserving zero unauthorized actions.

AI assistance: ChatGPT helped generate the initial implementation and test/documentation drafts. The candidate must run, inspect and own the final design, and replace this draft with a reflection on their own testing and decisions.
