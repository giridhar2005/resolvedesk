# Plugin development

ResolveDesk has three small extension points in `plugins.py`: `ClassifierPlugin`, `KnowledgePlugin`, and `DestinationPlugin`. Each plugin publishes a stable `name`, `version`, and short `description`. The policy library page shows the active implementations.

## Add a trusted implementation

Implement the protocol, then pass a `PluginRegistry` when creating the server:

~~~python
from plugins import PluginRegistry
from server import (
    KeywordKnowledgePlugin,
    LocalMockDestinationPlugin,
    RuleClassifierPlugin,
    create_server,
)

class MyClassifier:
    name = "my_classifier"
    version = "1.0.0"
    description = "Routes tickets with my approved local rules."

    def classify(self, ticket_text):
        # Return the same fields as server.classify_ticket().
        return RuleClassifierPlugin().classify(ticket_text)

plugins = PluginRegistry(
    classifier=MyClassifier(),
    knowledge=KeywordKnowledgePlugin(),
    destination=LocalMockDestinationPlugin(),
)
app = create_server(port=8000, plugins=plugins)
~~~

`KnowledgePlugin.retrieve(ticket_text, category, knowledge_base)` returns ordered source records. Each record needs `doc_id`, `title`, `source_ref`, `excerpt`, `reply_fact`, `topic`, `score`, and `matched_terms`. The draft cites the first record and copies its approved `reply_fact`; do not generate facts that are absent from the source.

`DestinationPlugin.write(work, entry)` receives the active SQLite unit of work and must keep the mock write inside that transaction. It should not call a remote service while the database transaction is open. A real helpdesk connector needs a durable outbox, credentials and permission handling, remote idempotency, and reconciliation before it can replace this mock destination.

## Safety and testing

Plugins are trusted application code. ResolveDesk never scans a directory, installs a package, or imports arbitrary modules at runtime. Keep API tokens out of plugin source and logs. Use the existing synthetic test fixtures when developing, and add integration checks for the exact adapter contract and failure behavior. Do not claim a real integration until writes, retries, timeouts, and reconciliation are verified against a sandbox.
