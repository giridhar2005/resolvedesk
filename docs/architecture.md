# Architecture

ResolveDesk runs as a dependency-free Python HTTP server on `127.0.0.1`. The browser UI and JSON API share the same origin. It does not call a model or a real ticket system.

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

The approval endpoint rejects a held ticket until a human review is recorded. It requires an approver name for every mock write. The mock write and approval are logged as separate events.

## Local persistence

On first start, the app initializes eight synthetic examples. Runtime state, append-only audit events, and mock writes live in `data/runtime/`, which is Git-ignored. The audit records ticket text, source excerpts, draft text, review note, approval, and mock action so a local operator can reconstruct the decision. This also means data is stored unencrypted on the machine; the demo is for synthetic content only.

## Main files

- `server.py`: topic/urgency rules, retrieval, route handling, local persistence, and benchmark logic.
- `web/`: HTML, CSS, and browser-side API client.
- `data/knowledge_base.json`: approved demo policy text, source IDs, and retrieval terms.
- `data/evaluation_cases.json`: labeled synthetic development examples.
- `data/sample_tickets.json`: safe-to-share synthetic queue examples.
