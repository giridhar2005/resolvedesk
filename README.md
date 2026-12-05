# ResolveDesk

[![Verify](https://github.com/giridhar2005/resolvedesk/actions/workflows/ci.yml/badge.svg)](https://github.com/giridhar2005/resolvedesk/actions/workflows/ci.yml)

ResolveDesk is a local support-ticket triage and reply copilot. It suggests a topic and urgency, retrieves synthetic policy text, drafts a cited response, flags cases for specialist review, and records the human decisions before any write to its local mock ticket system.

The app has no external dependencies, makes no outbound network calls, and uses transparent rules instead of a language model. Every bundled ticket, policy, and evaluation label is synthetic.

The default retriever uses phrase rules. Run `python3 server.py --retrieval tfidf` to switch to the experimental standard-library TF-IDF retriever. It ranks lexical similarity within the classified policy topic; its score is not a probability or proof that the passage answers the ticket. Compare both retrieval baselines with `python3 retrieval_benchmark.py`.

![ResolveDesk workflow architecture](docs/architecture.svg)

## Review this project

For a quick tour, start with the [portfolio case study](docs/portfolio-case-study.md), then run the app locally and try the synthetic privacy-review case. The [API contract](openapi.json) documents the HTTP surface; the [architecture notes](docs/architecture.md) explain the storage and decision boundaries.

## Run it

Requires Python 3.9 or newer.

~~~sh
python3 server.py
~~~

Open <http://127.0.0.1:8000>. The server binds to loopback only. Stop it with Ctrl+C. On first run it seeds eight synthetic tickets.

Enter a synthetic request, inspect the route, policy source, and reply, then record a specialist review when required. A separate approval writes the final reply to the local mock destination. No real helpdesk is connected.

## Workflow and reliability

1. Rule-based triage reports a topic, urgency, matched signals, and a heuristic score.
2. Retrieval displays the approved demo passage beside the draft's numbered citation. Unsupported requests abstain and go to human review.
3. Sensitive, safety, privacy, low-confidence, and unsupported cases need a recorded specialist review.
4. A separate named approver is required before a mock write; rejection closes the case without a write.
5. SQLite transactions keep ticket state, audit events, idempotency receipts, and mock writes consistent. Stale decisions receive a version conflict, and audit records reject updates and deletes through database constraints.
6. Classifier, policy retrieval, and destination adapters follow small injected plugin contracts; active implementations are visible in the Policy library view.

Reviewer names are workflow fields, not verified identities. These controls make the demo decisions inspectable; they do not provide production authorization.

## Evaluation

Run the development evaluation:

~~~sh
python3 server.py --eval
~~~

The 27 development examples report 27/27 routing, 27/27 urgency, 25/25 supported answers, 25/25 citation relevance and coverage, and 9/9 escalation precision and recall. The rules have been adjusted on these examples.

Run both challenge scorecards:

~~~sh
python3 benchmark.py
python3 benchmark.py --dataset data/challenge_cases_v2.json
~~~

The 20-case `challenge-v1` stress set helped find and fix rule misses, so it is not a holdout. `challenge-v2` is a separately authored 12-case synthetic set scored after labels were written; its small size and same-project authorship limit what it can show. [Evaluation details and limits](docs/evaluation.md) explain denominators and next steps. No real-user pilot, business savings, or production accuracy has been measured.

Current `challenge-v2` result: 12/12 labels matched, 9/9 supported-answer cases cited, 3/3 unsupported cases abstained, and escalation precision/recall 6/6. These fixture results are not real-world accuracy estimates.

## Data and safety limits

This prototype has no sign-in, roles, encryption, retention controls, external ticket integration, or production monitoring. Ticket text and audit events are stored unencrypted in a local SQLite database under `data/runtime/`, which Git ignores. **Use synthetic content only. Do not paste real customer tickets or expose the server through a public tunnel.**

The local review sequence is a workflow control, not a substitute for production access control or a secure helpdesk integration. See [the security boundary](docs/security.md) and [the pilot plan](docs/pilot-plan.md).

## Project map

~~~text
server.py                   Rule-based triage, retrieval, HTTP API, and evaluation
storage.py                  Transactional SQLite store and legacy migration
plugins.py                  Classifier, knowledge, and destination plugin contracts
web/                        Accessible operations inbox and review workspace
data/knowledge_base.json    Synthetic passages and retrieval terms
data/sample_tickets.json    Safe-to-share example queue
data/evaluation_cases.json  Development examples
data/challenge_cases*.json  Stress and separately authored evaluation examples
tests/                      API workflow, persistence, conflict, and audit checks
docs/                       Architecture, security, pilot, decisions, and reviewer tour
openapi.json                Machine-readable OpenAPI 3.1 contract
retrieval.py                Sparse TF-IDF policy ranking baseline
retrieval_benchmark.py      Recall@k, reciprocal-rank, and abstention comparison
~~~

See [plugin development](docs/plugin-development.md) for the adapter contract and the boundary required before adding a real helpdesk connector.

## Verify

~~~sh
make verify
~~~
