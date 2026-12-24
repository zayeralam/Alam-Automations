const API = "/api";
const tokenKey = "alam_workspace_token";
let token = localStorage.getItem(tokenKey);
let conversations = [];
let activeConversationId = null;
let toastTimer;

const $ = (selector) => document.querySelector(selector);
const setupView = $("#setup-view");
const appView = $("#app-view");

function notify(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 2600);
}

async function request(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(API + path, { ...options, headers });
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401) {
      localStorage.removeItem(tokenKey);
      token = null;
      showSetup();
    }
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return data;
}

function showSetup() {
  setupView.classList.remove("hidden");
  appView.classList.add("hidden");
}

function showApp() {
  setupView.classList.add("hidden");
  appView.classList.remove("hidden");
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

async function loadWorkspace() {
  const data = await request("/workspace");
  $("#business-name").textContent = data.workspace.name;
  $("#business-description").textContent = data.workspace.description;
  showApp();
  await loadConversations();
}

async function loadConversations() {
  const data = await request("/conversations");
  conversations = data.items;
  $("#conversation-count").textContent = conversations.length;
  $("#list-total").textContent = `${conversations.length} conversations`;
  const list = $("#conversation-list");
  if (!conversations.length) {
    list.innerHTML = '<div class="empty">No conversations yet. Create a test conversation to try the receptionist.</div>';
    activeConversationId = null;
    renderEmptyChat();
    return;
  }
  list.innerHTML = conversations.map((item) => `
    <button class="conversation-item ${item.id === activeConversationId ? "selected" : ""}" data-id="${item.id}" type="button">
      <span class="conversation-top"><strong>${escapeHtml(item.customer_name)}</strong><span class="pill ${item.status}">${item.status === "needs_human" ? "Needs human" : item.status}</span></span>
      <span class="conversation-preview">${escapeHtml(item.channel)} · #${item.id}</span>
    </button>`).join("");
  list.querySelectorAll("[data-id]").forEach((button) => {
    button.addEventListener("click", () => openConversation(Number(button.dataset.id)));
  });
  if (activeConversationId && conversations.some((item) => item.id === activeConversationId)) {
    await openConversation(activeConversationId, false);
  } else {
    await openConversation(conversations[0].id, false);
  }
}

let activeSection = "conversations";

function setActiveSection(section) {
  activeSection = section;
  $("#inbox-layout").classList.toggle("hidden", section !== "conversations");
  $("#records-panel").classList.toggle("hidden", section === "conversations");
  $("#page-title").textContent = section === "appointments" ? "Appointments" : section === "audit" ? "AI audit logs" : section === "insights" ? "Daily Briefing" : "Conversations";
  $("#page-description").textContent = section === "appointments"
    ? "Review appointment and callback requests. Confirmations are always an operator decision."
    : section === "audit"
      ? "Inspect the actions the assistant requested and the application executed."
      : section === "insights"
        ? "A workspace-level view of conversations, handoffs, appointments, and knowledge gaps."
        : "Review incoming requests and take over whenever the assistant needs help.";
  document.querySelectorAll("[data-section]").forEach((button) => {
    button.classList.toggle("active", button.dataset.section === section);
  });
}

function renderRecordTable(headers, rows, emptyMessage) {
  if (!rows.length) return `<div class="empty">${escapeHtml(emptyMessage)}</div>`;
  return `
    <div class="records-table-wrap"><table class="records-table">
      <thead><tr>${headers.map((header) => `<th>${escapeHtml(header)}</th>`).join("")}</tr></thead>
      <tbody>${rows.join("")}</tbody>
    </table></div>`;
}

async function loadAppointments() {
  const data = await request("/appointments?limit=100");
  const holder = $("#records-panel");
  const rows = data.items.map((item) => `
    <tr>
      <td><strong>#${item.id}</strong><span class="table-sub">Conversation #${item.conversation_id}</span></td>
      <td>${escapeHtml(item.customer_name || "Customer")}</td>
      <td>${escapeHtml(item.service_name)}</td>
      <td>${escapeHtml(item.preferred_time)}</td>
      <td><span class="pill ${escapeHtml(item.status)}">${escapeHtml(item.status)}</span></td>
      <td>
        <div class="status-editor">
          <select data-status-for="${item.id}" aria-label="New status for appointment ${item.id}">
            <option value="pending" ${item.status === "pending" ? "selected" : ""}>Pending</option>
            <option value="confirmed" ${item.status === "confirmed" ? "selected" : ""}>Confirmed</option>
            <option value="cancelled" ${item.status === "cancelled" ? "selected" : ""}>Cancelled</option>
          </select>
          <button class="secondary" type="button" data-save-status="${item.id}">Save</button>
        </div>
      </td>
    </tr>`);
  holder.innerHTML = `
    <div class="records-heading"><div><strong>Appointment requests</strong><p class="muted small">${data.pagination.total_count} total · newest first</p></div><button class="secondary" id="refresh-records" type="button">Refresh</button></div>
    ${renderRecordTable(["Request", "Customer", "Service", "Preferred time", "Status", "Update"], rows, "No appointment requests have been captured yet.")}
  `;
  $("#refresh-records").addEventListener("click", () => loadAppointments().catch((error) => notify(error.message)));
  holder.querySelectorAll("[data-save-status]").forEach((button) => {
    button.addEventListener("click", async () => {
      const id = button.dataset.saveStatus;
      const status = holder.querySelector(`[data-status-for="${id}"]`).value;
      try {
        await request(`/appointments/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ status })
        });
        await loadAppointments();
        notify("Appointment status updated and audit logged.");
      } catch (error) {
        notify(error.message);
      }
    });
  });
}

async function loadDailyBriefing() {
  const data = await request("/insights/daily");
  const holder = $("#records-panel");
  const metrics = [
    ["Conversations", data.conversations.total],
    ["Auto-resolved", data.conversations.auto_resolved],
    ["Needs human", data.conversations.needs_human],
    ["Pending appointments", data.appointments.pending],
    ["Confirmed appointments", data.appointments.confirmed]
  ];
  const metricCards = metrics.map(([label, value]) =>
    '<article class="insight-card"><span>' + escapeHtml(label) + '</span><strong>' + (Number(value) || 0) + '</strong></article>'
  ).join("");
  const handoffRows = data.top_handoff_reasons.map((item) =>
    '<tr><td>' + escapeHtml(item.reason) + '</td><td>' + (Number(item.count) || 0) + '</td></tr>'
  );
  const suggestionRows = data.suggested_knowledge_additions.map((item) =>
    '<tr><td><strong>' + escapeHtml(item.suggested_title) + '</strong><span class="table-sub">Conversation #' + item.source_conversation_id + ' · ' + escapeHtml(item.customer_name) + '</span></td><td>' + escapeHtml(item.suggested_content) + '</td><td><span class="pill pending">Owner review</span></td></tr>'
  );
  holder.innerHTML =
    '<div class="records-heading"><div><strong>Daily Briefing</strong><p class="muted small">Generated ' + escapeHtml(new Date(data.generated_at).toLocaleString()) + '</p></div><button class="secondary" id="refresh-records" type="button">Refresh</button></div>' +
    '<div class="insight-grid">' + metricCards + '</div>' +
    '<div class="insight-section"><h2>Top handoff reasons</h2>' + renderRecordTable(["Reason", "Occurrences"], handoffRows, "No handoff reasons have been recorded yet.") + '</div>' +
    '<div class="insight-section"><h2>Suggested knowledge additions</h2><p class="muted small">Suggestions are based on operator replies. Review and approve them before adding them to business knowledge.</p>' + renderRecordTable(["Suggested topic", "Operator reply to review", "Status"], suggestionRows, "Operator replies will appear here as possible knowledge additions.") + '</div>' +
    '<p class="muted small">Operator-resolved conversations: ' + (Number(data.conversations.operator_resolved) || 0) + '. Automatic resolution is not enabled in this MVP.</p>';
  $("#refresh-records").addEventListener("click", () => loadDailyBriefing().catch((error) => notify(error.message)));
}
async function loadAuditLogs() {
  const data = await request("/audit-logs?limit=100");
  const rows = data.items.map((item) => {
    let payload = item.payload_json;
    try { payload = JSON.stringify(JSON.parse(item.payload_json), null, 2); } catch (_) {}
    return `
      <tr>
        <td><strong>${escapeHtml(item.action_name)}</strong><span class="table-sub">${item.conversation_id ? `Conversation #${item.conversation_id}` : "Workspace action"}</span></td>
        <td><code class="audit-payload">${escapeHtml(payload)}</code></td>
        <td>${escapeHtml(item.reason)}</td>
        <td>${escapeHtml(item.created_at)}</td>
      </tr>`;
  });
  $("#records-panel").innerHTML = `
    <div class="records-heading"><div><strong>Action history</strong><p class="muted small">${data.pagination.total_count} total · newest first</p></div><button class="secondary" id="refresh-records" type="button">Refresh</button></div>
    ${renderRecordTable(["Action", "Payload", "Reason", "Created"], rows, "No autonomous or operator actions have been logged yet.")}
  `;
  $("#refresh-records").addEventListener("click", () => loadAuditLogs().catch((error) => notify(error.message)));
}

$("#conversations-nav").addEventListener("click", () => {
  setActiveSection("conversations");
  loadConversations().catch((error) => notify(error.message));
});
$("#appointments-nav").addEventListener("click", async () => {
  setActiveSection("appointments");
  try { await loadAppointments(); } catch (error) { notify(error.message); }
});
$("#insights-nav").addEventListener("click", async () => {
  setActiveSection("insights");
  try { await loadDailyBriefing(); } catch (error) { notify(error.message); }
});
$("#audit-nav").addEventListener("click", async () => {
  setActiveSection("audit");
  try { await loadAuditLogs(); } catch (error) { notify(error.message); }
});

function renderEmptyChat() {
  $("#chat-panel").innerHTML = '<div class="empty chat-empty"><div class="empty-icon">✳</div><strong>Select a conversation</strong><span class="muted">Customer messages will appear here.</span></div>';
}

async function openConversation(id, refreshList = true) {
  activeConversationId = id;
  const item = await request(`/conversations/${id}`);
  $("#chat-panel").innerHTML = `
    <div class="chat-header">
      <div><strong>${escapeHtml(item.customer_name)}</strong><small>Web demo · Conversation #${item.id} · ${escapeHtml(item.status)}</small></div>
      ${item.status !== "resolved" ? '<button id="resolve-chat" class="secondary" type="button">Resolve</button>' : '<span class="pill resolved">Resolved</span>'}
    </div>
    <div class="messages" id="messages">${item.messages.map((message) => `
      <div class="message ${message.sender}">
        <span class="message-meta">${message.sender === "customer" ? "CUSTOMER" : message.sender === "assistant" ? "ASSISTANT · DEMO" : "BUSINESS TEAM"}</span>
        <div class="bubble">${escapeHtml(message.body)}</div>
      </div>`).join("")}</div>
    ${item.status !== "resolved" ? '<form id="reply-form" class="reply-form"><input name="message" required maxlength="4000" placeholder="Write a reply as the business team…" aria-label="Business reply"><button class="primary" type="submit">Reply</button></form>' : ""}
  `;
  const messages = $("#messages");
  if (messages) messages.scrollTop = messages.scrollHeight;
  $("#resolve-chat")?.addEventListener("click", async () => {
    try { await request(`/conversations/${id}/resolve`, { method: "POST" }); notify("Conversation resolved."); await loadConversations(); }
    catch (error) { notify(error.message); }
  });
  $("#reply-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await request(`/conversations/${id}/reply`, { method: "POST", body: JSON.stringify({ message: form.get("message") }) });
      await loadConversations();
    } catch (error) { notify(error.message); }
  });
  if (refreshList) await loadConversations();
}

$("#setup-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#setup-error").textContent = "";
  const form = new FormData(event.currentTarget);
  try {
    const data = await request("/setup", { method: "POST", body: JSON.stringify({
      business_name: form.get("business_name"), description: form.get("description")
    }) });
    token = data.access_token;
    localStorage.setItem(tokenKey, token);
    notify("Workspace created. Save your access token securely.");
    await loadWorkspace();
  } catch (error) { $("#setup-error").textContent = error.message; }
});

$("#new-conversation").addEventListener("click", async () => {
  const select = $("#existing-customer");
  select.innerHTML = '<option value="">New customer / not linked</option>';
  try {
    const data = await request("/customers?limit=100");
    data.items.forEach((customer) => {
      const option = document.createElement("option");
      option.value = customer.id;
      option.textContent = customer.name + (customer.external_handle ? " · " + customer.external_handle : "");
      select.appendChild(option);
    });
  } catch (error) {
    notify("Could not load existing customers: " + error.message);
  }
  $("#new-dialog").showModal();
});
$("#new-dialog").querySelector("[data-close]").addEventListener("click", () => $("#new-dialog").close());
$("#conversation-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#conversation-error").textContent = "";
  const form = new FormData(event.currentTarget);
  try {
    const item = await request("/conversations", { method: "POST", body: JSON.stringify({
      customer_name: form.get("customer_name"),
      message: form.get("message"),
      customer_id: form.get("customer_id") ? Number(form.get("customer_id")) : null
    }) });
    activeConversationId = item.id;
    $("#new-dialog").close();
    event.currentTarget.reset();
    await loadConversations();
    notify(item.status === "needs_human" ? "No verified answer. Human handoff flagged." : "Grounded demo response created.");
  } catch (error) { $("#conversation-error").textContent = error.message; }
});

$("#knowledge-nav").addEventListener("click", async () => {
  await loadKnowledge();
  $("#knowledge-dialog").showModal();
});
$("#knowledge-dialog").querySelector("[data-close]").addEventListener("click", () => $("#knowledge-dialog").close());

async function loadKnowledge() {
  const data = await request("/knowledge");
  const holder = $("#knowledge-items");
  holder.innerHTML = data.items.length ? data.items.map((item) => `
    <div class="knowledge-row"><span><strong>${escapeHtml(item.title)}</strong><br><span class="muted">${escapeHtml(item.content)}</span></span><button type="button" data-delete="${item.id}" aria-label="Delete ${escapeHtml(item.title)}">Delete</button></div>`).join("") : '<p class="muted small">No verified business information has been added yet.</p>';
  holder.querySelectorAll("[data-delete]").forEach((button) => button.addEventListener("click", async () => {
    try { await request(`/knowledge/${button.dataset.delete}`, { method: "DELETE" }); await loadKnowledge(); notify("Business information deleted."); }
    catch (error) { notify(error.message); }
  }));
}

$("#knowledge-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#knowledge-error").textContent = "";
  const form = new FormData(event.currentTarget);
  try {
    await request("/knowledge", { method: "POST", body: JSON.stringify({
      title: form.get("title"), content: form.get("content")
    }) });
    event.currentTarget.reset();
    await loadKnowledge();
    notify("Verified business information saved.");
  } catch (error) { $("#knowledge-error").textContent = error.message; }
});

$("#signout").addEventListener("click", () => {
  localStorage.removeItem(tokenKey);
  token = null;
  activeConversationId = null;
  showSetup();
  notify("This browser session forgot the workspace token.");
});

document.addEventListener("DOMContentLoaded", async () => {
  if (!token) return showSetup();
  try { await loadWorkspace(); }
  catch (error) { if (token) notify(error.message); }
});
