#!/usr/bin/env python3
"""ResolveDesk: a local, evidence-backed support triage demo."""

from __future__ import annotations

import argparse
import json
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
DATA_DIR = ROOT / "data"
RUNTIME_DIR = DATA_DIR / "runtime"
STATE_PATH = RUNTIME_DIR / "state.json"
AUDIT_PATH = RUNTIME_DIR / "audit.jsonl"
MOCK_SYSTEM_PATH = RUNTIME_DIR / "mock_ticket_system.jsonl"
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
        "2fa",
    ],
    "billing": [
        "billing", "invoice", "charged", "charge", "receipt", "payment", "card",
        "duplicate charge", "charged twice", "double billed",
    ],
    "refunds_returns": [
        "refund", "return", "return label", "exchange", "replacement", "return window",
        "return instructions",
    ],
    "shipping_delivery": [
        "shipping", "delivery", "delivered", "tracking", "package", "shipment",
        "carrier", "address", "shipped", "order status",
    ],
    "product_usage": [
        "app", "error", "crash", "upload", "export", "download", "feature",
        "not working", "doesn't work", "does not work", "retry", "report",
    ],
    "subscription": [
        "subscription", "plan", "renewal", "renew", "cancel my plan", "cancelled my subscription",
        "cancellation", "upgrade", "downgrade", "billing date", "paid period",
    ],
    "privacy_security": [
        "privacy", "personal data", "personal information", "delete my data", "data deletion",
        "data breach", "breach", "exposed", "security", "leaked", "account data",
    ],
    "safety": [
        "safety", "unsafe", "injury", "injured", "hurt", "allergic", "overheated",
        "too hot", "burn", "dangerous",
    ],
}

HIGH_PRIORITY_TERMS = [
    "urgent", "immediately", "today", "deadline", "locked out", "cannot sign in",
    "can't sign in", "cannot access", "can't access", "lost access", "fraud",
    "unauthorized", "data breach", "exposed", "injury", "injured", "hurt",
    "unsafe", "allergic", "burn", "charged twice", "duplicate charge", "chargeback",
]
MEDIUM_PRIORITY_TERMS = [
    "refund", "return", "delivery", "package", "tracking", "billing", "payment",
    "cancel", "subscription", "invoice", "error", "crash", "bug", "broken", "not working",
    "charge", "receipt", "shipping", "renewal", "replacement", "address",
]

RISK_RULES = [
    (r"\b(data breach|data leak|exposed|leaked personal|personal information exposed)\b", "Possible data exposure needs a privacy/security specialist."),
    (r"\b(delete my data|delete my personal data|erase my data|data deletion|privacy request)\b", "Data deletion and privacy requests need a privacy specialist."),
    (r"\b(fraud|chargeback|unauthorized charge|unauthorised charge|lawyer|attorney|lawsuit|legal action)\b", "Fraud, disputed charges, or legal language needs a person."),
    (r"\b(injury|injured|hurt|unsafe|allergic|burn|dangerous|overheated|too hot)\b", "A safety concern needs a specialist before advice is sent."),
    (r"\b(my password is|password is|my one.time code is|my verification code is|ssn|social security number)\b", "The ticket appears to contain sensitive credentials or identity information."),
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def read_json(path: Path):
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def contains_term(text: str, term: str) -> bool:
    return term in text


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


def create_analysis(ticket_text: str, knowledge_base: list[dict]) -> dict:
    triage = classify_ticket(ticket_text)
    evidence = retrieve_evidence(ticket_text, triage["category"], knowledge_base)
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


def _score_case(case: dict, knowledge_base: list[dict]) -> dict:
    analysis = create_analysis(case["text"], knowledge_base)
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
        "answer_supported": supported if expected_supported else not analysis["claims"],
        "draft": analysis["draft"],
        "escalation_reasons": analysis["escalation_reasons"],
    }


def _rate(numerator: int, denominator: int):
    return None if denominator == 0 else round(numerator / denominator, 4)


def evaluate_dataset(eval_cases: list[dict], knowledge_base: list[dict]) -> dict:
    details = [_score_case(case, knowledge_base) for case in eval_cases]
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


def _append_jsonl(path: Path, item: dict) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")


def _record(state: dict, ticket_id: str, event_type: str, details: dict) -> dict:
    event = {
        "id": "EVT-" + str(len(state["audit"]) + 1).zfill(5),
        "timestamp": utc_now(),
        "ticket_id": ticket_id,
        "type": event_type,
        "details": details,
    }
    state["audit"].append(event)
    _append_jsonl(AUDIT_PATH, event)
    return event


def _next_ticket_id(state: dict) -> str:
    numbers = []
    for item in state["tickets"]:
        match = re.fullmatch(r"RD-(\d+)", item.get("id", ""))
        if match:
            numbers.append(int(match.group(1)))
    return "RD-" + str(max(numbers, default=0) + 1).zfill(4)


def _subject(ticket_text: str) -> str:
    first_line = re.sub(r"\s+", " ", ticket_text.strip().splitlines()[0])
    return first_line if len(first_line) <= 92 else first_line[:89].rstrip() + "..."


def _add_ticket(state: dict, text: str, knowledge_base: list[dict], source: str = "manual") -> dict:
    now = utc_now()
    analysis = create_analysis(text, knowledge_base)
    ticket_id = _next_ticket_id(state)
    ticket = {
        "id": ticket_id,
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
    state["tickets"].append(ticket)
    _record(state, ticket_id, "ticket.received", {"subject": ticket["subject"], "source": source, "ticket_text": text})
    _record(state, ticket_id, "triage.completed", {
        "topic": ticket["category"], "urgency": ticket["urgency"],
        "confidence": ticket["confidence"], "needs_human": ticket["needs_human"],
        "escalation_reasons": ticket["escalation_reasons"],
    })
    _record(state, ticket_id, "evidence.retrieved", {"evidence": ticket["evidence"]})
    _record(state, ticket_id, "draft.created", {
        "draft": ticket["draft"], "claims": ticket["claims"], "evidence_ids": [item["doc_id"] for item in ticket["evidence"]],
        "approval": "pending", "mock_action": "not_written",
    })
    return ticket


def _save_state(state: dict) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    temp_path = STATE_PATH.with_suffix(".tmp")
    with temp_path.open("w", encoding="utf-8") as stream:
        json.dump(state, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    temp_path.replace(STATE_PATH)


def _load_state(knowledge_base: list[dict]) -> dict:
    if STATE_PATH.exists():
        return read_json(STATE_PATH)
    state = {"tickets": [], "audit": [], "mock_writes": []}
    seed_tickets = read_json(DATA_DIR / "sample_tickets.json")
    for seed in seed_tickets:
        _add_ticket(state, seed["text"], knowledge_base, source="synthetic_demo")
    _save_state(state)
    return state


KNOWLEDGE_BASE = read_json(DATA_DIR / "knowledge_base.json")
EVALUATION_CASES = read_json(DATA_DIR / "evaluation_cases.json")
STATE_LOCK = threading.RLock()
STATE = None


class ResolveDeskHandler(BaseHTTPRequestHandler):
    server_version = "ResolveDesk/1.0"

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
        encoded = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, encoded, "application/json; charset=utf-8")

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
        parsed = urlsplit(self.path)
        if parsed.path == "/api/state":
            with STATE_LOCK:
                self._json(200, {
                    "tickets": STATE["tickets"],
                    "audit": STATE["audit"],
                    "mock_writes": STATE["mock_writes"],
                    "knowledge_base": [{"id": doc["id"], "title": doc["title"], "source_ref": doc["source_ref"]} for doc in KNOWLEDGE_BASE],
                    "evaluation": evaluate_dataset(EVALUATION_CASES, KNOWLEDGE_BASE),
                })
            return
        if parsed.path == "/api/evaluation":
            self._json(200, evaluate_dataset(EVALUATION_CASES, KNOWLEDGE_BASE))
            return
        if parsed.path == "/api/audit":
            query = parse_qs(parsed.query)
            ticket_id = query.get("ticket_id", [None])[0]
            with STATE_LOCK:
                events = STATE["audit"] if not ticket_id else [event for event in STATE["audit"] if event["ticket_id"] == ticket_id]
                self._json(200, {"events": events})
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
        except OSError:
            self._send_bytes(404, b"Not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:
        try:
            body = self._body()
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
            return

        path = urlsplit(self.path).path.rstrip("/")
        with STATE_LOCK:
            if path == "/api/triage":
                text = body.get("text", "")
                if not isinstance(text, str) or not text.strip():
                    self._json(400, {"error": "Enter a support ticket before triage."})
                    return
                if len(text) > MAX_TICKET_CHARS:
                    self._json(400, {"error": "Ticket text must be 4,000 characters or fewer."})
                    return
                ticket = _add_ticket(STATE, text.strip(), KNOWLEDGE_BASE)
                _save_state(STATE)
                self._json(201, {"ticket": ticket})
                return

            match = re.fullmatch(r"/api/tickets/(RD-\d+)/(review|approve|reject)", path)
            if not match:
                self._json(404, {"error": "API route not found."})
                return
            ticket_id, action = match.groups()
            ticket = next((item for item in STATE["tickets"] if item["id"] == ticket_id), None)
            if ticket is None:
                self._json(404, {"error": "Ticket not found."})
                return

            if action == "review":
                if ticket["status"] != "needs_human_review":
                    self._json(409, {"error": "This ticket is not waiting for a human review."})
                    return
                reviewer = _clean_short(body.get("reviewer"), 80)
                note = _clean_short(body.get("note"), MAX_REVIEW_NOTE_CHARS)
                reply = body.get("reply", ticket["final_reply"])
                if not reviewer or not note or len(note) < 8:
                    self._json(400, {"error": "Enter a reviewer name and a review note of at least 8 characters."})
                    return
                if not isinstance(reply, str) or not reply.strip() or len(reply) > 6000:
                    self._json(400, {"error": "The reviewed reply must contain 1 to 6,000 characters."})
                    return
                ticket["human_reviewed"] = True
                ticket["reviewed_by"] = reviewer
                ticket["review_note"] = note
                ticket["final_reply"] = reply.strip()
                ticket["reply_origin"] = "human_reviewed"
                ticket["status"] = "awaiting_approval"
                _record(STATE, ticket_id, "human.review.completed", {
                    "reviewer": reviewer, "note": note, "reply": ticket["final_reply"],
                    "evidence_ids": [item["doc_id"] for item in ticket["evidence"]],
                    "decision": "ready_for_separate_approval",
                })
                _save_state(STATE)
                self._json(200, {"ticket": ticket})
                return

            if action == "approve":
                if ticket["status"] != "awaiting_approval":
                    self._json(409, {"error": "Resolve the required human review before approval." if ticket["needs_human"] else "This ticket is not waiting for approval."})
                    return
                if ticket["needs_human"] and not ticket["human_reviewed"]:
                    self._json(409, {"error": "A human review is required before this ticket can be written."})
                    return
                approver = _clean_short(body.get("approver"), 80)
                reply = body.get("reply", ticket["final_reply"])
                if not approver:
                    self._json(400, {"error": "Enter the approver name before writing to the mock system."})
                    return
                if not isinstance(reply, str) or not reply.strip() or len(reply) > 6000:
                    self._json(400, {"error": "The approved reply must contain 1 to 6,000 characters."})
                    return
                if reply.strip() != ticket["final_reply"]:
                    ticket["reply_origin"] = "human_edited_after_review" if ticket["human_reviewed"] else "human_edited_at_approval"
                ticket["final_reply"] = reply.strip()
                ticket["approved_by"] = approver
                ticket["approved_at"] = utc_now()
                ticket["status"] = "written_to_mock"
                ticket["mock_reference"] = "MOCK-" + ticket_id
                _record(STATE, ticket_id, "approval.granted", {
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
                STATE["mock_writes"].append(mock_entry)
                _append_jsonl(MOCK_SYSTEM_PATH, mock_entry)
                _record(STATE, ticket_id, "mock_ticket.written", {
                    "reference": ticket["mock_reference"], "destination": "local_mock_ticket_system",
                    "reply": ticket["final_reply"], "action": "written_after_human_approval",
                })
                _save_state(STATE)
                self._json(200, {"ticket": ticket, "mock_write": mock_entry})
                return

            if action == "reject":
                if ticket["status"] == "written_to_mock":
                    self._json(409, {"error": "A mock ticket was already written; this action cannot be reversed here."})
                    return
                reviewer = _clean_short(body.get("reviewer"), 80)
                reason = _clean_short(body.get("reason"), MAX_REVIEW_NOTE_CHARS)
                reply = body.get("reply", ticket["final_reply"])
                if not reviewer or not reason:
                    self._json(400, {"error": "Enter a reviewer name and a reason for rejecting this draft."})
                    return
                if not isinstance(reply, str) or not reply.strip() or len(reply) > 6000:
                    self._json(400, {"error": "The rejected reply must contain 1 to 6,000 characters."})
                    return
                ticket["final_reply"] = reply.strip()
                if ticket["final_reply"] != ticket["draft"]:
                    ticket["reply_origin"] = "human_edited_before_rejection"
                ticket["status"] = "rejected"
                ticket["reviewed_by"] = reviewer
                ticket["review_note"] = reason
                _record(STATE, ticket_id, "approval.rejected", {
                    "reviewer": reviewer, "reason": reason, "draft": ticket["draft"],
                    "reply": ticket["final_reply"], "reply_origin": ticket["reply_origin"],
                    "evidence_ids": [item["doc_id"] for item in ticket["evidence"]],
                    "mock_action": "not_written",
                })
                _save_state(STATE)
                self._json(200, {"ticket": ticket})
                return

    def log_message(self, format: str, *args) -> None:
        super().log_message(format, *args)


def _clean_short(value, max_chars: int) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value.strip())[:max_chars]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local ResolveDesk support triage demo.")
    parser.add_argument("--port", type=int, default=8000, help="Local HTTP port (default: 8000).")
    parser.add_argument("--eval", action="store_true", help="Evaluate the labeled synthetic examples and exit.")
    args = parser.parse_args()
    if args.eval:
        print(json.dumps(evaluate_dataset(EVALUATION_CASES, KNOWLEDGE_BASE), indent=2, ensure_ascii=False))
        return
    global STATE
    STATE = _load_state(KNOWLEDGE_BASE)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), ResolveDeskHandler)
    print("ResolveDesk demo: http://127.0.0.1:" + str(args.port))
    print("Local-only, synthetic demo data; no external ticket system or model is connected.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nResolveDesk stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
