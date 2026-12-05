# ResolveDesk portfolio case study

## The problem

Support agents need to route incoming tickets, find policy text, draft a useful response, and recognize when a person must take over. A plausible reply can still be wrong if its evidence is weak or its approval history is missing.

ResolveDesk is a local portfolio prototype that makes those decisions inspectable. It uses only synthetic tickets and policy text; it has no real customer data or helpdesk connection.

## Five-minute reviewer path

1. Run `python3 server.py` and open `http://127.0.0.1:8000`.
2. Select a routine billing or delivery example. Inspect the topic, urgency rationale, retrieved passage, citation, and draft.
3. Submit `Please delete my personal data from the account.` Confirm the privacy review flag and that approval is unavailable before review.
4. Record a review note, then separately approve. Inspect the audit timeline and local mock-write reference.
5. Run `make verify` and review the [evaluation limits](evaluation.md).

Every example in the bundled queue is synthetic. Do not enter real ticket text.

## Engineering decisions

- **Evidence before prose:** the draft uses an approved passage's exact `reply_fact`; when retrieval finds no support, it abstains and asks a person to confirm the next step.
- **Separate decisions:** specialist review and approval are distinct transitions with independent audit events.
- **Retry and conflict behavior:** SQLite transactions keep ticket state, audit entries, and the local mock write together. Version checks reject stale decisions; idempotency keys make safe retries replay their original result.
- **Replaceable boundaries:** classifier, knowledge retrieval, and destination use injected plugin contracts. The app does not import arbitrary code from a plugin folder.
- **Retrieval baseline comparison:** an optional sparse TF-IDF retriever ranks approved passages within the classified topic, alongside the transparent phrase-rule baseline. The benchmark reports Recall@1, Recall@3, mean reciprocal rank, and abstention on unsupported cases.
- **Small operational surface:** Python's standard library, a same-origin browser UI, loopback binding, and a local SQLite database keep the demo easy to run and inspect.

## Verification evidence

`make verify` compiles the project, runs the API and plugin integration tests, and reproduces the synthetic scorecards. The development set was used while tuning; challenge-v1 is a stress set, not a holdout; challenge-v2 is a small separately authored fixture set from the same project author. These results describe the examples only. They are not production accuracy, user-study evidence, or business-savings claims.

`python3 retrieval_benchmark.py` compares both retrievers on the same labeled synthetic fixtures. Recall@k and reciprocal-rank measure source ordering against those labels only; they do not establish semantic answer quality. The TF-IDF option is an interpretable lexical baseline, not a learned embedding or generative model.

## Resume-ready project summary

> Built a local support-operations copilot with evidence-linked drafts, human-review gates, idempotent API mutations, transactional SQLite audit history, injectable adapters, and reproducible synthetic evaluation.

Use this as a description of the project, not as a claim of production deployment or measured customer impact.

## What would be required before production

Authentication and role enforcement, a reviewed threat model, encrypted storage and transport, retention controls, an outbox for remote writes, secret management, operational monitoring, and an independently labeled evaluation set. The current prototype intentionally does not claim these capabilities.
