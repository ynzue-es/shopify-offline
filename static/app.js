"use strict";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// Escapes first, then turns URLs into links: a value can never inject markup.
const linkify = (s) => esc(s).replace(/https?:\/\/[^\s<]+/g, (u) => `<a href="${u}" target="_blank" rel="noopener">${u}</a>`);

const PAYMENT = {
  PAID: ["Paid", "b-green"], PENDING: ["Pending", "b-yellow"], AUTHORIZED: ["Authorized", "b-yellow"],
  REFUNDED: ["Refunded", "b-red"], PARTIALLY_REFUNDED: ["Partially refunded", "b-yellow"],
  PARTIALLY_PAID: ["Partially paid", "b-yellow"], VOIDED: ["Voided", "b-red"],
};
const FULFILLMENT = {
  FULFILLED: ["Fulfilled", "b-green"], UNFULFILLED: ["Unfulfilled", "b-yellow"],
  PARTIALLY_FULFILLED: ["Partially fulfilled", "b-yellow"],
};

let orders = [];
let selected = null;
let timer;
let wasRunning = false;

const badge = (text, cls = "") => `<span class="badge ${cls}">${esc(text)}</span>`;
const statusBadge = (table, key) => badge(...(table[key] || [key || "?", ""]));
const fmtDate = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
const money = (t) => (t && t.amount ? Number(t.amount).toLocaleString(undefined, { style: "currency", currency: t.currencyCode || "USD" }) : "");
// Thumbnails come from the local copy (/api/image), so they show offline too.
const thumb = (url, cls = "thumb") => (url ? `<img class="${cls}" src="/api/image?u=${encodeURIComponent(url)}" alt="" loading="lazy">` : `<span class="${cls}"></span>`);
const propChips = (props) => Object.entries(props).map(([k, v]) => `<span class="prop"><b>${esc(k)}</b> ${linkify(v)}</span>`).join("");

function summary(o) {
  const live = o.items.filter((i) => !i.removed);
  const n = live.reduce((s, i) => s + i.qty, 0);
  return badge(`${n} item${n === 1 ? "" : "s"}`) + live.flatMap((i) => i.components.map((c) => c.title))
    .filter((t, k, all) => all.indexOf(t) === k).slice(0, 4).map((t) => badge(t, "b-blue")).join("");
}

function renderList() {
  $("#rows").innerHTML = orders.map((o, i) => `
    <tr data-i="${i}" class="${selected === o.id ? "selected" : ""}">
      <td class="pic">${thumb((o.items.find((i) => i.image) || {}).image)}</td>
      <td><div class="num">${esc(o.name)}</div><div class="small">${fmtDate(o.date)}</div></td>
      <td><div>${esc(o.customer)}</div><div class="small">${esc(o.address.city || "")}</div></td>
      <td>${summary(o)}</td>
      <td style="text-align:right;white-space:nowrap"><div>${money(o.total)}</div>
        ${o.cancelled ? badge("Cancelled", "b-red") : statusBadge(PAYMENT, o.payment)}</td>
    </tr>`).join("") || `<tr><td class="empty">No order matches.</td></tr>`;
}

function renderItem(i) {
  return `<div class="item ${i.removed ? "removed" : ""}">${thumb(i.image, "thumb big")}<div class="body">
    <div class="t">${esc(i.title)}${i.qty > 1 ? ` <span class="small">×${i.qty}</span>` : ""}</div>
    <div>${i.variant ? badge(i.variant) : ""}${i.sku ? `<span class="small">SKU ${esc(i.sku)}</span>` : ""}
      ${i.removed ? badge("Removed", "b-red") : ""}</div>
    ${i.components.map((c) => badge(`+ ${c.title}${c.variant ? ` (${c.variant})` : ""}`, "b-blue")).join("")}
    <div>${propChips(i.props)}</div>
  </div></div>`;
}

function renderDetail(o) {
  selected = o.id;
  renderList();
  const a = o.address || {};
  const address = [a.name, a.company, a.address1, a.address2, [a.zip, a.city].filter(Boolean).join(" "), a.province, a.country]
    .filter(Boolean).map(esc).join("<br>");
  const tracking = o.tracking.map((t) => (t.url ? `<a href="${esc(t.url)}" target="_blank" rel="noopener">${esc(t.number)}</a>` : esc(t.number))).join(", ");
  $("#detail").innerHTML = `
    <h2>${esc(o.name)}</h2>
    <div class="small">${fmtDate(o.date)} · ${money(o.total)}</div>
    <div style="margin-top:6px">${o.cancelled ? badge("Cancelled", "b-red") : ""}
      ${statusBadge(PAYMENT, o.payment)} ${statusBadge(FULFILLMENT, o.fulfillment)} ${o.tags.map((t) => badge(t)).join("")}</div>
    <h3>Items</h3>${o.items.map(renderItem).join("") || `<div class="small">No items.</div>`}
    <h3>Customer</h3>
    <div class="grid">
      <div>Name</div><div>${esc(o.customer) || "–"}</div>
      <div>Email</div><div>${o.email ? `<a href="mailto:${esc(o.email)}">${esc(o.email)}</a>` : "–"}</div>
      <div>Phone</div><div>${esc(o.phone || "–")}</div>
      <div>Ship to</div><div>${address || "–"}</div>
      <div>Shipping</div><div>${esc(o.shipping || "–")}</div>
      ${tracking ? `<div>Tracking</div><div>${tracking}</div>` : ""}
      ${o.note ? `<div>Note</div><div>${esc(o.note)}</div>` : ""}
    </div>
    ${o.metafields.length ? `<h3>Metafields</h3><div class="grid">${o.metafields
      .map((m) => `<div>${esc(m.key)}</div><div class="meta">${linkify(m.value)}</div>`).join("")}</div>` : ""}`;
}

async function search() {
  const q = $("#q").value;
  const r = await fetch(`/api/orders?q=${encodeURIComponent(q)}`).then((res) => res.json());
  orders = r.orders;
  $("#count").textContent = `${r.total} order${r.total === 1 ? "" : "s"}${r.total > orders.length ? ` (showing ${orders.length})` : ""}`;
  renderList();
  const typed = q.replace(/\D/g, "");
  if (orders.length === 1 || (orders[0] && /^\s*#?\d+\s*$/.test(q) && String(orders[0].number) === typed)) renderDetail(orders[0]);
}

const ago = (iso) => {
  if (!iso || iso === "None") return "never";
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  return m < 1440 ? `${Math.round(m / 60)} h ago` : fmtDate(iso);
};

async function refreshStatus() {
  try {
    const s = await fetch("/api/status").then((res) => res.json());
    const failed = s.last_error && s.last_error !== "None";
    let cls = "ok";
    let text = `Synced ${ago(s.last_success)} · ${s.orders} orders`;
    if (s.running) {
      cls = "running";
      text = `Syncing… ${s.progress && s.progress !== "None" ? s.progress : ""}`;
    } else if (failed) {
      cls = "offline";
      text = `Offline · copy from ${ago(s.last_success)} · ${s.orders} orders`;
    }
    $("#status").className = cls;
    $("#status-text").textContent = text;
    $("#status-text").title = failed ? s.last_error : "";
    $("#sync").disabled = s.running;
    if (wasRunning && !s.running) search(); // a sync just finished: refresh the list
    wasRunning = s.running;
  } catch {
    $("#status").className = "offline";
    $("#status-text").textContent = "Local server stopped";
  }
}

$("#q").addEventListener("input", () => {
  clearTimeout(timer);
  timer = setTimeout(search, 120);
});
$("#rows").addEventListener("click", (e) => {
  const tr = e.target.closest("tr[data-i]");
  if (tr) renderDetail(orders[tr.dataset.i]);
});
$("#sync").addEventListener("click", async () => {
  await fetch("/api/sync", { method: "POST" });
  refreshStatus();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && document.activeElement !== $("#q")) {
    e.preventDefault();
    $("#q").focus();
  }
});
search();
refreshStatus();
setInterval(refreshStatus, 3000);
