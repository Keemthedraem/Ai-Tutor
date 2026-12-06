// AI Tutor chat page. Talks to the FastAPI server in app/main.py.

const $ = (s) => document.querySelector(s);
const els = {
  sessions: $("#sessions"), messages: $("#messages"), welcome: $("#welcome"), title: $("#title"),
  form: $("#composer"), input: $("#input"), send: $("#send"), newChat: $("#new-chat"),
  del: $("#delete"), menu: $("#menu"), sidebar: $("#sidebar"),
};

// Anonymous user ID for this browser: keeps each visitor's conversations separate
function getUserId() {
  let id = null;
  try { id = localStorage.getItem("tutor_user_id"); } catch {}
  if (!id) {
    id = "u_" + (crypto.randomUUID ? crypto.randomUUID().replaceAll("-", "") : Math.random().toString(36).slice(2) + Date.now());
    try { localStorage.setItem("tutor_user_id", id); } catch {}
  }
  return id;
}
const USER_ID = getUserId();
let current = null;   // current session id
let busy = false;

async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  let data = null;
  try { data = await res.json(); } catch {}
  if (!res.ok) {
    const detail = data && data.detail;
    throw new Error(typeof detail === "string" ? detail : "Request failed (" + res.status + ")");
  }
  return data;
}

function renderMarkdown(text) {
  if (window.marked && window.DOMPurify) return DOMPurify.sanitize(marked.parse(text));
  const div = document.createElement("div"); div.textContent = text; return div.innerHTML;
}

function addMessage(role, text) {
  els.welcome.hidden = true;
  const div = document.createElement("div");
  div.className = "msg " + role;
  if (role === "tutor") div.innerHTML = renderMarkdown(text); else div.textContent = text;
  els.messages.appendChild(div);
  els.messages.scrollTop = els.messages.scrollHeight;
  return div;
}

function clearMessages() {
  els.messages.querySelectorAll(".msg, .typing").forEach((n) => n.remove());
  els.welcome.hidden = false;
}

async function loadSessions() {
  const list = await api("/api/sessions?user_id=" + USER_ID);
  els.sessions.innerHTML = "";
  for (const s of list) {
    const row = document.createElement("div");
    row.className = "session-row" + (s.id === current ? " active" : "");
    const open = document.createElement("button");
    open.className = "session-open";
    open.textContent = s.title;
    open.title = s.title;
    open.onclick = () => openSession(s.id);
    const del = document.createElement("button");
    del.className = "session-delete";
    del.textContent = "×";
    del.title = "Delete conversation";
    del.setAttribute("aria-label", "Delete conversation: " + s.title);
    del.onclick = (e) => { e.stopPropagation(); deleteSession(s.id, s.title); };
    row.append(open, del);
    els.sessions.appendChild(row);
  }
  return list;
}

async function deleteSession(id, title) {
  if (!confirm(`Delete "${title}"? This can't be undone.`)) return;
  try {
    await api(`/api/sessions/${id}?user_id=${USER_ID}`, { method: "DELETE" });
  } catch (e) { addMessage("error", e.message); return; }
  if (id === current) {
    setCurrent(null);
    try { localStorage.removeItem("tutor_session_id"); } catch {}
    clearMessages(); els.title.textContent = "New conversation";
  }
  await loadSessions();
}

function setCurrent(id) {
  current = id;
  els.del.hidden = !id;
}

async function openSession(id) {
  setCurrent(id);
  try { localStorage.setItem("tutor_session_id", id); } catch {}
  els.sidebar.classList.remove("open");
  clearMessages();
  const data = await api(`/api/sessions/${id}?user_id=${USER_ID}`);
  els.title.textContent = data.title;
  data.messages.forEach((m) => addMessage(m.role, m.text));
  await loadSessions();
  els.input.focus();
}

async function newSession() {
  const s = await api("/api/sessions", { method: "POST", body: JSON.stringify({ user_id: USER_ID }) });
  await openSession(s.id);
}

async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  if (!current) await newSession();
  busy = true; els.send.disabled = true;
  els.input.value = ""; autosize();
  addMessage("user", text);
  const typing = document.createElement("div");
  typing.className = "typing";
  typing.innerHTML = "Tutor is thinking<span>.</span><span>.</span><span>.</span>";
  els.messages.appendChild(typing);
  els.messages.scrollTop = els.messages.scrollHeight;
  try {
    const data = await api("/api/chat", {
      method: "POST", body: JSON.stringify({ user_id: USER_ID, session_id: current, message: text }),
    });
    typing.remove();
    addMessage("tutor", data.reply);
    if (data.title) { els.title.textContent = data.title; loadSessions(); }
  } catch (err) {
    typing.remove();
    addMessage("error", err.message);
    els.input.value = text; autosize();
  } finally {
    busy = false; els.send.disabled = false; els.input.focus();
  }
}

function autosize() {
  els.input.style.height = "auto";
  els.input.style.height = Math.min(els.input.scrollHeight, 180) + "px";
}

els.form.addEventListener("submit", (e) => { e.preventDefault(); send(els.input.value); });
els.input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(els.input.value); }
});
els.input.addEventListener("input", autosize);
els.newChat.onclick = () => newSession().catch((e) => addMessage("error", e.message));
els.menu.onclick = () => els.sidebar.classList.toggle("open");
els.del.onclick = () => current && deleteSession(current, els.title.textContent);
document.querySelectorAll(".starters button").forEach((b) => (b.onclick = () => send(b.dataset.prompt)));

// Start: reopen the last conversation if there is one
setCurrent(null);
(async () => {
  try {
    const list = await loadSessions();
    let last = null;
    try { last = localStorage.getItem("tutor_session_id"); } catch {}
    if (last && list.some((s) => s.id === last)) await openSession(last);
  } catch (e) {
    addMessage("error", "Couldn't reach the server. If it was asleep, wait a few seconds and refresh.");
  }
})();
