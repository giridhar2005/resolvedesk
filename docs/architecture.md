# Architecture

ResolveDesk runs as a dependency-free Python HTTP server on `127.0.0.1`. The browser UI and JSON API share the same origin. It does not call a model or a real ticket system.

The workflow is composed from three injected plugin contracts: classifier, policy knowledge retrieval, and ticket destination. The default implementations are shown in the Policy library view. `create_server(..., plugins=registry)` accepts trusted Python implementations for local development; the app does not auto-import files from a plugin directory.

~~~mermaid
flowchart LR
  A[Ticket text] --> B[Rule-based topic and urgency]
  B --> C[Keyword retrieval from approved demo KB]
  C --> D[Cited reply draft]
  C --> E{Sensitive, unsupported, or low confidence?}
  D --> F[Human approval]
  E -- yes --> G[Specialist review and note]
  E -- no --> F
  G --> F
  F --> H[Local mock ticket system]
  A -. all steps .-> I[Append-only local audit log]
  B -. all steps .-> I
  C -. all steps .-> I
  D -. all steps .-> I
  G -. all steps .-> I
  F -. all steps .-> I
~~~

## API routes

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/api/state` | Tickets, audit events, mock writes, and evaluation summary |
| `GET` | `/api/evaluation` | Full labeled-case evaluation |
| `GET` | `/api/audit?ticket_id=RD-0001` | Event history, optionally for one ticket |
| `POST` | `/api/triage` | Classify, retrieve, draft, and create a ticket |
| `POST` | `/api/tickets/{id}/review` | Record a required specialist review |
| `POST` | `/api/tickets/{id}/approve` | Approve and append a local mock write |
| `POST` | `/api/tickets/{id}/reject` | Reject a draft without writing it |

`GET /api/state` also reports the active plugin identifiers and versions so a reviewer can see which implementation handled the workflow.

The checked-in [OpenAPI 3.1 contract](../openapi.json) records the request, response, conflict, and retry-key surface. A test checks that its paths and local references stay valid.

The optional `tfidf_policy` plugin vectorizes the approved passages and ticket with term-frequency/inverse-document-frequency weights, ranks cosine similarity, and filters results to the classifier's predicted policy topic. The default remains the phrase-rule retriever. Both are deterministic lexical baselines; neither performs semantic embedding or generation.

The approval endpoint rejects a held ticket until a human review is recorded. It requires an approver name for every mock write. The mock write and approval are logged as separate events.

Each decision carries the ticket version observed by the operator. A stale version receives `409 version_conflict` so the operator can refresh instead of silently overwriting a newer decision. Mutating requests may also include `Idempotency-Key`; repeating the same key and payload replays the original response, while using a key for a different request returns `409 idempotency_conflict`.

## Local persistence

On first start, the app initializes eight synthetic examples. Runtime state, append-only audit events, idempotency receipts, and mock writes live in `data/runtime/resolvedesk.sqlite3`, which is Git-ignored. Each decision and its audit entries share one SQLite transaction; a failed mock write rolls back the approval too. Database triggers reject updates and deletes to audit entries. The audit records ticket text, source excerpts, draft text, review note, approval, and mock action so a local operator can reconstruct the decision. This also means data is stored unencrypted on the machine; the demo is for synthetic content only.

## Main files

- `server.py`: topic/urgency rules, retrieval, route handling, local persistence, and benchmark logic.
- `web/`: HTML, CSS, and browser-side API client.
- `data/knowledge_base.json`: approved demo policy text, source IDs, and retrieval terms.
- `data/evaluation_cases.json`: labeled synthetic development examples.
- `data/sample_tickets.json`: safe-to-share synthetic queue examples.
