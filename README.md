# ResolveDesk

ResolveDesk is a small, local support-ticket triage and reply copilot. It classifies a ticket, retrieves matching policy text, drafts a cited response, flags cases that need a person, and records every decision before a write to its **local mock ticket system**.

The project has no external dependencies and makes no outbound network calls. Its classifier and retrieval are transparent rules, not a language model. All bundled policies, queue items, and evaluation labels are synthetic.

## Run it

Requires Python 3.9 or newer.

~~~sh
python3 server.py
~~~

Open <http://127.0.0.1:8000>. The server binds to loopback only. Stop it with Ctrl+C.

The first run seeds eight synthetic tickets. Triage a new example in the top form, inspect the retrieved source and editable draft, then either record a specialist review or approve/reject the draft. Approval creates an entry in the local mock system; no real helpdesk is connected.

Run the labeled evaluation from the project folder:

~~~sh
python3 server.py --eval
~~~

The command prints the full per-case predictions and metric counts as JSON. The same evaluation appears in the workspace panel.

## Workflow and safeguards

1. A local rule set predicts topic and urgency and finds approved passages in the bundled demo knowledge base.
2. The reply draft uses a retrieved source fact and a numbered citation. When no source matches, it says so and recommends human review.
3. Sensitive, safety, privacy, legal, fraud, low-confidence, and unsupported cases are held for specialist review.
4. A held case first needs a named reviewer and a review note. A separate approval step is required before any mock write.
5. Draft, evidence, review, approval/rejection, and mock action are recorded in an append-only local audit log.

## Evaluation snapshot

The current rule baseline was evaluated on 27 labeled synthetic examples:

| Measure | Result |
| --- | ---: |
| Topic routing | 27/27 (100%) |
| Urgency | 27/27 (100%) |
| Source-supported answers | 25/25 eligible cases (100%) |
| Citation relevance | 25/25 (100%) |
| Expected source retrieved | 25/25 (100%) |
| Escalation precision / recall | 9/9 / 9/9 (100% / 100%) |

These are development examples used while building the demo, not an independent holdout or evidence of real-world accuracy. See [docs/evaluation.md](docs/evaluation.md) for definitions and limits, and [docs/pilot-plan.md](docs/pilot-plan.md) for a measured pilot plan. No business savings or real-user outcomes are claimed.

## Data and safety limits

This is a prototype. It has no sign-in, roles, encryption, retention controls, external ticket integration, or production monitoring. Ticket text and audit events are stored as plain JSON under `data/runtime/`; that directory is ignored by Git. **Use synthetic content only. Do not paste real customer tickets or expose this server through a public tunnel.**

The UI requires a human approval before writing to the mock destination, and flagged tickets require a recorded specialist review first. This is a local workflow control, not a substitute for production access control or a secure helpdesk integration.

## Project map

~~~text
server.py                   Local HTTP server, rules, retrieval, API, audit, evaluation
web/                        Accessible single-page support workspace
data/knowledge_base.json    Synthetic source passages and retrieval keywords
data/sample_tickets.json    Synthetic queue items loaded on first run
data/evaluation_cases.json  Labeled synthetic benchmark examples
docs/architecture.md        Data flow, routes, and audit events
docs/evaluation.md          Metric definitions and benchmark limitations
docs/pilot-plan.md          Safe, measurable real-user pilot plan
~~~
