"use strict";

const $ = (selector) => document.querySelector(selector);
const state = {
  data: null, view: "inbox", selected: null, tab: "reply",
  filter: "all", query: "", rejecting: false, busy: false, edits: new Map(),
};
const labels = {
  needs_human_review: "Needs review", awaiting_approval: "Ready for approval",
  written_to_mock: "Approved", rejected: "Rejected",
};
const eventLabels = {
  "ticket.received": "Ticket received", "triage.completed": "Routing decision",
  "evidence.retrieved": "Policy evidence retrieved", "draft.created": "Reply drafted",
  "human.review.completed": "Specialist review completed", "approval.granted": "Approval recorded",
  "mock_ticket.written": "Reply written to local mock system", "approval.rejected": "Draft rejected",
};
const icons = {
  inbox: "M3 13l3-8h12l3 8v6H3z M3 13h5l2 3h4l2-3h5",
  chart: "M4 4v15h16 M8 15v-4 M13 15V6 M18 15V9",
  book: "M12 6c-3-2-6-2-9-1v13c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1z M12 6v13",
  refresh: "M19 10a7 7 0 0 0-12-4L4 9 M4 4v5h5 M5 14a7 7 0 0 0 12 4l3-3 M20 20v-5h-5",
  plus: "M12 5v14 M5 12h14", arrow: "M4 12h15 M13 6l6 6-6 6", close: "M6 6l12 12 M18 6L6 18",
  search: "M16 16l5 5 M18 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0",
  review: "M12 3l8 3v5c0 5-4 8-8 10-4-2-8-5-8-10V6z M12 8v5 M12 16h.01",
  ready: "M5 4h14v15H5z M8 9h8 M8 13h5", closed: "M5 12l4 4 10-10",
  filter: "M4 6h16 M7 11h10 M10 16h4", edit: "M14 6l4 4 M4 20l5-1 12-12-4-4L5 15z",
  history: "M3 9h5 M3 4v5 M4 9a8 8 0 1 1 0 7 M12 7v5l3 2",
};
function icon(key) {
  return '<svg class="ico" aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round"><path d="' + icons[key] + '"/></svg>';
}
document.querySelectorAll("[data-icon]").forEach((node) => { node.innerHTML = icon(node.dataset.icon); });

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (s) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[s]));
}
function time(value, full = false) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return full ? date.toLocaleString() : date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}
async function api(path, body, key) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const response = await fetch(path, body === undefined ? { headers } : {
    method: "POST", headers, body: JSON.stringify(body),
  });
  let result;
  try { result = await response.json(); }
  catch (_) { throw new Error("The local server returned an unreadable response. Refresh before retrying."); }
  if (!response.ok) {
    const error = new Error(result.error || "Could not complete the request.");
    error.code = result.code;
    throw error;
  }
  return result;
}
let noticeTimer;
function notify(message) {
  clearTimeout(noticeTimer);
  $("#toast").textContent = message;
  noticeTimer = setTimeout(() => { $("#toast").textContent = ""; }, 4500);
}
function showError(message = "") {
  $("#error").textContent = message;
  $("#error").hidden = !message;
}
function isClosed(ticket) { return ["written_to_mock", "rejected"].includes(ticket.status); }
function active() { return state.data?.tickets.find((ticket) => ticket.id === state.selected); }
function ticketEvents(id) { return state.data.audit.filter((event) => event.ticket_id === id); }
function filteredTickets() {
  const matches = (ticket) => state.filter === "all" || ticket.status === state.filter || (state.filter === "closed" && isClosed(ticket));
  const search = state.query.toLowerCase().trim();
  const priority = { high: 0, medium: 1, low: 2 };
  return state.data.tickets.filter((ticket) => matches(ticket) && [ticket.id, ticket.text, ticket.category_label].some((v) => v.toLowerCase().includes(search)))
    .sort((a, b) => Number(isClosed(a)) - Number(isClosed(b)) || priority[a.urgency] - priority[b.urgency] || b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id));
}
function badge(status) {
  return '<span class="badge ' + esc(status) + '">' + esc(labels[status] || status) + '</span>';
}
function selectTicket(id) {
  if (id !== state.selected) {
    state.selected = id;
    state.tab = "reply";
    state.rejecting = false;
  }
}
function renderSummary() {
  const tickets = state.data.tickets;
  const metrics = [
    ["All tickets", tickets.length, "all", "inbox", "all"],
    ["Needs review", tickets.filter((t) => t.status === "needs_human_review").length, "needs_human_review", "review", "review"],
    ["Ready for approval", tickets.filter((t) => t.status === "awaiting_approval").length, "awaiting_approval", "ready", "ready"],
    ["Closed", tickets.filter(isClosed).length, "closed", "closed", "closed"],
  ];
  $("#summary").innerHTML = metrics.map(([label, count, filter, symbol, tone]) =>
    '<button type="button" data-filter="' + filter + '" aria-pressed="' + (filter === state.filter) + '"><span class="metric-label">' + label + '</span><strong class="metric-value">' + count + '</strong><span class="metric-icon tone-' + tone + '">' + icon(symbol) + "</span></button>"
  ).join("");
}
function renderQueue() {
  const tickets = filteredTickets();
  if (!tickets.some((t) => t.id === state.selected)) selectTicket(tickets[0]?.id || null);
  $("#filter").value = state.filter;
  $("#queue-count").textContent = tickets.length;
  $("#queue").innerHTML = tickets.length ? tickets.map((t) =>
    '<button class="queue-item" type="button" data-ticket="' + esc(t.id) + '" aria-current="' + (t.id === state.selected) + '">' +
    '<span class="queue-top"><span>' + esc(t.id) + '</span><span class="urgency ' + esc(t.urgency) + '">' + esc(t.urgency) + '</span></span>' +
    '<span class="queue-subject">' + esc(t.subject) + '</span><span class="queue-foot">' + badge(t.status) + '</span></button>'
  ).join("") : '<p class="empty">No tickets match these filters.</p>';
}
function rememberEdit(target) {
  const ticket = active();
  if (!ticket || !target.dataset.field) return;
  let edits = state.edits.get(ticket.id);
  if (!edits || edits.version !== ticket.version) edits = { version: ticket.version };
  edits[target.dataset.field] = target.value;
  state.edits.set(ticket.id, edits);
}
function renderSources(ticket) {
  if (!ticket.evidence.length) return '<p class="evidence-card">The knowledge base has no matching passage for this request.</p>';
  return ticket.evidence.map((item, index) =>
    '<article class="evidence-card"><span class="ref">[' + (index + 1) + '] ' + esc(item.doc_id) + '</span><strong>' + esc(item.title) + '</strong><p>' + esc(item.excerpt) +
    '</p><details><summary>Match details</summary><p>' + esc(item.source_ref) + '</p><p>Matched terms: ' + esc(item.matched_terms.join(", ")) + '</p></details></article>'
  ).join("");
}
function renderDecision(ticket, edits) {
  if (isClosed(ticket)) {
    const receipt = ticket.status === "written_to_mock" ? 'Approved by ' + esc(ticket.approved_by) + ' · ' + esc(ticket.mock_reference) : 'Rejected by ' + esc(ticket.reviewed_by) + ' · ' + esc(ticket.review_note);
    return '<div class="decision"><div class="receipt"><strong>' + icon("closed") + (ticket.status === "written_to_mock" ? "Local mock write recorded" : "Draft rejected") + '</strong><p>' + receipt + '</p></div></div>';
  }
  const needsReview = ticket.status === "needs_human_review";
  const action = state.rejecting ? "reject" : needsReview ? "review" : "approve";
  const title = { review: "Specialist review", approve: "Approval", reject: "Reject draft" }[action];
  const actionLabel = { review: "Record review", approve: "Approve &amp; write", reject: "Confirm rejection" }[action];
  const note = state.rejecting ? '<label>Rejection reason<input id="reject-note" data-field="reason" type="text" value="' + esc(edits.reason) + '" required maxlength="1000"></label>' :
    needsReview ? '<label>Review note<input id="review-note" data-field="note" type="text" value="' + esc(edits.note) + '" required minlength="8" maxlength="1000" placeholder="What did you verify?"></label>' : "";
  return '<form class="decision" id="decision-form" data-decision="' + action + '"><div class="decision-title"><h3>' + title + '</h3><small>' +
    (action === "approve" ? "Destination · Local mock system" : action === "review" ? "Approval follows this review" : "Closes this ticket") + '</small></div>' +
    '<div class="decision-fields"><label>' + (action === "approve" ? "Approver" : "Reviewer") + '<input type="text" id="' + (action === "approve" ? "approver-name" : "reviewer-name") + '" data-field="actor" value="' + esc(edits.actor ?? "Support agent") + '" maxlength="80" required></label>' + note + '</div>' +
    '<div class="controls"><button type="submit" data-action="' + action + '" class="' + (state.rejecting ? "reject-button" : "primary") + '">' + actionLabel + icon("arrow") +
    '</button><button type="button" class="text-button" id="reject-toggle">' + (state.rejecting ? "Cancel rejection" : "Reject draft") + '</button></div></form>';
}
function renderReply(t) {
  const edits = state.edits.get(t.id);
  const fields = edits?.version === t.version ? edits : {};
  const review = t.status === "needs_human_review" ?
    '<div class="callout"><strong>' + icon("review") + 'Specialist review required</strong><ul>' + t.escalation_reasons.map((s) => '<li>' + esc(s) + '</li>').join("") + '</ul></div>' :
    t.human_reviewed && t.status === "awaiting_approval" ? '<div class="receipt"><strong>' + icon("closed") + 'Reviewed by ' + esc(t.reviewed_by) + '</strong><p>' + esc(t.review_note) + '</p></div>' : "";
  return '<div class="detail-body">' + review + '<div class="work-area"><section><div class="draft-head"><h3 class="small-title"><label for="reply-text">Reply draft</label></h3>' + icon("edit") +
    '</div><textarea class="draft-text" id="reply-text" data-field="reply" required maxlength="6000" ' + (isClosed(t) ? "readonly" : "") + '>' + esc(fields.reply ?? t.final_reply ?? t.draft) +
    '</textarea><p class="note">' + (isClosed(t) ? 'Final recorded reply' : 'Edits are recorded when you submit a decision.') + '</p></section>' +
    '<section><div class="source-head"><h3 class="small-title">' + icon("book") + 'Policy evidence</h3><span class="count">' + t.evidence.length + '</span></div>' + renderSources(t) +
    '</section></div></div>' + renderDecision(t, fields);
}
function renderActivity(events) {
  return '<div class="detail-body"><ol class="timeline">' + [...events].reverse().map((event) =>
    '<li><details><summary>' + esc(eventLabels[event.type] || event.type) + '<time datetime="' + esc(event.timestamp) + '">' + esc(time(event.timestamp, true)) +
    '</time></summary><pre>' + esc(JSON.stringify(event.details, null, 2)) + '</pre></details></li>'
  ).join("") + '</ol></div>';
}
function renderDetail() {
  const ticket = active();
  if (!ticket) {
    $("#ticket-detail").innerHTML = '<p class="empty">Select another queue filter or create a ticket to begin.</p>';
    return;
  }
  const events = ticketEvents(ticket.id);
  const ranking = Object.entries(ticket.topic_scores || {}).filter(([, score]) => score > 0).sort((a, b) => b[1] - a[1]).slice(0, 2);
  const matched = ranking.length ? ranking.map(([topic, score]) => esc(topic.replace(/_/g, " ")) + " · " + score).join("; ") : "No topic phrase matched";
  $("#ticket-detail").innerHTML = '<header class="detail-header"><div class="detail-top"><div class="ticket-line"><strong>' + esc(ticket.id) + '</strong><span>·</span><time datetime="' + esc(ticket.created_at) + '">' + esc(time(ticket.created_at, true)) +
    '</time></div>' + badge(ticket.status) + '</div><h2>' + esc(ticket.category_label) + '</h2><span class="urgency ' + esc(ticket.urgency) + '">' + esc(ticket.urgency) +
    ' urgency</span><p class="classification-note">' + esc(ticket.urgency_reason) + '</p><details class="rule-details"><summary>Why this route?</summary><p>Rule-match score: ' + esc(ticket.confidence) + ' · heuristic, not a probability.</p><p>Matched topics: ' + matched + '</p></details><blockquote class="customer" aria-label="Customer request">' + esc(ticket.text) + '</blockquote></header>' +
    '<div class="tabs" role="group" aria-label="Ticket view"><button data-tab="reply" aria-pressed="' + (state.tab === "reply") + '">Review workspace</button><button data-tab="activity" aria-pressed="' + (state.tab === "activity") + '">' + icon("history") + 'Activity <span class="count">' + events.length + '</span></button></div>' +
    (state.tab === "reply" ? renderReply(ticket) : renderActivity(events));
}

function renderEvaluation(report) {
  const m = report.metrics;
  const metric = (key) => m[key]?.rate == null ? "n/a" : Math.round(m[key].rate * 100) + "%";
  const counts = (key) => {
    const value = m[key] || {};
    if (value.supported !== undefined) return value.supported + "/" + value.eligible;
    if (value.correct !== undefined) return value.correct + "/" + (value.eligible ?? value.total);
    return value.eligible !== undefined ? value.supported + "/" + value.eligible :
      value.with_expected_source !== undefined ? value.covered + "/" + value.with_expected_source :
      value.true_positive !== undefined ? value.true_positive + "/" + (value.true_positive + (key === "escalation_precision" ? value.false_positive : value.false_negative)) :
      value.correct + "/" + value.total;
  };
  const cards = [
    ["Topic routing", "routing_accuracy"], ["Urgency", "urgency_accuracy"],
    ["Supported answers", "supported_answer_rate"], ["Citation relevance", "citation_relevance"],
    ["Citation coverage", "citation_coverage"], ["Escalation precision", "escalation_precision"],
    ["Escalation recall", "escalation_recall"],
  ];
  const misses = report.cases.filter((item) => !item.topic_correct || !item.urgency_correct || !item.escalation_correct ||
    !item.citation_relevant || !item.citation_coverage || !item.answer_supported);
  $("#view-evaluation").innerHTML = '<div class="results">' + cards.map(([label, key]) =>
    '<article class="result-card"><span>' + esc(label) + '</span><strong>' + esc(metric(key)) + '</strong><small>' + esc(counts(key)) + ' labeled cases</small></article>'
  ).join("") + '</div><section class="panel eval-cases"><h2>Labeled evaluation</h2><p class="muted">' + esc(report.dataset_note) + ' ' + report.case_count + ' synthetic development examples.</p>' +
    '<div class="table-wrap"><table><thead><tr><th>Case</th><th>Expected topic</th><th>Predicted</th><th>Urgency</th><th>Review</th><th>Source support</th></tr></thead><tbody>' +
    report.cases.map((item) => '<tr><td class="case-id">' + esc(item.id) + '</td><td>' + esc(item.expected_topic) + '</td><td class="' + (item.topic_correct ? 'pass' : 'miss') + '">' + esc(item.predicted_topic) + '</td>' +
      '<td class="' + (item.urgency_correct ? 'pass' : 'miss') + '">' + esc(item.predicted_urgency) + '</td><td class="' + (item.escalation_correct ? 'pass' : 'miss') + '">' + (item.predicted_escalation ? 'Review' : 'Routine') + '</td>' +
      '<td class="' + (item.answer_supported && item.citation_relevant && item.citation_coverage ? 'pass' : 'miss') + '">' +
      (item.expected_supported ? (item.answer_supported && item.citation_relevant && item.citation_coverage ? 'Supported and cited' : 'Miss') : (item.cited_sources?.length ? 'Unexpected claim' : 'Abstained')) + '</td></tr>'
    ).join("") + '</tbody></table></div><p class="note">' + misses.length + ' cases have at least one miss. These examples are not an independent holdout and do not establish real-world performance.</p></section>';
}
function renderLibrary(items, plugins) {
  $("#view-library").innerHTML = '<div class="library-grid">' + items.map((item) =>
    '<article class="library-card"><small>' + esc(item.id) + '</small><h3>' + esc(item.title) + '</h3><p>' + esc(item.excerpt || "Synthetic policy excerpt is available in the source record.") + '</p><p class="note">Source: ' + esc(item.source_ref) + '</p></article>'
  ).join("") + '</div><section class="panel plugin-panel"><div class="section-heading"><h2>Active plugins</h2><span class="count">' + plugins.length + '</span></div><div class="plugin-list">' + plugins.map((plugin) =>
    '<article><span class="tag">' + esc(plugin.kind) + '</span><strong>' + esc(plugin.name) + '</strong><small>v' + esc(plugin.version) + '</small><p>' + esc(plugin.description) + '</p></article>'
  ).join("") + '</div><p class="note">Plugins are trusted Python objects injected by the application owner. ResolveDesk does not load arbitrary files or credentials from disk.</p></section><p class="note">Synthetic policy examples only. Retrieval uses transparent local keyword rules; a human must verify applicability.</p>';
}
function render() {
  renderSummary();
  renderQueue();
  renderDetail();
  renderEvaluation(state.data.evaluation);
  renderLibrary(state.data.knowledge_base, state.data.plugins || []);
  const names = { inbox: "Inbox", evaluation: "Evaluation", library: "Policy library" };
  $("#crumb").textContent = names[state.view];
  $("#page-title").textContent = state.view === "inbox" ? "Operations inbox" : state.view === "evaluation" ? "Evaluation results" : "Policy library";
  $("#page-description").textContent = state.view === "inbox" ? "Review incoming requests, policy evidence and reply drafts." :
    state.view === "evaluation" ? "Inspect labeled synthetic examples, misses and benchmark limits." : "Browse the synthetic policy passages used to ground drafts.";
  $("#view-inbox").hidden = state.view !== "inbox";
  $("#view-evaluation").hidden = state.view !== "evaluation";
  $("#view-library").hidden = state.view !== "library";
  document.querySelectorAll("nav [data-view]").forEach((button) => {
    if (button.dataset.view === state.view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
}
async function loadState({ preserveError = false } = {}) {
  try {
    const data = await api("/api/state");
    state.data = data;
    render();
    if (!preserveError) showError("");
  } catch (error) {
    showError(error.message || "Could not load ResolveDesk. Check that the local server is running, then refresh.");
  }
}
function requestKey() {
  return globalThis.crypto?.randomUUID ? crypto.randomUUID() : "rd-" + Date.now() + "-" + Math.random().toString(16).slice(2);
}
async function submitDecision(form) {
  const ticket = active();
  if (!ticket || state.busy) return;
  const action = form.dataset.decision;
  const reply = $("#reply-text")?.value ?? ticket.final_reply;
  const body = { expected_version: ticket.version, reply };
  if (action === "review") {
    body.reviewer = $("#reviewer-name").value;
    body.note = $("#review-note").value;
  } else if (action === "approve") body.approver = $("#approver-name").value;
  else {
    body.reviewer = $("#reviewer-name")?.value || "Support agent";
    body.reason = $("#reject-note").value;
  }
  state.busy = true;
  const button = form.querySelector('[type="submit"]');
  button.disabled = true;
  button.textContent = action === "approve" ? "Writing to local mock…" : "Saving decision…";
  try {
    await api("/api/tickets/" + encodeURIComponent(ticket.id) + "/" + action, body, requestKey());
    state.edits.delete(ticket.id);
    await loadState();
    notify(action === "approve" ? "Approved reply recorded in the local mock system." : action === "review" ? "Specialist review recorded. Separate approval is still required." : "Draft rejected; no mock write was made.");
  } catch (error) {
    if (error.code === "version_conflict") await loadState({ preserveError: true });
    showError(error.message);
  } finally {
    state.busy = false;
    if (state.data) render();
  }
}

document.addEventListener("click", async (event) => {
  const target = event.target.closest("button");
  if (!target) return;
  if (target.dataset.view) {
    state.view = target.dataset.view;
    render();
  } else if (target.dataset.filter) {
    state.filter = target.dataset.filter;
    render();
  } else if (target.dataset.ticket) {
    selectTicket(target.dataset.ticket);
    renderQueue();
    renderDetail();
  } else if (target.dataset.tab) {
    state.tab = target.dataset.tab;
    renderDetail();
  } else if (target.id === "refresh-button") {
    await loadState();
    notify("Workspace refreshed.");
  } else if (target.id === "new-ticket") {
    $("#intake-error").textContent = "";
    $("#intake").showModal();
    $("#ticket-input").focus();
  } else if (target.id === "close-intake" || target.id === "cancel-intake") {
    $("#intake").close();
  } else if (target.id === "sample-button") {
    $("#ticket-input").value = "Where can I download a receipt for my last payment?";
    $("#char-count").textContent = $("#ticket-input").value.length + " / 4,000";
  } else if (target.id === "reject-toggle") {
    state.rejecting = !state.rejecting;
    renderDetail();
  }
});
document.addEventListener("input", (event) => {
  const target = event.target;
  if (target.id === "search") {
    state.query = target.value;
    renderQueue();
    renderDetail();
  } else if (target.id === "ticket-input") {
    $("#char-count").textContent = target.value.length.toLocaleString() + " / 4,000";
  } else if (target.dataset.field) rememberEdit(target);
});
$("#filter").addEventListener("change", (event) => {
  state.filter = event.target.value;
  render();
});
$("#ticket-detail").addEventListener("submit", (event) => {
  if (event.target.id === "decision-form") {
    event.preventDefault();
    submitDecision(event.target);
  }
});
$("#intake-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = $("#ticket-input").value.trim();
  if (text.length < 4) {
    $("#intake-error").textContent = "Enter at least 4 characters.";
    return;
  }
  const button = $("#triage-button");
  button.disabled = true;
  $("#intake-error").textContent = "";
  try {
    const result = await api("/api/triage", { text }, requestKey());
    state.filter = "all";
    state.selected = result.ticket.id;
    state.edits.clear();
    $("#intake").close();
    $("#intake-form").reset();
    $("#char-count").textContent = "0 / 4,000";
    await loadState();
    state.selected = result.ticket.id;
    render();
    notify("Ticket triaged. Check the review flag and evidence before proceeding.");
  } catch (error) {
    $("#intake-error").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
$("#intake").addEventListener("click", (event) => {
  if (event.target === $("#intake")) $("#intake").close();
});
loadState();
