#!/usr/bin/env python3
"""ResolveDesk: a local, evidence-backed support triage demo."""

from __future__ import annotations

import argparse
import json
import re
import hashlib
import sqlite3
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from storage import Store
from plugins import PluginRegistry
from retrieval import retrieve_tfidf


ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
DATA_DIR = ROOT / "data"
RUNTIME_DIR = DATA_DIR / "runtime"
MAX_TICKET_CHARS = 4000
MAX_REVIEW_NOTE_CHARS = 1000

CATEGORY_LABELS = {
    "account_access": "Account access",
    "billing": "Billing",
    "refunds_returns": "Refunds & returns",
    "shipping_delivery": "Shipping & delivery",
    "product_usage": "Product help",
    "subscription": "Subscription",
    "privacy_security": "Privacy & security",
    "safety": "Safety",
    "general": "Needs more detail",
}

CATEGORY_TERMS = {
    "account_access": [
        "sign in", "sign-in", "login", "log in", "locked out", "account access",
        "password reset", "reset my password", "verification code", "two factor",
        "2fa", "get into my profile", "forgot the phrase", "forgot my password", "passcode",
    ],
    "billing": [
        "billing", "invoice", "charged", "charge", "receipt", "payment", "card",
        "duplicate charge", "charged twice", "double billed", "proof i paid",
        "proof of payment", "payment document", "proof i made a payment",
    ],
    "refunds_returns": [
        "refund", "return", "return label", "exchange", "replacement", "return window",
        "return instructions", "send it back", "send the item back", "send back",
    ],
    "shipping_delivery": [
        "shipping", "delivery", "delivered", "tracking", "package", "shipment",
        "carrier", "address", "shipped", "order status",
    ],
    "product_usage": [
        "app", "error", "crash", "upload", "export", "download", "feature",
        "not working", "doesn't work", "does not work", "retry", "report", "freezes",
    ],
    "subscription": [
        "subscription", "plan", "renewal", "renew", "cancel my plan", "cancelled my subscription",
        "cancellation", "upgrade", "downgrade", "billing date", "paid period", "lower tier",
    ],
    "privacy_security": [
        "privacy", "personal data", "personal information", "delete my data", "data deletion",
        "data breach", "breach", "exposed", "security", "leaked", "account data",
        "erase everything", "everything you have on file", "someone else's home address",
        "someone else's home address and name",
        "someone else's personal information", "someone else's name", "another person's address",
        "read their personal information", "another customer's personal information", "using my profile", "stranger using my profile",
    ],
    "safety": [
        "safety", "unsafe", "injury", "injured", "hurt", "allergic", "overheated",
        "too hot", "burn", "dangerous", "smoking", "started smoking", "blister",
        "blistered", "palm blistered",
    ],
}

HIGH_PRIORITY_TERMS = [
    "urgent", "immediately", "today", "deadline", "locked out", "cannot sign in",
    "can't sign in", "cannot access", "can't access", "lost access", "fraud",
    "unauthorized", "data breach", "exposed", "injury", "injured", "hurt",
    "unsafe", "allergic", "burn", "blister", "blistered", "smoking", "charged twice",
    "duplicate charge", "chargeback", "someone else's personal information", "read their personal information",
    "another customer's personal information",
    "someone else's home address", "stranger using my profile",
]
MEDIUM_PRIORITY_TERMS = [
    "refund", "return", "delivery", "package", "tracking", "billing", "payment",
    "cancel", "subscription", "invoice", "error", "crash", "crashes", "bug", "broken", "not working",
    "charge", "receipt", "shipping", "renewal", "replacement", "address", "send it back",
    "send the item back", "proof i paid", "proof of payment", "payment document",
    "export a report", "exporting a report",
]

RISK_RULES = [
    (r"\b(data breach|data leak|exposed|leaked personal|personal information exposed|someone else's (home address|personal information)|stranger (seems to be )?using my profile)\b", "Possible data exposure needs a privacy/security specialist."),
    (r"\b(delete my data|delete my personal data|erase my data|erase everything|everything you have on file|data deletion|privacy request)\b", "Data deletion and privacy requests need a privacy specialist."),
    (r"\b(fraud|chargeback|unauthorized charge|unauthorised charge|lawyer|attorney|lawsuit|legal action)\b", "Fraud, disputed charges, or legal language needs a person."),
    (r"\b(injury|injured|hurt|unsafe|allergic|burn|blister(?:ed)?|smoking|dangerous|overheated|too hot)\b", "A safety concern needs a specialist before advice is sent."),
    (r"\b(my password is|password is|my one.time code is|my verification code is|ssn|social security number)\b", "The ticket appears to contain sensitive credentials or identity information."),
]

UNSUPPORTED_REQUEST_RULES = (
    r"\b(tax (registration|id|number)|certif(y|ied|ication)|amended (invoice|copy)|discount|special rate|special renewal price|pricing quote|three.year contract|prepay for three years)\b",
    r"\b(waive|make an exception|one.time exception|exception to the return window|outside the return window|accept this return after \d+ days)\b",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def read_json(path: Path):
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def normalized(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text.strip().lower())


def contains_term(text: str, term: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text))


def classify_ticket(ticket_text: str) -> dict:
    text = normalized(ticket_text)
    scores = {
        category: sum(1 for term in terms if contains_term(text, term))
        for category, terms in CATEGORY_TERMS.items()
    }
    ranked = sorted(scores.items(), key=lambda item: (-item[1], list(CATEGORY_TERMS).index(item[0])))
    best_category, best_score = ranked[0]
    second_score = ranked[1][1]
    if best_score == 0:
        category = "general"
        confidence = 0.18
    else:
        category = best_category
        confidence = min(0.98, 0.62 + 0.12 * best_score - 0.04 * second_score)

    if any(contains_term(text, term) for term in HIGH_PRIORITY_TERMS):
        urgency = "high"
        urgency_reason = "Urgent or potentially high-impact language matched the local rules."
    elif any(contains_term(text, term) for term in MEDIUM_PRIORITY_TERMS):
        urgency = "medium"
        urgency_reason = "A support or account action matched the local rules."
    else:
        urgency = "low"
        urgency_reason = "No urgency phrase matched; confirm priority with the customer."

    reasons = []
    for pattern, reason in RISK_RULES:
        if re.search(pattern, text, flags=re.IGNORECASE):
            reasons.append(reason)
    if category == "privacy_security" and "Data deletion and privacy requests need a privacy specialist." not in reasons:
        reasons.append("Privacy and security topics require specialist review in this demo.")
    if category == "safety" and "A safety concern needs a specialist before advice is sent." not in reasons:
        reasons.append("Safety topics require specialist review in this demo.")
    if category == "general":
        reasons.append("The topic is unclear; a person should ask for more detail before replying.")

    return {
        "category": category,
        "category_label": CATEGORY_LABELS[category],
        "topic_scores": scores,
        "confidence": round(confidence, 2),
        "urgency": urgency,
        "urgency_reason": urgency_reason,
        "escalation_reasons": reasons,
        "needs_human": bool(reasons),
    }


def retrieve_evidence(ticket_text: str, category: str, knowledge_base: list[dict]) -> list[dict]:
    text = normalized(ticket_text)
    if any(re.search(pattern, text) for pattern in UNSUPPORTED_REQUEST_RULES):
        return []
    matches = []
    for doc in knowledge_base:
        hits = [term for term in doc.get("keywords", []) if contains_term(text, term.lower())]
        category_match = doc.get("topic") == category
        if not hits:
            continue
        score = (0.60 if category_match else 0.0) + min(0.36, 0.08 * len(hits))
        if score < 0.60:
            continue
        matches.append({
            "doc_id": doc["id"],
            "title": doc["title"],
            "source_ref": doc["source_ref"],
            "excerpt": doc["excerpt"],
            "reply_fact": doc["reply_fact"],
            "topic": doc["topic"],
            "score": round(score, 2),
            "matched_terms": hits[:6],
        })
    matches.sort(key=lambda item: (-item["score"], item["doc_id"]))
    return matches[:3]


class RuleClassifierPlugin:
    name = "local_rules"
    version = "1.1"
    description = "Transparent phrase rules for topic, urgency, and escalation."

    def classify(self, ticket_text):
        return classify_ticket(ticket_text)


class KeywordKnowledgePlugin:
    name = "bundled_policy"
    version = "1.1"
    description = "Phrase retrieval over the approved synthetic policy library."

    def retrieve(self, ticket_text, category, knowledge_base):
        return retrieve_evidence(ticket_text, category, knowledge_base)


class TfidfKnowledgePlugin:
    name = "tfidf_policy"
    version = "1.0"
    description = "Standard-library TF-IDF ranking over approved synthetic policy passages."

    def retrieve(self, ticket_text, category, knowledge_base):
        return retrieve_tfidf(ticket_text, category, knowledge_base)


class LocalMockDestinationPlugin:
    name = "local_mock"
    version = "1.0"
    description = "Append approved replies to the local SQLite mock destination."

    def write(self, work, entry):
        work.append_write(entry)


def build_plugins(retrieval="keyword"):
    knowledge_plugins = {
        "keyword": KeywordKnowledgePlugin,
        "tfidf": TfidfKnowledgePlugin,
    }
    if retrieval not in knowledge_plugins:
        raise ValueError(f"Unknown retrieval strategy: {retrieval}")
    return PluginRegistry(RuleClassifierPlugin(), knowledge_plugins[retrieval](), LocalMockDestinationPlugin())


DEFAULT_PLUGINS = build_plugins()


def create_analysis(ticket_text: str, knowledge_base: list[dict], plugins=None) -> dict:
    plugins = plugins or DEFAULT_PLUGINS
    triage = plugins.classifier.classify(ticket_text)
    if any(re.search(pattern, normalized(ticket_text)) for pattern in UNSUPPORTED_REQUEST_RULES):
        evidence = []
    else:
        evidence = plugins.knowledge.retrieve(ticket_text, triage["category"], knowledge_base)
    reasons = list(triage["escalation_reasons"])
    if triage["confidence"] < 0.6 and "The topic is unclear; a person should ask for more detail before replying." not in reasons:
        reasons.append("Routing confidence is below the review threshold.")
    if not evidence:
        reasons.append("No matching approved policy passage was found in the demo knowledge base.")

    claims = []
    if evidence:
        fact = evidence[0]["reply_fact"]
        draft = "Thank you for reaching out. Here is the policy information we can verify: " + fact + " [1]"
        claims.append({"text": fact, "doc_id": evidence[0]["doc_id"], "citation": "[1]"})
    else:
        draft = (
            "Thank you for the details. I could not find an approved policy passage that answers this. "
            "A support specialist should confirm the next step before a reply is sent."
        )

    needs_human = bool(reasons)
    return {
        **triage,
        "evidence": evidence,
        "claims": claims,
        "draft": draft,
        "needs_human": needs_human,
        "escalation_reasons": reasons,
    }


def _score_case(case: dict, knowledge_base: list[dict], plugins=None) -> dict:
    analysis = create_analysis(case["text"], knowledge_base, plugins)
    expected_docs = set(case.get("expected_sources", []))
    actual_docs = {item["doc_id"] for item in analysis["evidence"]}
    known_doc_ids = {item["id"] for item in knowledge_base}
    valid_citations = [
        claim for claim in analysis["claims"]
        if claim["doc_id"] in known_doc_ids
        and claim["doc_id"] in actual_docs
        and claim["citation"] in analysis["draft"]
    ]
    citation_is_relevant = bool(valid_citations) and all(claim["doc_id"] in expected_docs for claim in valid_citations)
    supported = bool(valid_citations) and citation_is_relevant and all(
        next((doc["reply_fact"] for doc in knowledge_base if doc["id"] == claim["doc_id"]), None) == claim["text"]
        for claim in valid_citations
    )
    expected_supported = bool(case.get("expected_supported", True))
    citations_cover_expected = bool(expected_docs) and expected_docs.issubset(actual_docs)
    return {
        "id": case["id"],
        "expected_topic": case["expected_topic"],
        "predicted_topic": analysis["category"],
        "topic_correct": analysis["category"] == case["expected_topic"],
        "expected_urgency": case["expected_urgency"],
        "predicted_urgency": analysis["urgency"],
        "urgency_correct": analysis["urgency"] == case["expected_urgency"],
        "expected_escalation": bool(case["expected_escalation"]),
        "predicted_escalation": analysis["needs_human"],
        "escalation_correct": analysis["needs_human"] == bool(case["expected_escalation"]),
        "expected_sources": sorted(expected_docs),
        "retrieved_sources": sorted(actual_docs),
        "citation_relevant": citation_is_relevant if expected_supported else not analysis["claims"],
        "citation_coverage": citations_cover_expected if expected_supported else not analysis["claims"],
        "expected_supported": expected_supported,
        "cited_sources": sorted({claim["doc_id"] for claim in analysis["claims"]}),
        "answer_supported": supported if expected_supported else not analysis["claims"],
        "draft": analysis["draft"],
        "escalation_reasons": analysis["escalation_reasons"],
    }


def _rate(numerator: int, denominator: int):
    return None if denominator == 0 else round(numerator / denominator, 4)


def evaluate_dataset(eval_cases: list[dict], knowledge_base: list[dict], plugins=None) -> dict:
    details = [_score_case(case, knowledge_base, plugins) for case in eval_cases]
    count = len(details)
    supported_cases = [item for item in details if item["expected_supported"]]
    source_cases = [item for item in details if item["expected_sources"]]
    tp = sum(1 for item in details if item["expected_escalation"] and item["predicted_escalation"])
    fp = sum(1 for item in details if not item["expected_escalation"] and item["predicted_escalation"])
    fn = sum(1 for item in details if item["expected_escalation"] and not item["predicted_escalation"])
    tn = count - tp - fp - fn
    return {
        "dataset": "synthetic_labeled_v1",
        "dataset_note": "All examples are synthetic. Results describe this rule-based demo baseline, not production helpdesk performance.",
        "case_count": count,
        "metrics": {
            "routing_accuracy": {"correct": sum(item["topic_correct"] for item in details), "total": count, "rate": _rate(sum(item["topic_correct"] for item in details), count)},
            "urgency_accuracy": {"correct": sum(item["urgency_correct"] for item in details), "total": count, "rate": _rate(sum(item["urgency_correct"] for item in details), count)},
            "supported_answer_rate": {"supported": sum(item["answer_supported"] for item in supported_cases), "eligible": len(supported_cases), "rate": _rate(sum(item["answer_supported"] for item in supported_cases), len(supported_cases))},
            "citation_relevance": {"correct": sum(item["citation_relevant"] for item in supported_cases), "eligible": len(supported_cases), "rate": _rate(sum(item["citation_relevant"] for item in supported_cases), len(supported_cases))},
            "citation_coverage": {"covered": sum(item["citation_coverage"] for item in source_cases), "with_expected_source": len(source_cases), "rate": _rate(sum(item["citation_coverage"] for item in source_cases), len(source_cases))},
            "escalation_precision": {"true_positive": tp, "false_positive": fp, "rate": _rate(tp, tp + fp)},
            "escalation_recall": {"true_positive": tp, "false_negative": fn, "rate": _rate(tp, tp + fn)},
            "escalation_confusion": {"true_positive": tp, "false_positive": fp, "false_negative": fn, "true_negative": tn},
            "unsupported_claim_cases": sum(1 for item in details if item["expected_supported"] and not item["answer_supported"]),
        },
        "cases": details,
    }


def _record(work, ticket_id: str, event_type: str, details: dict) -> None:
    work.append_event({
        "timestamp": utc_now(),
        "ticket_id": ticket_id,
        "type": event_type,
        "details": details,
    })


def _subject(ticket_text: str) -> str:
    first_line = re.sub(r"\s+", " ", ticket_text.strip().splitlines()[0])
    return first_line if len(first_line) <= 92 else first_line[:89].rstrip() + "..."


def _add_ticket(work, text: str, knowledge_base: list[dict], source: str = "manual", plugins=None) -> dict:
    now = utc_now()
    analysis = create_analysis(text, knowledge_base, plugins)
    ticket_id = work.next_ticket_id()
    ticket = {
        "id": ticket_id,
        "version": 1,
        "subject": _subject(text),
        "text": text,
        "created_at": now,
        "source": source,
        "category": analysis["category"],
        "category_label": analysis["category_label"],
        "topic_scores": analysis["topic_scores"],
        "confidence": analysis["confidence"],
        "urgency": analysis["urgency"],
        "urgency_reason": analysis["urgency_reason"],
        "needs_human": analysis["needs_human"],
        "escalation_reasons": analysis["escalation_reasons"],
        "evidence": analysis["evidence"],
        "claims": analysis["claims"],
        "draft": analysis["draft"],
        "final_reply": analysis["draft"],
        "reply_origin": "rule_based_draft",
        "human_reviewed": False,
        "reviewed_by": None,
        "review_note": None,
        "approved_by": None,
        "approved_at": None,
        "mock_reference": None,
        "status": "needs_human_review" if analysis["needs_human"] else "awaiting_approval",
    }
    work.insert_ticket(ticket)
    _record(work, ticket_id, "ticket.received", {"subject": ticket["subject"], "source": source, "ticket_text": text})
    _record(work, ticket_id, "triage.completed", {
        "topic": ticket["category"], "urgency": ticket["urgency"],
        "confidence": ticket["confidence"], "needs_human": ticket["needs_human"],
        "escalation_reasons": ticket["escalation_reasons"],
    })
    _record(work, ticket_id, "evidence.retrieved", {"evidence": ticket["evidence"]})
    _record(work, ticket_id, "draft.created", {
        "draft": ticket["draft"], "claims": ticket["claims"], "evidence_ids": [item["doc_id"] for item in ticket["evidence"]],
        "approval": "pending", "mock_action": "not_written",
    })
    return ticket


KNOWLEDGE_BASE = read_json(DATA_DIR / "knowledge_base.json")
EVALUATION_CASES = read_json(DATA_DIR / "evaluation_cases.json")


class RequestError(Exception):
    def __init__(self, status, message, code="request_error"):
        super().__init__(message)
        self.status = status
        self.code = code


def _check_version(ticket, body):
    if "expected_version" in body:
        version = body["expected_version"]
        if type(version) is not int or version < 1:
            raise RequestError(400, "expected_version must be a positive integer.")
        if ticket["version"] != version:
            raise RequestError(409, "This ticket changed. Refresh before deciding.", "version_conflict")


class ResolveDeskHandler(BaseHTTPRequestHandler):
    server_version = "ResolveDesk/2.0"

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, value: dict) -> None:
        encoded = json.dumps(value, ensure_ascii=True).encode("utf-8")
        self._send_bytes(status, encoded, "application/json; charset=utf-8")

    def _local_host(self):
        port = self.server.server_port
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if port == 80:
            hosts.update(("localhost", "127.0.0.1"))
        return self.headers.get("Host", "").lower() in hosts

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Content-Length must be a number.") from exc
        if length < 0 or length > 1_000_000:
            raise ValueError("Request body is too large.")
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Request body must be valid UTF-8 JSON.") from exc
        if not isinstance(result, dict):
            raise ValueError("Request body must be a JSON object.")
        return result

    def do_GET(self) -> None:
        if not self._local_host():
            self._json(403, {"error": "Use the loopback address for this workspace."})
            return
        parsed = urlsplit(self.path)
        try:
            if parsed.path == "/api/health":
                with self.server.store.transaction() as work:
                    work.db.execute("SELECT 1 FROM tickets LIMIT 1").fetchone()
                self._json(200, {"status": "ok", "storage": "sqlite"})
                return
            if parsed.path == "/api/state":
                with self.server.store.transaction() as work:
                    state = work.snapshot()
                self._json(200, {
                    **state,
                    "knowledge_base": [{"id": doc["id"], "title": doc["title"], "source_ref": doc["source_ref"], "excerpt": doc["excerpt"]} for doc in KNOWLEDGE_BASE],
                    "evaluation": self.server.evaluation,
                    "plugins": self.server.plugins.describe(),
                })
                return
            if parsed.path == "/api/evaluation":
                self._json(200, self.server.evaluation)
                return
            if parsed.path == "/api/audit":
                ticket_id = parse_qs(parsed.query).get("ticket_id", [None])[0]
                with self.server.store.transaction() as work:
                    events = work.events(ticket_id)
                self._json(200, {"events": events})
                return
        except sqlite3.Error as exc:
            self._storage_error(exc)
            return
        if parsed.path.startswith("/api/"):
            self._json(404, {"error": "API route not found."})
            return
        self._serve_static(parsed.path)

    def _serve_static(self, request_path: str) -> None:
        try:
            relative = unquote(request_path).lstrip("/")
            if not relative:
                relative = "index.html"
            candidate = (WEB_DIR / relative).resolve()
            if not candidate.is_relative_to(WEB_DIR.resolve()) or not candidate.is_file():
                self._send_bytes(404, b"Not found", "text/plain; charset=utf-8")
                return
            mime = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8",
                ".svg": "image/svg+xml",
            }.get(candidate.suffix, "application/octet-stream")
            self._send_bytes(200, candidate.read_bytes(), mime)
        except (OSError, ValueError):
            self._send_bytes(404, b"Not found", "text/plain; charset=utf-8")

    def _storage_error(self, exc):
        self.log_error("Storage failure (%s)", type(exc).__name__)
        status = 503 if "locked" in str(exc).lower() else 500
        self._json(status, {"error": "Database operation failed.", "code": "storage_error"})

    def do_POST(self) -> None:
        try:
            if not self._local_host():
                raise RequestError(403, "Use the loopback address for this workspace.")
            origin = self.headers.get("Origin")
            port = self.server.server_address[1]
            if origin is not None and origin not in {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}:
                raise RequestError(403, "The request origin must match the local workspace.")
            if self.headers.get_content_type() != "application/json":
                raise RequestError(415, "Send JSON with Content-Type application/json.")
            body = self._body()
            path = urlsplit(self.path).path.rstrip("/")
            key = self.headers.get("Idempotency-Key")
            if key is not None and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", key):
                raise RequestError(400, "Use a 1 to 128 character identifier for Idempotency-Key.")
            with self.server.store.transaction(write=True) as work:
                prior = work.prior_request(key) if key else None
                if key:
                    canonical = json.dumps([path, body], sort_keys=True, separators=(",", ":"))
                    fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
                if prior:
                    if prior[0] != fingerprint:
                        raise RequestError(409, "The key was used for a different request.", "idempotency_conflict")
                    status, result = prior[1], json.loads(prior[2])
                else:
                    status, result = _change_ticket(work, path, body, self.server.plugins)
                    if key:
                        work.remember_request(key, fingerprint, status, result)
            self._json(status, result)
        except RequestError as exc:
            self._json(exc.status, {"error": str(exc), "code": exc.code})
        except (ValueError, RecursionError) as exc:
            self._json(400, {"error": str(exc), "code": "invalid_request"})
        except sqlite3.Error as exc:
            self._storage_error(exc)


def _change_ticket(work, path, body, plugins=None):
    if path == "/api/triage":
        text = body.get("text", "")
        if not isinstance(text, str) or not text.strip():
            raise RequestError(400, "Enter a support ticket before triage.")
        if len(text) > MAX_TICKET_CHARS:
            raise RequestError(400, "Ticket text must be 4,000 characters or fewer.")
        ticket = _add_ticket(work, text.strip(), KNOWLEDGE_BASE, plugins=plugins)
        return 201, {"ticket": ticket}

    match = re.fullmatch(r"/api/tickets/(RD-\d+)/(review|approve|reject)", path)
    if not match:
        raise RequestError(404, "API route not found.")
    ticket_id, action = match.groups()
    ticket = work.ticket(ticket_id)
    if ticket is None:
        raise RequestError(404, "Ticket not found.")

    _check_version(ticket, body)
    transition = {"review": _review, "approve": _approve, "reject": _reject}[action]
    return transition(work, ticket, body, plugins)


def _review(work, ticket, body, plugins=None):
    ticket_id = ticket["id"]
    if ticket["status"] != "needs_human_review":
        raise RequestError(409, "This ticket is not waiting for a human review.")
    reviewer = _clean_short(body.get("reviewer"), 80)
    note = _clean_short(body.get("note"), MAX_REVIEW_NOTE_CHARS)
    reply = body.get("reply", ticket["final_reply"])
    if not reviewer or not note or len(note) < 8:
        raise RequestError(400, "Enter a reviewer name and a review note of at least 8 characters.")
    if not isinstance(reply, str) or not reply.strip() or len(reply) > 6000:
        raise RequestError(400, "The reviewed reply must contain 1 to 6,000 characters.")
    ticket["human_reviewed"] = True
    ticket["reviewed_by"] = reviewer
    ticket["review_note"] = note
    ticket["final_reply"] = reply.strip()
    ticket["reply_origin"] = "human_reviewed"
    ticket["status"] = "awaiting_approval"
    _record(work, ticket_id, "human.review.completed", {
        "reviewer": reviewer, "note": note, "reply": ticket["final_reply"],
        "evidence_ids": [item["doc_id"] for item in ticket["evidence"]],
        "decision": "ready_for_separate_approval",
    })
    work.update_ticket(ticket)
    return 200, {"ticket": ticket}


def _approve(work, ticket, body, plugins=None):
    ticket_id = ticket["id"]
    if ticket["status"] != "awaiting_approval":
        raise RequestError(409, "Resolve the required human review before approval." if ticket["needs_human"] else "This ticket is not waiting for approval.")
    if ticket["needs_human"] and not ticket["human_reviewed"]:
        raise RequestError(409, "A human review is required before this ticket can be written.")
    approver = _clean_short(body.get("approver"), 80)
    reply = body.get("reply", ticket["final_reply"])
    if not approver:
        raise RequestError(400, "Enter the approver name before writing to the mock system.")
    if not isinstance(reply, str) or not reply.strip() or len(reply) > 6000:
        raise RequestError(400, "The approved reply must contain 1 to 6,000 characters.")
    if reply.strip() != ticket["final_reply"]:
        ticket["reply_origin"] = "human_edited_after_review" if ticket["human_reviewed"] else "human_edited_at_approval"
    ticket["final_reply"] = reply.strip()
    ticket["approved_by"] = approver
    ticket["approved_at"] = utc_now()
    ticket["status"] = "written_to_mock"
    ticket["mock_reference"] = "MOCK-" + ticket_id
    _record(work, ticket_id, "approval.granted", {
        "approver": approver, "reply": ticket["final_reply"],
        "evidence_ids": [item["doc_id"] for item in ticket["evidence"]],
        "human_reviewed": ticket["human_reviewed"],
        "reply_origin": ticket["reply_origin"],
    })
    mock_entry = {
        "reference": ticket["mock_reference"], "ticket_id": ticket_id,
        "written_at": ticket["approved_at"], "approved_by": approver,
        "reply": ticket["final_reply"], "reply_origin": ticket["reply_origin"],
        "destination": "local_mock_ticket_system",
    }
    (plugins or DEFAULT_PLUGINS).destination.write(work, mock_entry)
    _record(work, ticket_id, "mock_ticket.written", {
        "reference": ticket["mock_reference"], "destination": "local_mock_ticket_system",
        "reply": ticket["final_reply"], "action": "written_after_human_approval",
    })
    work.update_ticket(ticket)
    return 200, {"ticket": ticket, "mock_write": mock_entry}


def _reject(work, ticket, body, plugins=None):
    ticket_id = ticket["id"]
    if ticket["status"] == "rejected":
        raise RequestError(409, "This ticket was already rejected.")
    if ticket["status"] == "written_to_mock":
        raise RequestError(409, "A mock ticket was already written; this action cannot be reversed here.")
    reviewer = _clean_short(body.get("reviewer"), 80)
    reason = _clean_short(body.get("reason"), MAX_REVIEW_NOTE_CHARS)
    reply = body.get("reply", ticket["final_reply"])
    if not reviewer or not reason:
        raise RequestError(400, "Enter a reviewer name and a reason for rejecting this draft.")
    if not isinstance(reply, str) or not reply.strip() or len(reply) > 6000:
        raise RequestError(400, "The rejected reply must contain 1 to 6,000 characters.")
    ticket["final_reply"] = reply.strip()
    if ticket["final_reply"] != ticket["draft"]:
        ticket["reply_origin"] = "human_edited_before_rejection"
    ticket["status"] = "rejected"
    ticket["reviewed_by"] = reviewer
    ticket["review_note"] = reason
    _record(work, ticket_id, "approval.rejected", {
        "reviewer": reviewer, "reason": reason, "draft": ticket["draft"],
        "reply": ticket["final_reply"], "reply_origin": ticket["reply_origin"],
        "evidence_ids": [item["doc_id"] for item in ticket["evidence"]],
        "mock_action": "not_written",
    })
    work.update_ticket(ticket)
    return 200, {"ticket": ticket}


def _clean_short(value, max_chars: int) -> str:
    if not isinstance(value, str):
        return ""
    result = re.sub(r"\s+", " ", value.strip())
    if len(result) > max_chars:
        raise RequestError(400, f"Field exceeds the {max_chars} character limit.")
    return result


def create_server(port=8000, runtime_dir=RUNTIME_DIR, plugins=None):
    plugins = plugins or DEFAULT_PLUGINS
    store = Store(runtime_dir)

    def seed(work):
        for item in read_json(DATA_DIR / "sample_tickets.json"):
            _add_ticket(work, item["text"], KNOWLEDGE_BASE, source="synthetic_demo", plugins=plugins)

    store.initialize(seed)
    server = ThreadingHTTPServer(("127.0.0.1", port), ResolveDeskHandler)
    server.store = store
    server.plugins = plugins
    server.evaluation = evaluate_dataset(EVALUATION_CASES, KNOWLEDGE_BASE, plugins)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local ResolveDesk support triage demo.")
    parser.add_argument("--port", type=int, default=8000, help="Local HTTP port (default: 8000).")
    parser.add_argument("--eval", action="store_true", help="Evaluate the labeled synthetic examples and exit.")
    parser.add_argument("--runtime-dir", type=Path, default=RUNTIME_DIR, help="Directory for the local SQLite database.")
    parser.add_argument("--retrieval", choices=("keyword", "tfidf"), default="keyword", help="Policy retrieval implementation (default: keyword).")
    args = parser.parse_args()
    plugins = build_plugins(args.retrieval)
    if args.eval:
        print(json.dumps(evaluate_dataset(EVALUATION_CASES, KNOWLEDGE_BASE, plugins), indent=2, ensure_ascii=False))
        return
    server = create_server(args.port, args.runtime_dir, plugins=plugins)
    print(f"ResolveDesk demo: http://127.0.0.1:{server.server_port}", flush=True)
    print("Local-only, synthetic demo data; no external ticket system or model is connected.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nResolveDesk stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
