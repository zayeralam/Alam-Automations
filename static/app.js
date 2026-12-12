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

$("#new-conversation").addEventListener("click", () => $("#new-dialog").showModal());
$("#new-dialog").querySelector("[data-close]").addEventListener("click", () => $("#new-dialog").close());
$("#conversation-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#conversation-error").textContent = "";
  const form = new FormData(event.currentTarget);
  try {
    const item = await request("/conversations", { method: "POST", body: JSON.stringify({
      customer_name: form.get("customer_name"), message: form.get("message")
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
