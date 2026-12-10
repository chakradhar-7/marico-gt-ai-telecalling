/* GT Sales Agent console: plain JS, no build step.
 * Voice engines:
 *   Sarvam (when the server has SARVAM_API_KEY): the mic is recorded with MediaRecorder, stopped
 *     automatically after a pause, and transcribed by Sarvam Saaras (language auto-detected);
 *     agent replies are spoken by Sarvam Bulbul. Audio goes through the server; the key never
 *     reaches the browser.
 *   Browser: Web Speech API (best in Chrome / Edge) for both directions.
 * Typed input and the suggested replies work everywhere. */
"use strict";

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => Array.from(el.querySelectorAll(sel));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const inr = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");
const human = (s) => String(s || "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const LOCALES = { Hindi: "hi-IN", Marathi: "mr-IN", Gujarati: "gu-IN", Tamil: "ta-IN", Telugu: "te-IN", Kannada: "kn-IN",
  Malayalam: "ml-IN", Bengali: "bn-IN", Assamese: "as-IN", Odia: "or-IN", English: "en-IN" };
// Sarvam list prices, INR per million tokens (introductory until the end of 2026), for the live cost meter.
const PRICE_INR = { "sarvam-105b": { in: 10, cached: 0.25, out: 25 }, "sarvam-105b-conversations": { in: 10, cached: 0.25, out: 25 } };

const ICON = {
  mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v1a7 7 0 0 0 14 0v-1"/><path d="M12 18v4"/></svg>',
  stop: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="7" y="7" width="10" height="10" rx="2"/></svg>',
  phone: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2z"/></svg>',
  send: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4 20-7z"/></svg>',
  speaker: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M19 5a10 10 0 0 1 0 14"/></svg>',
  chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 11.5a8.4 8.4 0 0 1-12.3 7.5L3 21l2-5.6A8.5 8.5 0 1 1 21 11.5z"/></svg>',
  sun: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
  moon: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
};

const state = {
  retailers: [], selected: null, detail: null, call: null, busy: false, listening: false, rec: null, pending: null,
  warnedVoice: {}, speech: { provider: "browser", tts_locales: [] }, recorder: null, audio: null, health: null,
  filter: "all", timeline: [], seen: 0, startedAt: null, timer: null, prevCart: {}, prevRecords: null,
  speakingIdx: null, boNew: 0, plan: null, planQ: "", planLang: "all", planWindow: null,
  channel: "voice",  // "voice": phone call; "text": typed chat, WhatsApp-style
};
const inChat = () => state.channel === "text";

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  let body = null;
  try { body = await res.json(); } catch (_) { /* empty body */ }
  if (!res.ok) {
    const msg = (body && (body.detail || body.message)) || res.statusText;
    const err = new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    err.status = res.status;
    throw err;
  }
  return body;
}

function banner(text, isError = false) {
  const b = $("#banner");
  if (!text) { b.classList.add("hidden"); return; }
  b.textContent = text;
  b.classList.toggle("error", isError);
  b.classList.remove("hidden");
}

function toast(text, tone = "info", icon = "•") {
  const el = document.createElement("div");
  el.className = `toast ${tone}`;
  el.innerHTML = `<span class="ic">${icon}</span><span>${esc(text)}</span>`;
  $("#toasts").appendChild(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 320); }, 4200);
}

function openModal(html) { $("#modal-body").innerHTML = html; $("#modal").classList.remove("hidden"); }
function closeModal() { $("#modal").classList.add("hidden"); }
$("#modal").onclick = (e) => { if (e.target.id === "modal" || e.target.classList.contains("modal-close")) closeModal(); };

const PALETTE = ["#2f62e9", "#0d9488", "#7c3aed", "#db2777", "#ea580c", "#0891b2", "#65a30d", "#9333ea", "#c2410c", "#4f46e5"];
function initials(name) {
  const w = String(name || "?").replace(/[^A-Za-z0-9 ]/g, " ").trim().split(/\s+/);
  return ((w[0] || "?")[0] + (w[1] ? w[1][0] : "")).toUpperCase();
}
function colorFor(key) { let h = 0; for (const c of String(key)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return PALETTE[h % PALETTE.length]; }
const avatar = (name, key, cls = "") => `<div class="avatar ${cls}" style="background:${colorFor(key || name)}">${esc(initials(name))}</div>`;
const persona = () => (state.health && state.health.persona) || "Asha";

/* ----------------------------------------------------------------- theme */
// The page head applies the saved or system theme before drawing; this keeps the button in step and saves a choice.
function storedTheme() { try { return localStorage.getItem("theme"); } catch (_) { return null; } }
function applyTheme(theme, save) {
  document.documentElement.setAttribute("data-theme", theme);
  if (save) { try { localStorage.setItem("theme", theme); } catch (_) { /* storage blocked */ } }
  const b = $("#theme-toggle");
  const label = theme === "dark" ? "Switch to light mode" : "Switch to dark mode";
  b.innerHTML = theme === "dark" ? ICON.sun : ICON.moon;
  b.title = label;
  b.setAttribute("aria-label", label);
}
$("#theme-toggle").onclick = () => applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark", true);
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
  if (!storedTheme()) applyTheme(e.matches ? "dark" : "light", false);  // follow the system until the user picks
});
applyTheme(document.documentElement.getAttribute("data-theme") || "light", false);

/* ------------------------------------------------------------------ tabs */
$$("#tabs button").forEach((btn) => { btn.onclick = () => showTab(btn.dataset.tab); });
function showTab(name) {
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  if (name === "plan") loadPlan();
  if (name === "backoffice") loadBackoffice();
}

/* ---------------------------------------------------------------- health */
async function loadHealth() {
  const h = await api("/api/health");
  state.health = h;
  state.speech = h.speech || state.speech;
  const provider = { sarvam: "Sarvam", gemini: "Gemini" }[h.agent_provider] || "Claude";
  const keyOk = h.credentials && h.credentials.configured;
  const voiceOk = state.speech.provider === "sarvam";
  const tip = `Language model: ${provider} ${h.agent_model}${keyOk ? "" : " (no API key)"}\n` +
    `Voice: ${voiceOk ? `Sarvam (${state.speech.stt}; ${state.speech.voice})` : "browser built-in"}\nBusiness date: ${h.as_of_date}`;
  $("#health").innerHTML = `<span class="hchip" title="${esc(tip)}"><span class="dot ${keyOk ? (voiceOk ? "" : "warn") : "off"}"></span>` +
    `${provider} <b>${esc(h.agent_model)}</b>${voiceOk ? "" : " · browser voice"}</span>`;
  const sarvamOpt = $('#opt-engine option[value="sarvam"]');
  if (!voiceOk) {
    sarvamOpt.disabled = true;
    sarvamOpt.textContent = "Sarvam (not configured)";
    $("#opt-engine").value = "browser";
  }
  updateVoiceSupport();
  if (!keyOk) banner(`No ${provider} API key found: ` + h.credentials.help, true);
}

/* ------------------------------------------------------------- retailers */
const FILTERS = [["all", "All"], ["due", "Due today"], ["notdue", "Not due"], ["dnc", "Do not call"]];
const kindOf = (r) => (r.do_not_call ? "dnc" : r.priority_rank ? "due" : "notdue");

async function loadRetailers() {
  state.retailers = await api("/api/retailers");
  state.retailers.sort((a, b) => (a.priority_rank || 999) - (b.priority_rank || 999) || a.retailer_id.localeCompare(b.retailer_id));
  renderRetailers();
}

function renderRetailers() {
  const q = $("#retailer-search").value.trim().toLowerCase();
  const matched = state.retailers.filter((r) => !q || [r.retailer_id, r.name, r.city, r.language, r.state].join(" ").toLowerCase().includes(q));
  const counts = { all: matched.length };
  for (const r of matched) counts[kindOf(r)] = (counts[kindOf(r)] || 0) + 1;
  $("#retailer-filters").innerHTML = FILTERS.map(([k, l]) =>
    `<button class="chip ${state.filter === k ? "active" : ""}" data-f="${k}">${l} <span class="n">${counts[k] || 0}</span></button>`).join("");
  $$("#retailer-filters .chip").forEach((b) => { b.onclick = () => { state.filter = b.dataset.f; renderRetailers(); }; });
  const list = matched.filter((r) => state.filter === "all" || kindOf(r) === state.filter);
  $("#retailer-count").textContent = `${list.length} of ${state.retailers.length}`;
  $("#retailer-list").innerHTML = list.map((r) => {
    let badge = `<span class="badge">not due</span>`;
    if (r.do_not_call) badge = `<span class="badge dnc">do not call</span>`;
    else if (r.plan_decision === "rep_callback") badge = `<span class="badge info">rep calls</span>`;
    else if (r.plan_decision === "callback") badge = `<span class="badge info">callback #${r.priority_rank}</span>`;
    else if (r.priority_rank) badge = `<span class="badge due">due #${r.priority_rank}</span>`;
    return `<div class="retailer-item ${state.selected === r.retailer_id ? "selected" : ""} ${kindOf(r)}" data-id="${r.retailer_id}" title="${esc(`${r.retailer_id} · calls ${r.window}`)}">
      ${avatar(r.name, r.retailer_id)}<div class="name">${esc(r.name)}</div>${badge}
      <div class="meta">${esc(r.city)} · ${esc(r.language)}</div></div>`;
  }).join("") || `<p class="muted small" style="padding:8px">No retailers match.</p>`;
  $$(".retailer-item").forEach((el) => { el.onclick = () => selectRetailer(el.dataset.id); });
}
$("#retailer-search").oninput = renderRetailers;

async function selectRetailer(id, script = null, autostart = false) {
  if (state.call && !state.call.ended) { banner("Hang up the current call before switching retailers."); return; }
  banner(null);
  stopAudio();
  state.selected = id;
  state.call = null;
  state.channel = "voice";
  state.timeline = [];
  renderRetailers();
  showTab("console");
  const d = await api("/api/retailers/" + id);
  state.detail = d;
  const r = d.retailer;
  $("#call-title").textContent = r.name;
  $("#call-sub").textContent = `${r.city}, ${r.state} · ${r.outlet_type} · ${r.retailer_id}`;
  $("#call-avatar").outerHTML = avatar(r.name, r.retailer_id, "lg").replace('class="avatar lg"', 'id="call-avatar" class="avatar lg"');
  $("#call-timer").classList.add("hidden");
  renderProfile(d);
  resetWorkspace();
  const blocked = d.plan.decision === "suppressed";
  setStatus(blocked ? "Do not call" : "Ready", blocked ? "blocked" : "idle");
  const note = $("#script-note");
  if (script) { note.innerHTML = `<b>Tester script:</b> ${esc(script)}`; note.classList.remove("hidden"); }
  else note.classList.add("hidden");
  if (blocked) state.timeline.push({ type: "sys", text: `${r.name} is on the do-not-call list (${d.plan.reasons.join("; ")}). The agent will not dial this number.` });
  setControls();
  if (blocked) { $("#btn-call").textContent = "Blocked: do not call"; }
  renderTranscript();
  if (autostart && !blocked) startCall();
}

function renderProfile(d) {
  const r = d.retailer, p = d.preferences, plan = d.plan, b = d.briefing;
  const decision = { call_today: "Call today", callback: "Callback today", not_due: "Not due", suppressed: "Do not call",
    rep_callback: "Representative calls today" }[plan.decision] || plan.decision;
  const tone = plan.decision === "suppressed" ? "bad" : plan.priority_rank ? "good" : "";
  const facts = [r.language, `calls ${p.window}`, `typical order ${inr(p.typical_order_value_inr)}`, `buys every ${p.purchase_frequency_days} days`];
  const lead = (b.lead_with || []).map((l) => `<li>${esc(l.product)}: suggest ${l.suggested_units} <span class="muted">(${esc(l.talking_point)})</span></li>`).join("");
  $("#profile").innerHTML = `
    <div class="facts-line"><span class="badge ${tone}">${esc(decision)}${plan.priority_rank ? " #" + plan.priority_rank : ""}</span>
      ${facts.map(esc).join('<span class="sep">·</span>')}</div>
    <details><summary>Details: why call today and what to suggest</summary>
      <div class="muted small">Distributor ${esc(r.distributor_id)} · ${esc(r.segment)} · brands ${esc(p.preferred_brands.join(", "))} · contact ${esc(r.contact_id)} (synthetic)${plan.next_call_date ? " · next call " + esc(plan.next_call_date) : ""}</div>
      <ul>${plan.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      ${lead ? `<div class="subhead">Suggest first</div><ul>${lead}</ul>` : ""}
      ${b.cross_sell.primary ? `<div class="subhead">One extra product to offer</div><ul><li>${esc(b.cross_sell.primary.product)}: ${esc(b.cross_sell.primary.reasons.join("; "))}</li></ul>` : ""}
    </details>`;
}

/* ------------------------------------------------------------------ call */
function setStatus(text, cls) {
  const el = $("#call-status");
  el.className = "call-status " + cls;
  $(".label", el).textContent = text;
}

function setControls() {
  const live = !!(state.call && !state.call.ended);
  const blocked = !!(state.detail && state.detail.plan.decision === "suppressed");
  const chat = inChat(), ended = !!(state.call && state.call.ended);
  $("#btn-call").classList.toggle("hidden", live);
  $("#btn-chat").classList.toggle("hidden", live || blocked);
  for (const id of ["#say-input", "#btn-send", "#btn-hangup"]) $(id).classList.toggle("hidden", !live);
  $("#btn-mic").classList.toggle("hidden", !live || chat);
  $("#btn-call").disabled = !state.selected || live || state.busy || blocked;
  $("#btn-chat").disabled = !state.selected || live || state.busy || blocked;
  if (!blocked) $("#btn-call").innerHTML = `${ICON.phone} ${ended && !chat ? "Call again" : "Start call"}`;
  $("#btn-chat").innerHTML = `${ICON.chat} ${ended && chat ? "Chat again" : "Text chat"}`;
  $("#btn-hangup").innerHTML = chat ? `${ICON.chat} End chat` : `${ICON.phone} Hang up`;
  $("#say-input").placeholder = chat ? "Type the retailer's message…" : "Type what the retailer says, or use the mic";
  $("#btn-hangup").disabled = !live;
  $("#say-input").disabled = !live || state.busy;
  $("#btn-send").disabled = !live || state.busy;
  $("#btn-mic").disabled = !live || state.busy || !(useSarvam() ? CAN_RECORD : SR);
  if (!$("#btn-send").innerHTML.includes("svg")) $("#btn-send").innerHTML = `${ICON.send} Send`;
  updateMic();
  renderQuickReplies();
}

function startTimer() {
  state.startedAt = Date.now();
  clearInterval(state.timer);
  $("#call-timer").classList.remove("hidden");
  tick();
  state.timer = setInterval(tick, 1000);
}
function elapsed() {
  if (!state.startedAt) return "00:00";
  const s = Math.floor((Date.now() - state.startedAt) / 1000);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}
function tick() { $("#call-timer").textContent = elapsed(); }
function stopTimer() { clearInterval(state.timer); state.timer = null; }

function addSystem(text) { state.timeline.push({ type: "sys", text }); renderTranscript(); }

/* Each turn: the retailer's words, then the agent's actions, then its reply. */
function absorbTurn(res) {
  const tr = res.transcript || [];
  const fresh = tr.slice(state.seen);
  state.seen = tr.length;
  const events = (res.turn_events || []).filter((e) => ["tool", "error", "system", "language"].includes(e.kind) && e.name !== "hang_up");
  fresh.filter((t) => t.speaker === "retailer").forEach((t) => state.timeline.push({ type: "msg", t }));
  if (events.length) state.timeline.push({ type: "acts", events });
  fresh.filter((t) => t.speaker === "agent").forEach((t) => state.timeline.push({ type: "msg", t }));
}

function msgHtml(t, idx, replay = true) {
  const isAgent = t.speaker === "agent";
  const name = isAgent ? `${persona()} · AI` : ((state.detail && state.detail.retailer.name) || "Retailer");
  const time = t.at ? t.at.slice(11, 16) : "";
  const conf = t.asr_confidence != null
    ? ` · <span class="${t.asr_confidence < 0.6 ? "asr-low" : ""}">ASR ${Number(t.asr_confidence).toFixed(2)}</span>` : "";
  const btn = isAgent && replay && !inChat() ? `<button class="ghost replay" data-replay="${idx}" title="Play again">${ICON.speaker}</button>` : "";
  const av = isAgent ? `<div class="avatar sm agent">${esc(persona()[0])}</div>` : avatar(name, state.selected || name, "sm");
  return `<div class="row ${t.speaker}">${av}<div class="msg ${t.speaker}" data-idx="${idx}">
    <div class="who">${esc(name)}${t.language ? " · " + esc(t.language) : ""}${time ? " · " + time : ""}${conf}
    <span class="eq"><i></i><i></i><i></i><i></i></span>${btn}</div>${esc(t.text)}</div></div>`;
}

function describe(e) {
  const i = e.input || {}, o = e.output || {};
  if (e.kind === "error") return { icon: "⚠️", text: human(e.name), tone: "bad", detail: o.message };
  if (e.kind === "language") return { icon: "🌐", text: `Language: ${i.from} → ${i.to}`, tone: "info" };
  if (e.kind === "system") {
    if (e.name === "opening_language_retry") return { icon: "🔁", text: `Opening rewritten in ${i.expected}`, tone: "info" };
    return { icon: "ℹ️", text: human(e.name), tone: "" };
  }
  if (!e.ok) return { icon: "⛔", text: `${human(e.name)}: ${human(o.error || "refused")}`, tone: "warn", detail: o.message };
  switch (e.name) {
    case "confirm_identity":
      if (i.status === "confirmed") return { icon: "🔓", text: "Identity confirmed · briefing released", tone: "good" };
      if (i.status === "wrong_person") return { icon: "🙅", text: "Wrong person · nothing disclosed", tone: "warn" };
      return { icon: "⏳", text: "Right person not available", tone: "warn" };
    case "search_products": return { icon: "🔍", text: `Searched “${i.query}”`, tone: "" };
    case "check_stock":
      return { icon: "📦", text: "Stock: " + (o.stock || []).map((s) => `${s.product || s.sku_id} ${s.available_units ?? "?"}`).join(", "), tone: "" };
    case "set_order_item": return { icon: "🛒", text: human(o.change || `${i.sku_id} × ${i.quantity_units}`), tone: "info", detail: o.stock_note };
    case "remove_order_item": return { icon: "➖", text: human(o.change || "Removed an item"), tone: "info" };
    case "get_order_summary":
      if (o.read_back_started === false) return { icon: "💡", text: "Cross-sell reminder before the read-back", tone: "" };
      return { icon: "📋", text: `Read-back · ${inr(o.cart && o.cart.order_value_inr)}`, tone: "info" };
    case "place_order": return { icon: "✅", text: `Order placed ${o.order_id || ""}`, tone: "good" };
    case "schedule_callback": return { icon: "📅", text: `Callback: ${i.when_text}${i.with_human_representative ? " (sales rep)" : ""}`, tone: "info" };
    case "log_complaint": return { icon: "🎫", text: `Complaint ticket: ${human(i.category)}`, tone: "warn" };
    case "escalate_to_human": return { icon: "🙋", text: `To a sales rep: ${human(i.reason)}`, tone: "warn" };
    case "record_do_not_call": return { icon: "🚫", text: "Do-not-call recorded", tone: "bad" };
    case "record_market_insight": return { icon: "💡", text: `Market insight: ${human(i.insight_type)}`, tone: "info" };
    case "end_call": return { icon: inChat() ? "💬" : "📞", text: `${inChat() ? "Chat" : "Call"} closed: ${human(i.outcome)}`, tone: "" };
    default: return { icon: "•", text: human(e.name), tone: "" };
  }
}

const OUTCOMES = {
  order_placed: ["✅", "Order placed"], no_order_callback_scheduled: ["📅", "Callback scheduled"],
  no_order_not_interested: ["🙅", "Not interested today"], no_order_stocked_up: ["📦", "Stocked up, no order today"],
  escalated_to_human: ["🙋", "Handed to a sales representative"], wrong_person: ["☎️", "Wrong number"],
  do_not_call: ["🚫", "Do-not-call recorded"], unclear_line: ["📶", "Poor line"], call_dropped_or_hung_up: ["📴", "Call ended early"],
};

function endCard(call) {
  let [icon, label] = OUTCOMES[call.outcome] || ["📞", human(call.outcome || "Call ended")];
  if (call.channel === "text") label = label.replace(/^Call /, "Chat ");
  const r = call.records || {};
  const recs = ["callbacks", "complaints", "escalations", "dnc", "insights"].reduce((n, k) => n + (r[k] || []).length, 0);
  const turns = (call.transcript || []).filter((t) => t.speaker === "retailer").length;
  const stats = [[call.duration || elapsed(), "duration"], [turns, "retailer turns"]];
  if (call.order) stats.push([inr(call.order.order_value_inr), "order value"]);
  stats.push([recs, "follow-up records"]);
  const cost = costOf(call.usage);
  if (cost != null) stats.push([`₹${cost.toFixed(2)}`, "model cost"]);
  return `<div class="end-card ${call.order ? "order" : ""}"><div style="font-size:26px">${icon}</div>
    <div class="title">${esc(label)}</div><div class="muted small">${esc(call.outcome_summary || "")}</div>
    <div class="stats">${stats.map(([v, l]) => `<div><b>${esc(v)}</b><span>${l}</span></div>`).join("")}</div>
    <div class="btns"><button class="sm" data-go="backoffice">Open back office</button>
    <button class="sm primary" data-next="1">${ICON.phone} Next due retailer</button></div></div>`;
}

function renderTranscript() {
  const el = $("#transcript");
  const call = state.call;
  if (!state.timeline.length && !state.busy) {
    const r = state.detail && state.detail.retailer;
    el.innerHTML = `<div class="empty-state"><div><div style="font-size:30px">📞</div>
      <div class="big">${r ? `Ready to call ${esc(r.name)}` : "No call in progress"}</div>
      <div>${r ? `${esc(persona())} will open in ${esc(r.language)} and say she is an AI assistant. Start a call to talk by voice, or a text chat to type messages, WhatsApp-style.`
        : "Choose a retailer on the left, or use “Call now” on today's call plan."}</div></div></div>`;
    return;
  }
  let html = "";
  state.timeline.forEach((item, idx) => {
    if (item.type === "sys") html += `<div class="msg system">${esc(item.text)}</div>`;
    else if (item.type === "acts") html += `<div class="actions-inline">${item.events.map((e) => { const d = describe(e);
      return `<span class="act ${d.tone}" title="${esc(d.detail || "")}"><span class="ic">${d.icon}</span>${esc(d.text)}</span>`; }).join("")}</div>`;
    else html += msgHtml(item.t, idx);
  });
  if (state.pending) {
    html += msgHtml({ speaker: "retailer", text: state.pending.text, asr_confidence: state.pending.confidence }, -1, false);
  }
  if (state.busy) html += `<div class="row"><div class="avatar sm agent">${esc(persona()[0])}</div><div class="typing" title="${esc(persona())} is thinking"><i></i><i></i><i></i></div></div>`;
  if (call && call.ended) html += endCard(call);
  el.innerHTML = html;
  if (state.speakingIdx != null) { const m = $(`.msg[data-idx="${state.speakingIdx}"]`, el); if (m) m.classList.add("speaking"); }
  $$("[data-replay]", el).forEach((b) => { b.onclick = () => { const it = state.timeline[+b.dataset.replay]; if (it) speak(it.t.text, LOCALES[it.t.language] || "hi-IN", +b.dataset.replay, true); }; });
  $$("[data-go]", el).forEach((b) => { b.onclick = () => showTab(b.dataset.go); });
  $$("[data-next]", el).forEach((b) => { b.onclick = nextRetailer; });
  el.scrollTop = el.scrollHeight;
}

function nextRetailer() {
  const due = state.retailers.filter((r) => r.priority_rank && !r.do_not_call && r.plan_decision !== "rep_callback");
  const cur = state.retailers.find((r) => r.retailer_id === state.selected);
  const next = due.find((r) => cur && cur.priority_rank ? r.priority_rank > cur.priority_rank : true) || due[0];
  if (next) selectRetailer(next.retailer_id);
}

/* Suggested retailer replies, by language and by where the call is. */
function suggestions() {
  const c = state.call;
  if (!c || c.ended) return [];
  const lang = state.detail && state.detail.retailer.language;
  const hindi = ["Hindi", "Marathi"].includes(lang) && c.language !== "English";
  const cart = c.cart || { lines: [] };
  const confirmed = c.identity_status === "confirmed";
  const lines = (cart.lines || []).length > 0;
  const readBack = cart.read_back_done_for_current_cart;
  if (hindi) {
    if (!confirmed) return ["Haan ji, boliye", "Haan, main hi owner hoon", "Abhi busy hoon, baad mein call karna", "Galat number hai"];
    if (readBack) return ["Haan, confirm kar dijiye", "Nahi, 500 ml 20 kar do", "Saffola Gold bhi add karo"];
    if (lines) return ["Bas itna hi", "200 ml ke 10 box bhej do", "500 ml 15 nahi, 20 kar do", "Koi discount milega?", "Can we continue in English?"];
    return ["Parachute 500 ml ke 15 aur 200 ml ke 10", "Jo kam hai woh bhej do", "Parachute 1 litre bhi chahiye",
      "Pichhli baar 200 ml ki jagah 100 ml aa gaya tha", "Abhi nahi, kal shaam 6 baje call karna",
      "Mujhe apne sales wale se baat karni hai", "Can we continue in English?"];
  }
  if (!confirmed) return ["Yes, speaking", "I'm busy, call me later", "Wrong number"];
  if (readBack) return ["Yes, please confirm", "No, make it 20 instead"];
  if (lines) return ["That's all", "Send 10 boxes of the 200 ml", "Change 15 to 20", "Any discount?"];
  return ["Send 15 of Parachute 500 ml", "Whatever is running low", "Last order came with the wrong pack size",
    "Not today, call me tomorrow at 6 pm", "I want to talk to my sales rep", "Please don't call me again"];
}

function renderQuickReplies() {
  const box = $("#quick-replies");
  const list = suggestions();
  box.classList.toggle("hidden", !list.length);
  if (!list.length) { box.innerHTML = ""; return; }
  box.innerHTML = `<span class="label">${inChat() ? "Try typing" : "Try saying"}</span>` +
    list.map((s) => `<button class="qr" data-say="${esc(s)}" ${state.busy ? "disabled" : ""}>${esc(s)}</button>`).join("");
  $$(".qr", box).forEach((b) => { b.onclick = () => sendTyped(b.dataset.say); });
}

async function startCall(channel = "voice") {
  if (!state.selected || state.busy) return;
  state.channel = channel === "text" ? "text" : "voice";
  const chat = inChat();
  stopAudio();
  if (chat) stopListening();
  state.timeline = [];
  state.seen = 0;
  state.prevCart = {};
  state.prevRecords = { callbacks: 0, complaints: 0, escalations: 0, dnc: 0, insights: 0, order: 0 };
  state.call = null;
  resetWorkspace();
  state.timeline.push({ type: "sys", text: chat
    ? `Simulated text chat (WhatsApp-style) with ${state.detail.retailer.contact_id}. ${persona()} writes first; type the retailer's replies. No voice either way.`
    : `Simulated outbound call to ${state.detail.retailer.contact_id}. The retailer picks up: "Hello?"` });
  state.busy = true;
  setStatus(chat ? "Opening chat…" : "Dialling…", "busy");
  setControls();
  renderTranscript();
  try {
    const res = await api("/api/calls", { method: "POST", body: JSON.stringify({ retailer_id: state.selected, channel: state.channel }) });
    if (res.outside_preferred_window) {
      state.timeline.push({ type: "sys", text: `Now is outside this retailer's preferred window (${res.preferred_window}). Allowed for the demo; the planner schedules calls inside it.` });
    }
    startTimer();
    state.busy = false;
    handleTurn(res);
  } catch (e) {
    state.busy = false;
    setStatus("Failed", "blocked");
    banner(e.message, true);
    addSystem(`The ${chat ? "chat" : "call"} could not start: ` + e.message);
  } finally {
    state.busy = false;
    setControls();
  }
}

function sendTyped(text) {
  const low = !inChat() && $("#opt-lowasr").checked;
  if (low) { $("#opt-lowasr").checked = false; updatePoorLine(); }
  sendRetailer(text, low ? 0.42 : null);
}

async function sendRetailer(text, confidence = null) {
  if (!state.call || state.call.ended || !text.trim() || state.busy) return;
  if (document.activeElement && document.activeElement !== $("#say-input")) document.activeElement.blur();
  stopAudio();
  state.pending = { text, confidence };
  state.busy = true;
  setControls();
  renderTranscript();
  setStatus(`${persona()} is thinking…`, "busy");
  try {
    const res = await api(`/api/calls/${state.call.call_id}/say`, { method: "POST", body: JSON.stringify({ text, asr_confidence: confidence }) });
    state.pending = null;
    state.busy = false;
    handleTurn(res);
  } catch (e) {
    state.pending = null;
    state.busy = false;
    banner(e.message, true);
    addSystem("Error: " + e.message);
    setStatus(inChat() ? "In chat" : "In call", "live");
  } finally {
    state.busy = false;
    setControls();
  }
}

function handleTurn(res) {
  state.call = res;
  absorbTurn(res);
  if (res.ended) {
    res.duration = elapsed();
    stopTimer();
    setStatus(inChat() ? "Chat ended" : "Call ended", "ended");
    stopListening();
    loadRetailers();
  } else {
    setStatus(`${inChat() ? "In chat" : "In call"} · ${res.language}`, "live");
  }
  renderTranscript();
  renderWorkspace(res);
  setControls();
  if (res.agent_text && !inChat()) {
    const lastAgent = state.timeline.map((x, i) => (x.type === "msg" && x.t.speaker === "agent" ? i : -1)).filter((i) => i >= 0).pop();
    speak(res.agent_text, res.tts_locale, lastAgent);
  }
}

async function hangUp() {
  if (!state.call) return;
  stopListening();
  stopAudio();
  const res = await api(`/api/calls/${state.call.call_id}/hangup`, { method: "POST" });
  handleTurn(res);
}

$("#btn-call").onclick = () => startCall("voice");
$("#btn-chat").onclick = () => startCall("text");
$("#btn-settings").onclick = () => {
  const open = $("#voice-panel").classList.toggle("hidden") === false;
  $("#btn-settings").setAttribute("aria-expanded", String(open));
  $("#btn-settings").classList.toggle("on", open);
};
function updatePoorLine() {
  const on = $("#opt-lowasr").checked;
  $("#btn-settings").classList.toggle("flag", on);
  $("#btn-settings").title = on ? "Voice and test settings (poor line is on for the next reply)" : "Voice and test settings";
}
$("#opt-lowasr").onchange = () => {
  updatePoorLine();
  if ($("#opt-lowasr").checked) toast("The next reply will be sent as if the phone line were poor", "info", "📶");
};
$("#btn-hangup").onclick = hangUp;
$("#btn-send").onclick = () => {
  const v = $("#say-input").value.trim();
  if (!v) return;
  $("#say-input").value = "";
  sendTyped(v);
};
$("#say-input").onkeydown = (e) => { if (e.key === "Enter") $("#btn-send").click(); };

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeModal(); if (state.listening) stopListening(); return; }
  if (e.code !== "Space" || e.repeat) return;
  const tag = (document.activeElement && document.activeElement.tagName || "").toLowerCase();
  if (["input", "textarea", "select", "button"].includes(tag)) return;
  if (!$("#tab-console").classList.contains("active") || !$("#modal").classList.contains("hidden")) return;
  if (state.call && !state.call.ended && !state.busy && !inChat()) { e.preventDefault(); listen(); }
});

/* ------------------------------------------------------------ speech I/O */
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const CAN_RECORD = !!(navigator.mediaDevices && window.MediaRecorder);
const useSarvam = () => $("#opt-engine").value === "sarvam" && state.speech.provider === "sarvam";

function updateVoiceSupport() {
  const ok = useSarvam() ? CAN_RECORD : !!SR;
  $("#voice-support").textContent = ok ? "" : "Voice input needs Chrome or Edge here; typing works.";
}
$("#opt-engine").onchange = () => { stopListening(); stopAudio(); updateVoiceSupport(); setControls(); };

function sttLocale() {
  const v = $("#opt-stt").value;
  if (v !== "auto") return v;
  if (state.call) return state.call.tts_locale;
  return LOCALES[state.detail && state.detail.retailer && state.detail.retailer.language] || "hi-IN";
}

function stopListening() {
  if (state.rec) { try { state.rec.abort(); } catch (_) { /* ignore */ } }
  if (state.recorder) {
    state.recorder.discard = true;
    try { if (state.recorder.state === "recording") state.recorder.stop(); } catch (_) { /* ignore */ }
  }
  state.listening = false;
  updateMic();
}

/* Browsers play sound only after a click or key press. Asha's voice arrives a second or two after the click
 * that caused it (the clip is fetched first), and Safari and some other browsers block sound that late. So one
 * audio player is unlocked by the first click or key press on the page and reused for every reply. If the
 * browser still blocks a reply, a button offers to play it. */
const player = new Audio();
let audioUnlocked = false, speakToken = 0, clipUrl = null;
const SILENT_WAV = (() => {  // 50 ms of silence, used only to unlock the player
  const n = 400, buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
  const str = (o, t) => [...t].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); str(8, "WAVE"); str(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 8000, true);
  v.setUint32(28, 16000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, n * 2, true);
  return URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
})();

function unlockAudio() {
  if (audioUnlocked) return;
  audioUnlocked = true;
  if (!state.audio) {  // never interrupt a reply that is playing
    player.src = SILENT_WAV;
    player.play().then(() => { if (player.src === SILENT_WAV) player.pause(); }, () => { audioUnlocked = false; });
  }
  if ("speechSynthesis" in window && !speechSynthesis.speaking) {
    const u = new SpeechSynthesisUtterance("");
    u.volume = 0;
    speechSynthesis.speak(u);
  }
}
document.addEventListener("pointerdown", unlockAudio, true);
document.addEventListener("keydown", unlockAudio, true);

function offerSound(retry) {
  const b = $("#btn-sound");
  b.classList.remove("hidden");
  b.onclick = () => { b.classList.add("hidden"); retry(); };  // a click: the browser now allows the sound
}

function stopAudio() {
  speakToken++;  // a reply still being fetched will not start
  if (state.audio) { try { player.pause(); } catch (_) { /* ignore */ } state.audio = null; }
  if (clipUrl) { URL.revokeObjectURL(clipUrl); clipUrl = null; }
  $("#btn-sound").classList.add("hidden");
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  markSpeaking(null);
}

function markSpeaking(idx) {
  state.speakingIdx = idx;
  $$("#transcript .msg.speaking").forEach((m) => m.classList.remove("speaking"));
  if (idx != null) { const m = $(`#transcript .msg[data-idx="${idx}"]`); if (m) m.classList.add("speaking"); }
}

/* Sarvam: record until the retailer pauses (~1.2 s of silence after speech), then transcribe. */
async function listenSarvam() {
  if (state.listening) {
    if (state.recorder && state.recorder.state === "recording") state.recorder.stop();
    return;
  }
  stopAudio();
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (e) {
    addSystem("Microphone: " + e.message);
    return;
  }
  const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus" : "";
  const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  const chunks = [];
  recorder.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const buf = new Float32Array(analyser.fftSize);
  const started = performance.now();
  let heard = false, silentSince = null;
  const mic = $("#btn-mic");
  const timer = setInterval(() => {
    if (recorder.state !== "recording") { clearInterval(timer); return; }
    analyser.getFloatTimeDomainData(buf);
    let sum = 0;
    for (const x of buf) sum += x * x;
    const rms = Math.sqrt(sum / buf.length), now = performance.now();
    mic.style.setProperty("--level", Math.min(1, rms * 12).toFixed(2));
    if (rms > 0.015) { heard = true; silentSince = null; }
    else if (heard && silentSince === null) silentSince = now;
    const pause = heard && silentSince !== null && now - silentSince > 1200;
    const tooLong = now - started > 25000;           // Sarvam's REST limit is 30 s per request
    const nothing = !heard && now - started > 8000;  // no speech at all
    if (pause || tooLong || nothing) recorder.stop();
  }, 60);
  recorder.onstop = async () => {
    clearInterval(timer);
    stream.getTracks().forEach((t) => t.stop());
    ctx.close();
    state.listening = false; state.recorder = null; updateMic();
    if (recorder.discard || !heard || !chunks.length) return;
    const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
    const sel = $("#opt-stt").value;
    $("#say-input").value = "(transcribing…)";
    try {
      const res = await fetch(`/api/speech/stt?lang=${encodeURIComponent(sel === "auto" ? "unknown" : sel)}`,
        { method: "POST", headers: { "Content-Type": blob.type }, body: blob });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body.detail || res.statusText);
      $("#say-input").value = "";
      if (body.transcript) sendTyped(body.transcript);
      else addSystem("Didn't catch that. Please speak again.");
    } catch (e) {
      $("#say-input").value = "";
      addSystem("Speech recognition failed: " + e.message);
    }
  };
  state.recorder = recorder;
  state.listening = true; updateMic();
  recorder.start(250);
}

function updateMic() {
  const b = $("#btn-mic");
  b.classList.toggle("listening", state.listening);
  b.innerHTML = state.listening ? ICON.stop : ICON.mic;
  b.title = state.listening ? "Stop listening" : "Speak as the retailer (Space)";
  if (!state.listening) b.style.setProperty("--level", 0);
  $("#listen-hint").classList.toggle("hidden", !state.listening);
}

function listen() {
  if (!state.call || state.call.ended || state.busy) return;
  if (useSarvam()) { if (CAN_RECORD) listenSarvam(); return; }
  if (!SR) return;
  if (state.listening) { state.rec.stop(); return; }
  stopAudio();
  const rec = new SR();
  rec.lang = sttLocale();
  rec.interimResults = true;
  rec.continuous = false;
  rec.maxAlternatives = 1;
  let finalText = "";
  let confidence = null;
  rec.onresult = (e) => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i];
      if (r.isFinal) { finalText += r[0].transcript; confidence = r[0].confidence || null; }
      else interim += r[0].transcript;
    }
    $("#say-input").value = finalText || interim;
  };
  rec.onerror = (e) => { if (e.error !== "aborted" && e.error !== "no-speech") addSystem("Microphone: " + e.error); };
  rec.onend = () => {
    state.listening = false; updateMic();
    const t = finalText.trim();
    $("#say-input").value = "";
    if (t) sendRetailer(t, confidence);
  };
  state.rec = rec;
  state.listening = true; updateMic();
  rec.start();
}
$("#btn-mic").onclick = listen;

function pickVoice(locale) {
  if (!("speechSynthesis" in window)) return null;
  const voices = speechSynthesis.getVoices();
  const norm = (l) => (l || "").replace("_", "-").toLowerCase();
  const exact = voices.filter((v) => norm(v.lang) === locale.toLowerCase());
  const prefix = voices.filter((v) => norm(v.lang).startsWith(locale.slice(0, 2).toLowerCase()));
  const pool = exact.length ? exact : prefix;
  return pool.find((v) => /google|natural|neural/i.test(v.name)) || pool[0] || null;
}

/* Asha starts speaking sooner: the first sentence (at least ~40 characters) is fetched on its own and starts
 * playing while the rest of the reply is fetched in parallel. Sarvam bills per character, so the cost is the same. */
function speechParts(text) {
  const sents = text.split(/(?<=[.!?।])\s+/).map((x) => x.trim()).filter(Boolean);
  let first = "";
  while (sents.length && first.length < 40) first = (first ? first + " " : "") + sents.shift();
  return sents.length ? [first, sents.join(" ")] : [first || text];
}

async function fetchClip(text, locale) {
  const res = await fetch("/api/speech/tts", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, locale }) });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || res.statusText);
  }
  return res.blob();
}

async function speakSarvam(text, locale, idx, replay) {
  stopAudio();
  const token = speakToken;
  const parts = speechParts(text);
  const clips = parts.map((part) => fetchClip(part, locale));
  clips.forEach((c) => c.catch(() => {}));  // failures are handled below, in order
  for (let i = 0; i < clips.length; i++) {
    let blob;
    try {
      blob = await clips[i];
    } catch (e) {
      if (token !== speakToken) return;
      if (i === 0) addSystem("Sarvam voice unavailable (" + e.message + "); using the browser voice.");
      speakBrowser(parts.slice(i).join(" "), locale, idx, replay);
      return;
    }
    if (token !== speakToken) return;  // stopped, or a newer reply came, while the clip was fetched
    await playClip(URL.createObjectURL(blob), idx, replay, i === clips.length - 1);
    if (token !== speakToken) return;
  }
}

/* Plays one clip; resolves when it ends. Only the last clip of a reply clears the speaking mark and may start
 * hands-free listening. */
function playClip(url, idx, replay, last = true) {
  return new Promise((resolve) => {
    const token = speakToken;
    if (clipUrl && clipUrl !== url) URL.revokeObjectURL(clipUrl);
    clipUrl = url;
    const finish = () => {
      if (token !== speakToken || state.audio !== player) { resolve(); return; }
      state.audio = null;
      if (last) { markSpeaking(null); afterSpeak(replay); }
      resolve();
    };
    player.onplaying = () => { if (token === speakToken) markSpeaking(idx); };
    player.onended = finish;
    player.onerror = finish;
    player.src = url;
    state.audio = player;
    player.play().catch((e) => {
      if (token !== speakToken) { resolve(); return; }  // stopped meanwhile
      if (e.name === "NotAllowedError") { state.audio = null; offerSound(() => playClip(url, idx, replay, last).then(resolve)); }
      else finish();
    });
  });
}

function speak(text, locale, idx = null, replay = false) {
  if (!replay && !$("#opt-tts").checked) { afterSpeak(false); return; }
  if (useSarvam() && (state.speech.tts_locales || []).includes(locale)) { speakSarvam(text, locale, idx, replay); return; }
  speakBrowser(text, locale, idx, replay);
}

function speakBrowser(text, locale, idx = null, replay = false) {
  if (!("speechSynthesis" in window)) { afterSpeak(replay); return; }
  $("#btn-sound").classList.add("hidden");
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = locale;
  const v = pickVoice(locale);
  if (v) u.voice = v;
  else if (!state.warnedVoice[locale]) {
    state.warnedVoice[locale] = true;
    addSystem(`No ${locale} voice is installed in this browser; the reply is shown as text.`);
  }
  u.onstart = () => markSpeaking(idx);
  u.onend = () => { markSpeaking(null); afterSpeak(replay); };
  u.onerror = (ev) => {
    markSpeaking(null);
    if (ev.error === "not-allowed") { offerSound(() => speakBrowser(text, locale, idx, replay)); return; }
    afterSpeak(replay);
  };
  speechSynthesis.speak(u);
}

function afterSpeak(replay) {
  if (!replay && $("#opt-auto").checked && state.call && !state.call.ended && !state.busy) setTimeout(listen, 250);
}
if ("speechSynthesis" in window) speechSynthesis.onvoiceschanged = () => speechSynthesis.getVoices();

const TEST_LINE = { "hi-IN": "नमस्ते! मैं आशा हूँ। क्या आपको मेरी आवाज़ साफ़ सुनाई दे रही है?",
  "en-IN": "Hello! This is Asha. Can you hear me clearly?" };
$("#btn-test-sound").onclick = () => {
  const loc = state.call && state.call.tts_locale === "en-IN" ? "en-IN" : "hi-IN";
  toast(`Test line with the ${useSarvam() ? "Sarvam" : "browser"} voice. No sound? Check the volume and that this tab is not muted.`, "info", "🔊");
  speak(TEST_LINE[loc], loc, null, true);
};

/* ------------------------------------------------------------- workspace */
function costOf(u) {
  const p = state.health && PRICE_INR[state.health.agent_model];
  if (!p || !u) return null;
  return ((u.input_tokens || 0) * p.in + (u.cache_read_input_tokens || 0) * p.cached + (u.output_tokens || 0) * p.out) / 1e6;
}

function metricsHtml(u, latency) {
  u = u || {};
  const inTok = (u.input_tokens || 0) + (u.cache_read_input_tokens || 0);
  const hit = inTok ? Math.round(100 * (u.cache_read_input_tokens || 0) / inTok) + "% cached" : null;
  const cost = costOf(u);
  return [`<b>${u.model_calls || 0}</b> model calls`, latency ? `last reply <b>${(latency / 1000).toFixed(1)} s</b>` : null,
    hit, cost != null ? `<b>₹${cost.toFixed(2)}</b>` : null].filter(Boolean).join('<span class="sep">·</span>');
}

function showWs(name) {
  $$("#ws-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.ws === name));
  $$(".ws-pane").forEach((p) => p.classList.toggle("active", p.dataset.pane === name));
  if (name === "followups") $("#ws-n-followups").classList.remove("new");
}
$$("#ws-tabs button").forEach((b) => { b.onclick = () => showWs(b.dataset.ws); });

function stepperHtml(s) {
  const c = s && s.cart, placed = !!(c && c.order_placed);
  const status = s && s.order ? s.order.status : null;
  const steps = [["Items", !!(c && c.lines.length)], ["Read back", !!(c && (c.read_back_done_for_current_cart || placed))],
    ["Confirmed", placed], [status === "PENDING_REVIEW" ? "Held for review" : "Sent to distributor", !!status && status !== "CONFIRMED"]];
  const cur = steps.findIndex(([, done]) => !done);
  return steps.map(([label, done], i) =>
    `<div class="step ${done ? "done" : i === cur && c && c.lines.length ? "current" : ""}"><div class="c">${done ? "✓" : i + 1}</div><span>${label}</span></div>`).join("");
}

const LOCKED = `<div class="locked"><span class="ic">🔒</span><div>Purchase history, suggestions and open issues are released only after ${esc(persona())} confirms she is speaking to the store.</div></div>`;

const NO_FOLLOWUPS = `<p class="muted small">Callbacks, complaint tickets, escalations and market insights from this call appear here.</p>`;

function resetWorkspace() {
  $("#ws-status").innerHTML = "";
  $("#ws-metrics").innerHTML = `<span class="muted">No call yet</span>`;
  $("#ws-stepper").innerHTML = stepperHtml(null);
  $("#ws-cart").innerHTML = `<div class="cart-empty">The order builds here as the retailer speaks.</div>`;
  $("#ws-order").innerHTML = "";
  $("#ws-briefing").innerHTML = LOCKED;
  $("#ws-events").innerHTML = `<p class="muted small">Each step ${esc(persona())} takes appears here: identity check, stock checks, cart changes, read-back and order placement.</p>`;
  $("#ws-output").innerHTML = NO_FOLLOWUPS;
  $("#ws-n-actions").textContent = "";
  $("#ws-n-briefing").textContent = "🔒";
  $("#ws-n-followups").textContent = "";
  $("#ws-n-followups").classList.remove("new");
  showWs("order");
}

function renderWorkspace(s) {
  const id = { confirmed: ["good", "✓ identity confirmed"], wrong_person: ["bad", "wrong person"],
    not_available: ["warn", "owner not available"] }[s.identity_status] || ["", "🔒 not yet verified"];
  $("#ws-status").innerHTML = `<span class="badge ${id[0]}">${id[1]}</span><span class="badge info">${esc(s.language)}</span>`;
  $("#ws-metrics").innerHTML = metricsHtml(s.usage, s.latency_ms);
  $("#ws-stepper").innerHTML = stepperHtml(s);

  const c = s.cart;
  if (c && c.lines.length) {
    const prev = state.prevCart;
    $("#ws-cart").innerHTML = `<table><thead><tr><th>Product</th><th class="num">Qty</th><th class="num">Price</th><th class="num">Value</th></tr></thead>
      <tbody>${c.lines.map((l) => `<tr class="${prev[l.sku_id] !== l.quantity_units ? "flash" : ""}"><td>${esc(l.product)}<div class="muted small">${esc(l.sku_id)} · per ${esc(l.selling_unit)}</div></td>
        <td class="num"><b>${l.quantity_units}</b></td><td class="num">${inr(l.unit_price_inr)}</td><td class="num">${inr(l.line_value_inr)}</td></tr>`).join("")}</tbody>
      <tfoot><tr><td>Total · ${c.total_units} units</td><td></td><td></td><td class="num">${inr(c.order_value_inr)}</td></tr></tfoot></table>`;
    state.prevCart = Object.fromEntries(c.lines.map((l) => [l.sku_id, l.quantity_units]));
  } else {
    $("#ws-cart").innerHTML = `<div class="cart-empty">${s.ended ? `No order on this ${s.channel === "text" ? "chat" : "call"}.` : `The order builds here as the retailer ${s.channel === "text" ? "writes" : "speaks"}.`}</div>`;
  }

  const b = s.briefing;
  if (b) {
    const wasLocked = !!$("#ws-briefing .locked");
    const item = (l) => `<div class="brief-item"><b>${esc(l.product)}</b> · suggest ${l.suggested_units} · stock ${l.stock_available}${l.cap_reason ? ` <span class="badge warn wrap">${esc(l.cap_reason)}</span>` : ""}<div class="muted">${esc(l.talking_point)}</div></div>`;
    const xs = b.cross_sell.primary;
    $("#ws-briefing").innerHTML = `<div class="${wasLocked ? "unlocked" : ""}">
      <div class="muted small">Last order ${b.days_since_most_recent_order} days ago · buys every ${b.retailer.purchase_cycle_days} days · typical ${inr(b.retailer.typical_order_value_inr)} · suggested basket ${inr(b.suggested_basket_value_inr)}</div>
      <div class="subhead">Lead with</div>${b.lead_with.map(item).join("") || '<p class="muted small">Nothing due.</p>'}
      ${b.also_due.length ? `<details><summary class="muted small">${b.also_due.length} more due</summary>${b.also_due.map(item).join("")}</details>` : ""}
      ${b.regular_skus_out_of_stock.length ? `<div class="subhead">Regular SKUs out of stock</div>${b.regular_skus_out_of_stock.map((o) => `<div class="brief-item">${esc(o.product)} → ${o.alternatives.map((a) => esc(a.product) + " (" + a.available_units + ")").join(", ") || "no alternative"}</div>`).join("")}` : ""}
      ${xs ? `<div class="subhead">Cross-sell (one offer)</div><div class="brief-item"><b>${esc(xs.product)}</b> · trial ${xs.trial_units} · ${esc(human(xs.kind))}<div class="muted">${esc(xs.reasons.join("; "))}</div><div class="muted">${esc(xs.pitch_hint)}</div></div>` : ""}
      ${b.open_issues.length ? `<div class="subhead">Open issues</div>${b.open_issues.map((o) => `<div class="brief-item">${esc(o.id)}: ${esc(o.category)} · ${esc(o.details)}</div>`).join("")}` : ""}</div>`;
  } else if (s.identity_status === "wrong_person") {
    $("#ws-briefing").innerHTML = `<div class="locked"><span class="ic">🛡️</span><div>Wrong person on the line: no retailer data was released.</div></div>`;
  }

  const events = (s.events || []).filter((e) => e.name !== "hang_up");
  $("#ws-events").innerHTML = events.map((e) => {
    const d = describe(e);
    const out = e.output ? { ...e.output } : null;
    if (out && out.briefing) out.briefing = "(see the Briefing tab)";
    return `<div class="tl ${d.tone}"><div class="ic">${d.icon}</div><div><div class="t">${esc(d.text)}</div>
      ${d.detail ? `<div class="d">${esc(d.detail)}</div>` : ""}
      <details><summary>${esc(e.kind === "tool" ? e.name : e.kind)} · ${esc((e.at || "").slice(11, 19))}</summary>${e.input ? `<pre>${esc(JSON.stringify(e.input, null, 1))}</pre>` : ""}${out ? `<pre>${esc(JSON.stringify(out, null, 1))}</pre>` : ""}</details></div></div>`;
  }).join("") || `<p class="muted small">No actions yet.</p>`;
  $("#ws-n-actions").textContent = events.length || "";
  $("#ws-n-briefing").textContent = b ? "" : "🔒";

  renderOutput(s);
  notifyRecords(s);
}

const RECORDS = [["callbacks", "📅", "Callback task", (t) => `${t.when_text}${t.with_human_representative ? " · sales representative" : ""} · ${t.reason}`],
  ["complaints", "🎫", "Complaint ticket", (t) => `${human(t.category)}: ${t.description}`],
  ["escalations", "🙋", "Escalation to a person", (t) => `${human(t.reason)}: ${t.details}`],
  ["dnc", "🚫", "Do-not-call update", (t) => `“${t.retailer_words}”`],
  ["insights", "💡", "Market insight", (t) => `${human(t.insight_type)}: ${t.details}`]];

function renderOutput(s) {
  const parts = [];
  const o = s.order;
  $("#ws-order").innerHTML = !o ? "" : (`<div class="record-card order"><div class="rh"><span>✅ Order ${esc(o.order_id)}</span><span class="badge good">${esc(o.status)}</span></div>
      <div class="rb">${o.lines.length} lines · ${o.total_units} units · <b>${inr(o.order_value_inr)}</b> · distributor ${esc(o.distributor_id)}${o.oms_sync && o.oms_sync.dms_order_ref ? ` · DMS ref ${esc(o.oms_sync.dms_order_ref)}` : ""}</div>
      ${o.review_reason ? `<div class="rb muted">${esc(o.review_reason)}</div>` : ""}
      <details><summary>JSON sent to the distributor's order system</summary><pre>${esc(JSON.stringify(o, null, 1))}</pre></details></div>`);
  const r = s.records || {};
  for (const [k, icon, label, fmt] of RECORDS) {
    for (const rec of r[k] || []) {
      parts.push(`<div class="record-card"><div class="rh"><span>${icon} ${label}</span><span class="badge">${esc(rec.task_id || "")}</span></div>
        <div class="rb">${esc(fmt(rec))}</div><details><summary>Record</summary><pre>${esc(JSON.stringify(rec, null, 1))}</pre></details></div>`);
    }
  }
  $("#ws-output").innerHTML = parts.join("") || NO_FOLLOWUPS;
  const n = parts.length;
  const badge = $("#ws-n-followups");
  if (n > (+badge.textContent || 0) && !$('#ws-tabs [data-ws="followups"]').classList.contains("active")) badge.classList.add("new");
  badge.textContent = n || "";
}

function notifyRecords(s) {
  const prev = state.prevRecords || {};
  const r = s.records || {};
  let fresh = 0;
  if (s.order && !prev.order) { toast(`Order ${s.order.order_id} sent to the distributor · ${inr(s.order.order_value_inr)}`, "good", "✅"); fresh++; }
  const msgs = { callbacks: ["Callback scheduled", "info"], complaints: ["Complaint ticket raised", "warn"],
    escalations: ["Sent to a sales representative", "warn"], dnc: ["Do-not-call recorded", "bad"], insights: ["Market insight noted", "info"] };
  for (const [k, icon] of RECORDS.map((x) => [x[0], x[1]])) {
    const n = (r[k] || []).length;
    if (n > (prev[k] || 0)) { toast(msgs[k][0], msgs[k][1], icon); fresh += n - (prev[k] || 0); }
  }
  state.prevRecords = { ...Object.fromEntries(RECORDS.map((x) => [x[0], (r[x[0]] || []).length])), order: s.order ? 1 : 0 };
  if (fresh) {
    state.boNew += fresh;
    const badge = $("#bo-count");
    badge.textContent = state.boNew;
    badge.classList.remove("hidden");
  }
}

/* ------------------------------------------------------------------ plan */
async function loadPlan() {
  const p = state.plan = await api("/api/plan");
  const s = p.summary;
  $("#plan-date").textContent = "· business date " + p.as_of_date;
  const tile = (ic, v, l) => `<div class="tile"><span class="ic">${ic}</span><div class="v">${v}</div><div class="l">${l}</div></div>`;
  $("#plan-summary").innerHTML = tile("📞", s.to_call_today, "calls today") + tile("🧾", s.expected_orders, "expected orders") +
    tile("💰", inr(s.expected_order_value_inr), "expected order value") + tile("📅", s.callbacks + (s.representative_callbacks || 0), "callbacks due") +
    tile("⏳", s.not_due, "not due yet") + tile("🚫", s.suppressed_do_not_call, "do not call");
  const max = Math.max(1, ...Object.values(s.by_window));
  $("#plan-windows").innerHTML = Object.entries(s.by_window).map(([w, n]) =>
    `<div class="win ${state.planWindow === w ? "active" : ""}" data-w="${esc(w)}"><div class="top"><span>🕒 ${esc(w)}</span><span>${n} calls</span></div>
      <div class="meter"><i style="width:${Math.round(100 * n / max)}%"></i></div></div>`).join("");
  $$("#plan-windows .win").forEach((el) => { el.onclick = () => { state.planWindow = state.planWindow === el.dataset.w ? null : el.dataset.w; loadPlanView(); }; });
  loadPlanView();
  $("#plan-notdue").innerHTML = `<table><thead><tr><th>Retailer</th><th>Next call</th><th>Why not today</th></tr></thead><tbody>
    ${p.not_due.map((c) => `<tr><td>${esc(c.retailer_name)}<div class="muted small">${esc(c.retailer_id)} · ${esc(c.city)}</div></td><td>${esc(c.next_call_date)}</td><td class="muted">${esc(c.reasons[0])}</td></tr>`).join("")}</tbody></table>`;
  $("#plan-suppressed").innerHTML = p.suppressed.map((c) => `<div class="card sev-critical">🚫 <b>${esc(c.retailer_name)}</b> <span class="muted">${esc(c.retailer_id)} · ${esc(c.city)}</span><div class="muted small">${esc(c.reasons.join("; "))}</div></div>`).join("") +
    (p.representative_callbacks || []).map((c) => `<div class="card sev-info">🙋 <b>${esc(c.retailer_name)}</b> <span class="muted">${esc(c.retailer_id)} · ${esc(c.city)}</span><div class="muted small">${esc(c.reasons[0])}</div></div>`).join("");
  $("#plan-retry").textContent = "Retry policy: " + p.retry_policy;
}

function loadPlanView() {
  const p = state.plan;
  if (!p) return;
  $$("#plan-windows .win").forEach((el) => el.classList.toggle("active", el.dataset.w === state.planWindow));
  const langs = {};
  p.calls.forEach((c) => { langs[c.language] = (langs[c.language] || 0) + 1; });
  $("#plan-langs").innerHTML = [["all", p.calls.length], ...Object.entries(langs).sort((a, b) => b[1] - a[1])].map(([l, n]) =>
    `<button class="chip ${state.planLang === l ? "active" : ""}" data-l="${esc(l)}">${l === "all" ? "All languages" : esc(l)} <span class="n">${n}</span></button>`).join("");
  $$("#plan-langs .chip").forEach((b) => { b.onclick = () => { state.planLang = b.dataset.l; loadPlanView(); }; });
  const q = state.planQ.toLowerCase();
  const rows = p.calls.filter((c) => (state.planLang === "all" || c.language === state.planLang)
    && (!state.planWindow || c.window === state.planWindow)
    && (!q || [c.retailer_name, c.retailer_id, c.city, c.language, c.lead_skus.join(" "), c.cross_sell || ""].join(" ").toLowerCase().includes(q)));
  const more = (list, n) => (list.length > n ? ` <span class="muted" title="${esc(list.slice(n).join("\n"))}">+${list.length - n} more</span>` : "");
  $("#plan-table").innerHTML = `<table><thead><tr><th>#</th><th>Slot</th><th>Retailer</th><th class="num">P(order)</th><th class="num">Basket</th><th>Why today</th><th>Suggest</th><th></th></tr></thead><tbody>
    ${rows.map((c) => `<tr class="clickable" data-open="${c.retailer_id}" title="Open ${esc(c.retailer_name)} in the console">
      <td><b>${c.priority_rank}</b></td>
      <td><b>${esc(c.slot_time)}</b>${c.decision === "callback" ? ' <span class="badge info">callback</span>' : ""}</td>
      <td><b>${esc(c.retailer_name)}</b><div class="muted small">${esc(c.city)} · ${esc(c.language)}</div></td>
      <td class="num">${c.p_order.toFixed(2)}<span class="pbar"><i style="width:${Math.round(c.p_order * 100)}%"></i></span></td>
      <td class="num">${inr(c.expected_basket_inr)}</td>
      <td class="small">${esc(c.reasons[0] || "")}${more(c.reasons, 1)}</td>
      <td class="small">${c.lead_skus.slice(0, 2).map(esc).join("<br>")}${more(c.lead_skus, 2)}${c.cross_sell ? `<div class="muted">+ ${esc(c.cross_sell)}</div>` : ""}</td>
      <td><button class="go sm" data-callnow="${c.retailer_id}">${ICON.phone} Call</button></td></tr>`).join("")
      || `<tr><td colspan="8" class="muted" style="text-align:center;padding:18px">No calls match the filters.</td></tr>`}</tbody></table>`;
  $$("#plan-table [data-open]").forEach((tr) => { tr.onclick = () => selectRetailer(tr.dataset.open); });
  $$("#plan-table [data-callnow]").forEach((b) => { b.onclick = (e) => { e.stopPropagation(); selectRetailer(b.dataset.callnow, null, true); }; });
}
$("#plan-search").oninput = (e) => { state.planQ = e.target.value.trim(); loadPlanView(); };

/* ----------------------------------------------------------- back office */
function bubblesHtml(transcript) {
  return (transcript || []).map((t, i) => msgHtml(t, "m" + i, false)).join("") || `<p class="muted">No transcript.</p>`;
}

async function loadBackoffice() {
  const d = await api("/api/backoffice");
  state.boNew = 0;
  $("#bo-count").classList.add("hidden");
  const value = d.orders.reduce((n, o) => n + (o.order_value_inr || 0), 0);
  const tile = (ic, v, l, target) => `<div class="tile click" data-jump="${target}"><span class="ic">${ic}</span><div class="v">${v}</div><div class="l">${l}</div></div>`;
  $("#bo-tiles").innerHTML = tile("🧾", d.orders.length, `orders · ${inr(value)}`, "bo-orders") + tile("📅", d.callbacks.length, "callbacks", "bo-callbacks") +
    tile("🎫", d.complaints.length, "complaint tickets", "bo-complaints") + tile("🙋", d.escalations.length, "escalations", "bo-escalations") +
    tile("💡", d.insights.length, "market insights", "bo-insights") + tile("📞", d.calls.length, "calls logged", "bo-calls");
  $$("#bo-tiles [data-jump]").forEach((t) => { t.onclick = () => {
    const el = document.getElementById(t.dataset.jump);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    else toast("None yet", "info", "•");
  }; });
  const table = (rows, cols, rowAttr = () => "") => rows.length
    ? `<div class="table-wrap" style="max-height:none"><table><thead><tr>${cols.map((c) => `<th>${c[0]}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr ${rowAttr(r)}>${cols.map((c) => `<td>${c[1](r)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
    : `<p class="muted small">None yet.</p>`;
  const empty = [];
  const section = (id, icon, title, n, body) => {
    if (!n) { empty.push(title.toLowerCase()); return ""; }
    return `<div class="bo-section" id="${id}"><h3>${icon} ${title} <span class="badge">${n}</span></h3>${body}</div>`;
  };
  const statusBadge = (s) => `<span class="badge ${/SUBMITTED|CONFIRMED/.test(s) ? "good" : /REVIEW/.test(s) ? "warn" : ""}">${esc(s)}</span>`;
  $("#bo").innerHTML =
    section("bo-orders", "🧾", "Orders", d.orders.length, table(d.orders, [
      ["Order", (o) => `<b>${esc(o.order_id)}</b><details><summary class="muted small">JSON</summary><pre>${esc(JSON.stringify(o, null, 1))}</pre></details>`],
      ["Retailer", (o) => `${esc(o.retailer.name)}<div class="muted small">${esc(o.retailer.retailer_id)}</div>`], ["Distributor", (o) => esc(o.distributor_id)],
      ["Lines", (o) => o.lines.map((l) => `${esc(l.product)} × ${l.quantity_units}`).join("<br>")],
      ["Value", (o) => `<b>${inr(o.order_value_inr)}</b>`], ["Status", (o) => statusBadge(o.status)],
      ["OMS ref", (o) => esc((o.oms_sync && o.oms_sync.dms_order_ref) || "-")]])) +
    section("bo-callbacks", "📅", "Callbacks", d.callbacks.length, table(d.callbacks, [["Task", (t) => esc(t.task_id)], ["Retailer", (t) => esc(t.retailer_id)], ["When", (t) => esc(`${t.when_text} (${t.callback_date || ""} ${t.callback_time || ""})`)], ["Reason", (t) => esc(t.reason)], ["Who calls", (t) => (t.with_human_representative ? '<span class="badge info">sales rep</span>' : '<span class="badge">AI</span>')]])) +
    section("bo-complaints", "🎫", "Complaint tickets", d.complaints.length, table(d.complaints, [["Ticket", (t) => esc(t.task_id)], ["Retailer", (t) => esc(t.retailer_id)], ["Category", (t) => esc(human(t.category))], ["Details", (t) => esc(t.description)], ["Wants", (t) => esc(t.retailer_expectation)], ["SLA", (t) => esc(t.sla)]])) +
    section("bo-escalations", "🙋", "Escalations", d.escalations.length, table(d.escalations, [["Id", (t) => esc(t.task_id)], ["Retailer", (t) => esc(t.retailer_id)], ["Reason", (t) => esc(human(t.reason))], ["Urgency", (t) => `<span class="badge ${t.urgency === "high" ? "bad" : ""}">${esc(t.urgency)}</span>`], ["Details", (t) => esc(t.details)]])) +
    section("bo-dnc", "🚫", "Do-not-call updates", d.do_not_call.length, table(d.do_not_call, [["Retailer", (t) => esc(t.retailer_id)], ["Words", (t) => esc(t.retailer_words)], ["At", (t) => esc(t.created_at)]])) +
    section("bo-insights", "💡", "Market insights", d.insights.length, table(d.insights, [["Retailer", (t) => esc(t.retailer_id)], ["Type", (t) => esc(human(t.insight_type))], ["Details", (t) => esc(t.details)], ["Brand", (t) => esc(t.brand_or_competitor || "")], ["City", (t) => esc(t.city)]])) +
    section("bo-calls", "📞", "Call log", d.calls.length, table(d.calls, [["Call", (c) => `<span title="${c.channel === "text" ? "Text chat" : "Voice call"}">${c.channel === "text" ? "💬" : "📞"}</span> <b>${esc(c.call_id)}</b><div class="muted small">${esc((c.started_at || "").slice(11, 16))}</div>`], ["Retailer", (c) => `${esc(c.retailer_name)}<div class="muted small">${esc(c.retailer_id)}</div>`], ["Outcome", (c) => `${(OUTCOMES[c.outcome] || ["📞"])[0]} ${esc(human(c.outcome))}`], ["Summary", (c) => esc(c.outcome_summary || "")], ["Language", (c) => esc(`${c.language_start} → ${c.language_end}`)], ["Turns", (c) => c.turns], ["Order", (c) => esc(c.order_id || "-")]],
      (c) => `class="clickable" data-call="${esc(c.call_id)}" title="Read the transcript"`));
  if (empty.length) $("#bo").insertAdjacentHTML("beforeend", `<p class="muted small" style="margin-top:16px">Nothing yet: ${esc(empty.join(", "))}.</p>`);
  $$("#bo [data-call]").forEach((tr) => { tr.onclick = () => openCall(tr.dataset.call); });
}

async function openCall(id) {
  const c = await api("/api/backoffice/calls/" + encodeURIComponent(id));
  const [icon, label] = OUTCOMES[c.outcome] || ["📞", human(c.outcome)];
  openModal(`<h2>${esc(c.retailer_name)} <span class="muted">· ${esc(c.call_id)}</span></h2>
    <p class="muted">${c.channel === "text" ? "💬 Text chat" : "📞 Voice call"} · ${icon} ${esc(label)} · ${esc(c.outcome_summary || "")}</p>
    <div class="transcript">${bubblesHtml(c.transcript)}</div>`);
}
$("#btn-refresh-bo").onclick = loadBackoffice;
$("#btn-reset").onclick = async () => {
  if (!confirm("Delete all orders, reservations and tasks, and restore snapshot stock?")) return;
  await api("/api/admin/reset", { method: "POST" });
  state.call = null;
  await loadRetailers();
  loadBackoffice();
  toast("Demo data reset", "info", "↺");
};

/* ------------------------------------------------------------------ init */
(async function init() {
  resetWorkspace();
  setControls();
  renderTranscript();
  try {
    await loadHealth();
    await loadRetailers();
    resetWorkspace();
    renderTranscript();
  } catch (e) {
    banner("Could not reach the server: " + e.message, true);
  }
})();
