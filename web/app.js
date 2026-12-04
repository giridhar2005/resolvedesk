"use strict";

const state = { data: null, selectedId: null, toastTimer: null, busy: false };
const $ = (selector, root = document) => root.querySelector(selector);
const esc = (value) => String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[ch]));

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "The request could not be completed.");
  return data;
}

function toast(message, isError = false) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.toggle("error", isError);
  node.classList.add("visible");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => node.classList.remove("visible"), 3100);
}

function activeTicket() {
  return state.data && state.data.tickets.find((ticket) => ticket.id === state.selectedId);
}

function prettyStatus(status) {
  return ({
    needs_human_review: "Needs human review",
    awaiting_approval: "Awaiting approval",
    written_to_mock: "Written to mock system",
    rejected: "Draft rejected",
  })[status] || status.replaceAll("_", " ");
}

function shortTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "just now";
  const minutes = Math.max(0, Math.floor((Date.now() - date.getTime()) / 60000));
  if (minutes < 1) return "now";
  if (minutes < 60) return minutes + "m";
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return hours + "h";
  return Math.floor(hours / 24) + "d";
}

function formatClock(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function renderQueue() {
  const tickets = [...state.data.tickets].sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  const waiting = tickets.filter((item) => item.status === "needs_human_review").length;
  const high = tickets.filter((item) => item.urgency === "high" && item.status !== "written_to_mock" && item.status !== "rejected").length;
  $("#queue-count").textContent = String(tickets.length);
  $("#queue-summary").innerHTML = "<div class=\"queue-stat\"><strong>" + tickets.length + "</strong><span>all tickets</span></div>" +
    "<div class=\"queue-stat\"><strong class=\"stat-review\">" + waiting + "</strong><span>need review</span></div>" +
    "<div class=\"queue-stat\"><strong class=\"stat-urgent\">" + high + "</strong><span>high urgency</span></div>";
  if (!tickets.length) {
    $("#queue").innerHTML = "<div class=\"audit-empty\">No tickets yet. Add one above.</div>";
    return;
  }
  $("#queue").innerHTML = tickets.map((ticket) => {
    const selected = ticket.id === state.selectedId ? " selected" : "";
    return "<button type=\"button\" class=\"ticket-row" + selected + "\" data-select-ticket=\"" + esc(ticket.id) + "\" aria-current=\"" + (ticket.id === state.selectedId ? "true" : "false") + "\">" +
      "<span class=\"ticket-row-top\"><span class=\"ticket-id\">" + esc(ticket.id) + "</span><span class=\"ticket-time\">" + esc(shortTime(ticket.created_at)) + "</span></span>" +
      "<span class=\"ticket-row-title\">" + esc(ticket.subject) + "</span>" +
      "<span class=\"ticket-row-meta\"><span class=\"ticket-row-topic\">" + esc(ticket.category_label) + "</span><span class=\"ticket-urgency urgency-" + esc(ticket.urgency) + "\">" + esc(ticket.urgency) + "</span></span>" +
      "<span class=\"ticket-row-status status-" + esc(ticket.status) + "\">" + esc(prettyStatus(ticket.status)) + "</span></button>";
  }).join("");
}

function renderEvidence(ticket) {
  if (!ticket.evidence.length) {
    return "<div class=\"no-evidence\">No approved source matched this ticket. The draft asks a person to confirm the next step.</div>";
  }
  return ticket.evidence.map((item, index) =>
    "<article class=\"evidence-card\"><div class=\"citation-number\">[" + (index + 1) + "]</div><div>" +
    "<div class=\"evidence-title-row\"><span class=\"evidence-title\">" + esc(item.title) + "</span><span class=\"evidence-score\">match " + Math.round(item.score * 100) + "%</span></div>" +
    "<p class=\"evidence-excerpt\">" + esc(item.excerpt) + "</p><div class=\"evidence-ref\">" + esc(item.source_ref) + " · matched: " + esc(item.matched_terms.join(", ")) + "</div></div></article>"
  ).join("");
}

function renderReview(ticket) {
  if (!ticket.needs_human) return "";
  if (ticket.human_reviewed) {
    return "<div class=\"review-card\"><h3><span>✓</span> Human review recorded</h3><p>Reviewed by <strong>" + esc(ticket.reviewed_by) + "</strong>. " + esc(ticket.review_note) + " The separate approval step is still required.</p></div>";
  }
  if (ticket.status !== "needs_human_review") return "";
  return "<form class=\"review-card\" id=\"review-form\"><h3><span>◉</span> Specialist review required</h3>" +
    "<p>Resolve the escalation first. The mock system stays untouched until a separate approval.</p>" +
    "<div class=\"review-inputs\"><label><span class=\"sr-only\">Reviewer name</span><input class=\"reviewer-input\" id=\"reviewer-name\" value=\"Support agent\" maxlength=\"80\" required></label>" +
    "<label><span class=\"sr-only\">Human review note</span><textarea class=\"review-note\" id=\"review-note\" maxlength=\"1000\" placeholder=\"What did you verify or change? (at least 8 characters)\" required></textarea></label></div>" +
    "<div class=\"review-footer\"><span class=\"review-hint\">Your review decision is added to the audit trail.</span><button class=\"button button-quiet\" type=\"submit\">Record human review <span aria-hidden=\"true\">→</span></button></div></form>";
}

function renderTicketDetail() {
  const ticket = activeTicket();
  if (!ticket) {
    $("#ticket-detail").innerHTML = "<div class=\"empty-state panel\"><div class=\"empty-mark\">R</div><h2>Choose a ticket to review</h2><p>Start with a sample in the queue or triage a new synthetic ticket above.</p></div>";
    return;
  }
  const isFinished = ticket.status === "written_to_mock" || ticket.status === "rejected";
  const canApprove = ticket.status === "awaiting_approval" && (!ticket.needs_human || ticket.human_reviewed);
  const statusClass = esc(ticket.status);
  const escalation = ticket.needs_human ? "<div class=\"escalation-box\"><div class=\"escalation-title\"><span>⚑</span> Hold for a person</div><ul class=\"escalation-list\">" + ticket.escalation_reasons.map((reason) => "<li>" + esc(reason) + "</li>").join("") + "</ul></div>" : "";
  const completion = ticket.status === "written_to_mock" ?
    "<div class=\"approval-complete\"><span class=\"approval-complete-icon\">✓</span><span>Approved by <strong>" + esc(ticket.approved_by) + "</strong> · local mock reference <strong>" + esc(ticket.mock_reference) + "</strong></span></div>" :
    ticket.status === "rejected" ? "<div class=\"approval-complete\"><span class=\"approval-complete-icon\">×</span><span>Draft rejected by <strong>" + esc(ticket.reviewed_by) + "</strong>; no mock ticket was written.</span></div>" : "";
  const approval = isFinished ? "" :
    "<div class=\"approval-row\"><div class=\"approval-copy\"><strong>Human approval</strong><span>One explicit action writes to the local mock system.</span></div>" +
    "<div class=\"approval-actions\"><label class=\"sr-only\" for=\"approver-name\">Approver name</label><input class=\"approve-name\" id=\"approver-name\" value=\"Support agent\" maxlength=\"80\" placeholder=\"Approver name\" " + (ticket.status === "needs_human_review" ? "disabled" : "") + ">" +
    "<button type=\"button\" data-action=\"approve\" class=\"button button-approve\" " + (canApprove ? "" : "disabled") + ">Approve &amp; write <span aria-hidden=\"true\">→</span></button>" +
    "<button type=\"button\" data-action=\"reject\" class=\"button button-reject\">Reject</button></div>" +
    "<div class=\"rejection-form\"><label class=\"sr-only\" for=\"reject-note\">Reason for rejecting draft</label><input id=\"reject-note\" class=\"rejection-note\" maxlength=\"1000\" placeholder=\"Reason if rejecting (required)\"></div>" +
    (!canApprove ? "<div class=\"approval-note\">" + (ticket.status === "needs_human_review" ? "A specialist review is required before approval." : "This ticket is not in the approval stage.") + "</div>" : "") + "</div>";

  $("#ticket-detail").innerHTML = "<article class=\"detail-card panel\"><div class=\"detail-main\"><div class=\"detail-topline\"><div><div class=\"ticket-kicker\"><span class=\"ticket-id\">" + esc(ticket.id) + "</span><span>·</span><span>Created " + esc(formatClock(ticket.created_at)) + "</span></div><h2 class=\"detail-title\">" + esc(ticket.subject) + "</h2></div><span class=\"status-badge " + statusClass + "\">" + esc(prettyStatus(ticket.status)) + "</span></div>" +
    "<div class=\"detail-meta\"><span class=\"meta-tag\">" + esc(ticket.category_label) + "</span><span class=\"ticket-urgency urgency-" + esc(ticket.urgency) + "\">" + esc(ticket.urgency) + " urgency</span><span class=\"meta-tag confidence-tag\">Route confidence " + Math.round(ticket.confidence * 100) + "%</span></div>" +
    "<div class=\"original-ticket\">" + esc(ticket.text) + "</div></div>" + escalation +
    "<section class=\"detail-section\"><div class=\"detail-section-heading\"><h3>Evidence from the demo knowledge base</h3><span class=\"evidence-count\">" + ticket.evidence.length + " SOURCE" + (ticket.evidence.length === 1 ? "" : "S") + "</span></div><div class=\"evidence-list\">" + renderEvidence(ticket) + "</div></section>" +
    "<section class=\"detail-section draft-section\"><div class=\"draft-label-row\"><label class=\"draft-label\" for=\"reply-text\">Reply draft</label><span class=\"draft-caption\">Editable before approval · cites [1] above</span></div><textarea id=\"reply-text\" class=\"reply-textarea\" maxlength=\"6000\" " + (isFinished ? "readonly" : "") + ">" + esc(ticket.final_reply || ticket.draft) + "</textarea></section>" +
    renderReview(ticket) + approval + completion + "</article>";
  if (ticket.status === "needs_human_review") {
    const reviewForm = $("#review-form");
    if (reviewForm) reviewForm.addEventListener("submit", submitReview);
  }
}

function eventContent(event) {
  const d = event.details || {};
  if (event.type === "ticket.received") return "Ticket text" + (d.ticket_text ? "<span class=\"audit-quote\">" + esc(d.ticket_text) + "</span>" : "");
  if (event.type === "triage.completed") return esc(d.topic) + " · " + esc(d.urgency) + " urgency · " + (d.needs_human ? "human review flagged" : "no escalation rule matched");
  if (event.type === "evidence.retrieved") return d.evidence && d.evidence.length ? d.evidence.map((item, index) => "[" + (index + 1) + "] " + esc(item.title) + " (" + esc(item.source_ref) + ")").join("<br>") : "No approved source matched.";
  if (event.type === "draft.created") return "Draft saved · approval pending<span class=\"audit-quote\">" + esc(d.draft) + "</span>";
  if (event.type === "human.review.completed") return "Reviewed by " + esc(d.reviewer) + " · " + esc(d.note) + (d.reply ? "<span class=\"audit-quote\">" + esc(d.reply) + "</span>" : "");
  if (event.type === "approval.granted") return "Approved by " + esc(d.approver) + (d.human_reviewed ? " after specialist review" : "") + "<span class=\"audit-quote\">" + esc(d.reply) + "</span>";
  if (event.type === "mock_ticket.written") return "Saved as " + esc(d.reference) + " in the local mock system.";
  if (event.type === "approval.rejected") return "Rejected by " + esc(d.reviewer) + " · " + esc(d.reason) + " · mock action not written." + (d.reply ? "<span class=\"audit-quote\">" + esc(d.reply) + "</span>" : "");
  return esc(JSON.stringify(d));
}

function eventTitle(type) {
  return ({
    "ticket.received": "Ticket received",
    "triage.completed": "Triage completed",
    "evidence.retrieved": "Evidence attached",
    "draft.created": "Reply drafted",
    "human.review.completed": "Human review completed",
    "approval.granted": "Approval recorded",
    "mock_ticket.written": "Mock action written",
    "approval.rejected": "Draft rejected",
  })[type] || type.replaceAll(".", " ");
}

function renderAudit() {
  const ticket = activeTicket();
  if (!ticket) {
    $("#audit-subtitle").textContent = "Choose a ticket to inspect its history.";
    $("#audit-list").innerHTML = "<div class=\"audit-empty\">Ticket events will appear here as the work moves from draft to decision.</div>";
    return;
  }
  const events = state.data.audit.filter((item) => item.ticket_id === ticket.id).slice().reverse();
  $("#audit-subtitle").textContent = ticket.id + " · " + events.length + " recorded events";
  $("#audit-list").innerHTML = events.length ? events.map((event) => {
    const eventClass = "event-" + event.type.replaceAll(".", "_");
    return "<article class=\"audit-event " + esc(eventClass) + "\"><span class=\"audit-event-marker\"></span><div class=\"audit-event-header\"><span class=\"audit-event-title\">" + esc(eventTitle(event.type)) + "</span><time class=\"audit-event-time\" datetime=\"" + esc(event.timestamp) + "\">" + esc(formatClock(event.timestamp)) + "</time></div><div class=\"audit-event-body\">" + eventContent(event) + "</div></article>";
  }).join("") : "<div class=\"audit-empty\">No events recorded.</div>";
}

function metricCard(label, data) {
  if (!data) return "";
  const rate = data.rate == null ? "—" : Math.round(data.rate * 100) + "%";
  let fraction = "";
  if (data.correct != null) fraction = data.correct + "/" + (data.total != null ? data.total : data.eligible);
  else if (data.supported != null) fraction = data.supported + "/" + data.eligible;
  else if (data.covered != null) fraction = data.covered + "/" + data.with_expected_source;
  else if (data.true_positive != null) fraction = data.true_positive + "/" + (data.true_positive + (data.false_negative || 0));
  return "<div class=\"metric-card\"><span class=\"metric-label\">" + esc(label) + "</span><div class=\"metric-value\">" + rate + " <small>" + esc(fraction) + "</small></div></div>";
}

function renderEvaluation() {
  if (!state.data || !state.data.evaluation) return;
  const evaluation = state.data.evaluation;
  const metrics = evaluation.metrics;
  $("#evaluation-metrics").innerHTML = [
    metricCard("Correct routing", metrics.routing_accuracy),
    metricCard("Urgency accuracy", metrics.urgency_accuracy),
    metricCard("Answers supported by source", metrics.supported_answer_rate),
    metricCard("Citation relevance", metrics.citation_relevance),
    metricCard("Citation coverage", metrics.citation_coverage),
    metricCard("Escalation recall", metrics.escalation_recall),
  ].join("");
  const rows = evaluation.cases.map((item) => {
    const routeOk = item.topic_correct;
    const urgencyOk = item.urgency_correct;
    const escalationOk = item.escalation_correct;
    const citationsOk = item.citation_relevant && item.citation_coverage;
    const answerOk = item.answer_supported;
    return "<tr><td>" + esc(item.id) + "</td><td class=\"" + (routeOk ? "case-ok" : "case-miss") + "\">" + (routeOk ? "✓ " : "× ") + esc(item.predicted_topic) + "</td><td class=\"" + (urgencyOk ? "case-ok" : "case-miss") + "\">" + (urgencyOk ? "✓ " : "× ") + esc(item.predicted_urgency) + "</td><td class=\"" + (citationsOk ? "case-ok" : "case-miss") + "\">" + (citationsOk ? "✓" : "×") + "</td><td class=\"" + (escalationOk ? "case-ok" : "case-miss") + "\">" + (escalationOk ? "✓" : "×") + "</td><td class=\"" + (answerOk ? "case-ok" : "case-miss") + "\">" + (answerOk ? "✓" : "×") + "</td></tr>";
  }).join("");
  $("#evaluation-detail").innerHTML = "<p class=\"eval-disclosure\">" + esc(evaluation.dataset_note) + " Citation relevance checks that the cited source matches the labeled source; coverage checks that the expected source was retrieved. Escalation precision: " + Math.round((metrics.escalation_precision.rate || 0) * 100) + "% (" + metrics.escalation_precision.true_positive + "/" + (metrics.escalation_precision.true_positive + metrics.escalation_precision.false_positive) + ").</p><div class=\"case-table-wrap\"><table class=\"case-table\"><thead><tr><th>Case</th><th>Route</th><th>Urgency</th><th>Citation</th><th>Escalation</th><th>Supported</th></tr></thead><tbody>" + rows + "</tbody></table></div>";
}

function render() {
  if (!state.data) return;
  if (!state.selectedId || !state.data.tickets.some((ticket) => ticket.id === state.selectedId)) {
    state.selectedId = state.data.tickets.length ? state.data.tickets[0].id : null;
  }
  renderQueue();
  renderTicketDetail();
  renderAudit();
  renderEvaluation();
}

async function loadState(selectId) {
  const data = await api("/api/state");
  state.data = data;
  if (selectId) state.selectedId = selectId;
  render();
}

async function mutate(action) {
  if (state.busy) return;
  state.busy = true;
  try {
    await action();
  } catch (error) {
    toast(error.message || "Something went wrong.", true);
  } finally {
    state.busy = false;
  }
}

async function submitReview(event) {
  event.preventDefault();
  const ticket = activeTicket();
  if (!ticket) return;
  await mutate(async () => {
    const result = await api("/api/tickets/" + encodeURIComponent(ticket.id) + "/review", {
      method: "POST",
      body: JSON.stringify({
        reviewer: $("#reviewer-name").value,
        note: $("#review-note").value,
        reply: $("#reply-text").value,
      }),
    });
    await loadState(result.ticket.id);
    toast("Human review saved. Approve separately to write to the mock system.");
  });
}

async function approveTicket() {
  const ticket = activeTicket();
  if (!ticket) return;
  await mutate(async () => {
    const result = await api("/api/tickets/" + encodeURIComponent(ticket.id) + "/approve", {
      method: "POST",
      body: JSON.stringify({ approver: $("#approver-name").value, reply: $("#reply-text").value }),
    });
    await loadState(result.ticket.id);
    toast("Approved and written to the local mock ticket system.");
  });
}

async function rejectTicket() {
  const ticket = activeTicket();
  if (!ticket) return;
  await mutate(async () => {
    const result = await api("/api/tickets/" + encodeURIComponent(ticket.id) + "/reject", {
      method: "POST",
      body: JSON.stringify({ reviewer: $("#approver-name") ? $("#approver-name").value : "Support agent", reason: $("#reject-note").value, reply: $("#reply-text").value }),
    });
    await loadState(result.ticket.id);
    toast("Draft rejected. No mock ticket was written.");
  });
}

$("#intake-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = $("#ticket-input");
  const text = input.value.trim();
  if (!text) return;
  await mutate(async () => {
    const result = await api("/api/triage", { method: "POST", body: JSON.stringify({ text }) });
    input.value = "";
    $("#char-count").textContent = "0 / 4,000";
    await loadState(result.ticket.id);
    toast(result.ticket.needs_human ? "Triage complete. This case is held for a person." : "Triage complete. Review the evidence and draft.");
  });
});

$("#ticket-input").addEventListener("input", (event) => {
  $("#char-count").textContent = event.target.value.length.toLocaleString() + " / 4,000";
});

$("#sample-button").addEventListener("click", () => {
  $("#ticket-input").value = "The return label is missing and the item arrived last week. Can you tell me where to find the return instructions?";
  $("#ticket-input").dispatchEvent(new Event("input", { bubbles: true }));
  $("#ticket-input").focus();
});

$("#refresh-button").addEventListener("click", () => mutate(async () => {
  await loadState();
  toast("Queue refreshed.");
}));

document.body.addEventListener("click", (event) => {
  const selectButton = event.target.closest("[data-select-ticket]");
  if (selectButton) {
    state.selectedId = selectButton.dataset.selectTicket;
    render();
    return;
  }
  const actionButton = event.target.closest("[data-action]");
  if (!actionButton || actionButton.disabled) return;
  if (actionButton.dataset.action === "approve") approveTicket();
  if (actionButton.dataset.action === "reject") rejectTicket();
});

$("#eval-toggle").addEventListener("click", (event) => {
  const detail = $("#evaluation-detail");
  const expanded = event.currentTarget.getAttribute("aria-expanded") === "true";
  detail.hidden = expanded;
  event.currentTarget.setAttribute("aria-expanded", String(!expanded));
  event.currentTarget.innerHTML = expanded ? "View details <span>⌄</span>" : "Hide details <span>⌃</span>";
});

loadState().catch((error) => {
  $("#queue").innerHTML = "<div class=\"audit-empty\">Could not load the local demo: " + esc(error.message) + "</div>";
  $("#ticket-detail").innerHTML = "<div class=\"empty-state panel\"><div class=\"empty-mark\">!</div><h2>Start the local server</h2><p>From the project folder, run <code>python3 server.py</code>, then reload this page.</p></div>";
  $("#evaluation-metrics").innerHTML = "";
  toast("Local API did not respond. Start server.py and refresh.", true);
});
