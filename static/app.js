"use strict";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// Escapes first, then turns URLs into links: a value can never inject markup.
const linkify = (s) => esc(s).replace(/https?:\/\/[^\s<]+/g, (u) => `<a href="${u}" target="_blank" rel="noopener">${u}</a>`);

// ---------------------------------------------------------------- languages
const STRINGS = {
  en: {
    search: "Search anything: order #, customer, product, SKU, city, property…  (-word excludes)",
    sync: "Sync", settings: "Settings", select: "Select an order.", none: "No order matches.",
    orders: (n) => `${n} order${n === 1 ? "" : "s"}`, range: (a, b, n) => `${a}–${b} of ${n}`,
    done: "Done", printed: "Printed on", yes: "Yes", na: "N/A",
    prev: "Previous", next: "Next", clear: "Clear filters",
    absent: "None", strict: "Only these", strictHelp: "Orders holding nothing else under the chosen filters: only 30x40 black, no 40x50 or white besides.",
    aliasesTitle: "Group filters",
    aliasesHelp: "One group per line, \"Label: other name | other name\". For properties written in your customers' languages, e.g. \"Black: Noir | Schwarz\". Variant options are Option 1, Option 2…: \"Size: Option 1\" names them. A label starting with an emoji (\"🎁 Gift: …\") shows on the order's row.",
    items: (n) => `${n} item${n === 1 ? "" : "s"}`,
    synced: (a, n) => `Synced ${a} · ${n} orders`, syncing: (p) => `Syncing… ${p}`,
    offline: (a, n) => `Offline · copy from ${a} · ${n} orders`, stopped: "Local server stopped",
    never: "never", now: "just now", min: (m) => `${m} min ago`, hours: (h) => `${h} h ago`,
    cancelled: "Cancelled", removed: "Removed", noItems: "No items.",
    hItems: "Items", hCustomer: "Customer", hMeta: "Metafields",
    name: "Name", email: "Email", phone: "Phone", shipTo: "Ship to", shipping: "Shipping", tracking: "Tracking", note: "Note",
    PAID: "Paid", PENDING: "Pending", AUTHORIZED: "Authorized", REFUNDED: "Refunded", PARTIALLY_REFUNDED: "Partially refunded",
    PARTIALLY_PAID: "Partially paid", VOIDED: "Voided", FULFILLED: "Fulfilled", UNFULFILLED: "Unfulfilled",
    PARTIALLY_FULFILLED: "Partially fulfilled",
    language: "Language", fieldsTitle: "What to keep offline",
    fieldsHelp: "Unticked data is never downloaded. Saving re-reads every order with your choice.",
    scope: (s) => `needs the ${s} scope`, save: "Save and sync", cancel: "Cancel",
    f_customer: "Customer: name, email, phone", f_address: "Shipping address", f_prices: "Order total",
    f_shipping: "Shipping method and tracking numbers", f_notes: "Notes and tags", f_metafields: "Order metafields",
    f_properties: "Item properties and bundles (engraving, colour, add-ons…)", f_images: "Product thumbnails",
  },
  fr: {
    search: "Tout chercher : n° de commande, client, produit, SKU, ville, propriété…  (-mot pour exclure)",
    sync: "Synchroniser", settings: "Réglages", select: "Choisis une commande.", none: "Aucune commande ne correspond.",
    orders: (n) => `${n} commande${n > 1 ? "s" : ""}`, range: (a, b, n) => `${a}–${b} sur ${n}`,
    done: "Fait", printed: "Imprimée le", yes: "Oui", na: "N/A",
    prev: "Précédent", next: "Suivant", clear: "Effacer les filtres",
    absent: "Sans", strict: "Uniquement ça", strictHelp: "Les commandes qui n'ont rien d'autre dans les filtres choisis : que du 30x40 noir, sans 40x50 ni blanc à côté.",
    aliasesTitle: "Regrouper les filtres",
    aliasesHelp: "Un groupe par ligne, « Libellé: autre nom | autre nom ». Pour les propriétés écrites dans la langue de tes clients, par ex. « Noir: Black | Schwarz ». Les options de variante s'appellent Option 1, Option 2… : « Taille: Option 1 » les nomme. Un libellé qui commence par un emoji (« 🎁 Cadeau: … ») s'affiche sur la ligne de la commande.",
    items: (n) => `${n} article${n > 1 ? "s" : ""}`,
    synced: (a, n) => `À jour ${a} · ${n} commandes`, syncing: (p) => `Synchronisation… ${p}`,
    offline: (a, n) => `Hors ligne · copie ${a} · ${n} commandes`, stopped: "Serveur local arrêté",
    never: "jamais", now: "à l'instant", min: (m) => `il y a ${m} min`, hours: (h) => `il y a ${h} h`,
    cancelled: "Annulée", removed: "Retiré", noItems: "Aucun article.",
    hItems: "Articles", hCustomer: "Client", hMeta: "Metafields",
    name: "Nom", email: "E-mail", phone: "Téléphone", shipTo: "Livraison", shipping: "Transport", tracking: "Suivi", note: "Note",
    PAID: "Payée", PENDING: "En attente", AUTHORIZED: "Autorisée", REFUNDED: "Remboursée", PARTIALLY_REFUNDED: "Remb. partiel",
    PARTIALLY_PAID: "Payée en partie", VOIDED: "Annulée", FULFILLED: "Traitée", UNFULFILLED: "Non traitée",
    PARTIALLY_FULFILLED: "Traitée en partie",
    language: "Langue", fieldsTitle: "Ce qu'on garde hors ligne",
    fieldsHelp: "Ce qui est décoché n'est jamais téléchargé. Enregistrer relit toutes les commandes avec ton choix.",
    scope: (s) => `demande l'accès ${s}`, save: "Enregistrer et synchroniser", cancel: "Annuler",
    f_customer: "Client : nom, e-mail, téléphone", f_address: "Adresse de livraison", f_prices: "Montant de la commande",
    f_shipping: "Transport et numéros de suivi", f_notes: "Notes et tags", f_metafields: "Metafields de la commande",
    f_properties: "Propriétés des articles et lots (gravure, couleur, options…)", f_images: "Vignettes des produits",
  },
};
const COLOURS = {
  PAID: "b-green", FULFILLED: "b-green", REFUNDED: "b-red", VOIDED: "b-red",
  PENDING: "b-yellow", AUTHORIZED: "b-yellow", PARTIALLY_REFUNDED: "b-yellow", PARTIALLY_PAID: "b-yellow",
  UNFULFILLED: "b-yellow", PARTIALLY_FULFILLED: "b-yellow",
};

let lang = navigator.language.startsWith("fr") ? "fr" : "en";
const t = (key, ...args) => {
  const s = STRINGS[lang][key] ?? STRINGS.en[key] ?? key;
  return typeof s === "function" ? s(...args) : s;
};

let orders = [];
let page = 1;
let selected = null;
let timer;
let wasRunning = false;
let settings = null;
// Chosen filters, [name, value] pairs as the server labels them.
let chosen = [];
let openMenu = null;
// Strict: "only 30x40 black", not "at least one 30x40 black".
let strict = false;

const badge = (text, cls = "") => `<span class="badge ${cls}">${esc(text)}</span>`;
const statusBadge = (key) => badge(key ? t(key) : "?", COLOURS[key] || "");
const fmtDate = (iso) => new Date(iso).toLocaleString(lang, { dateStyle: "short", timeStyle: "short" });
const money = (m) => (m && m.amount ? Number(m.amount).toLocaleString(lang, { style: "currency", currency: m.currencyCode || "USD" }) : "");
// Thumbnails come from the local copy (/api/image), so they show offline too.
const thumb = (url, cls = "thumb") => (url ? `<img class="${cls}" src="/api/image?u=${encodeURIComponent(url)}" alt="" loading="lazy">` : `<span class="${cls}"></span>`);
const propChips = (props) => Object.entries(props).map(([k, v]) => `<span class="prop"><b>${esc(k)}</b> ${linkify(v)}</span>`).join("");

// ---------------------------------------------------------------- orders
// "📲 NFC chip" -> "nfc chip": an add-on already shown as a highlight is not repeated.
const plain = (s) => s.replace(/^[\p{So}\p{Sk}\uFE0F\s]+/u, "").trim().toLowerCase();

function summary(o) {
  const live = o.items.filter((i) => !i.removed);
  const n = live.reduce((s, i) => s + i.qty, 0);
  const marked = o.highlights.map(plain);
  return badge(t("items", n)) + o.highlights.map((x) => badge(x, "b-mark")).join("") + live.flatMap((i) => i.components.map((c) => c.title))
    .filter((x, k, all) => all.indexOf(x) === k && !marked.includes(plain(x))).slice(0, 4).map((x) => badge(x, "b-blue")).join("");
}

// Not printed yet: "N/A" rather than an empty date picker; a click opens the picker.
const dateInput = (v) => `<input type="date" class="printed" title="${esc(t("printed"))}" aria-label="${esc(t("printed"))}" value="${esc(v)}">`;
const printedField = (v) => (v ? dateInput(v) : `<button type="button" class="na" title="${esc(t("printed"))}">${esc(t("na"))}</button>`);

function renderList() {
  $("#rows").innerHTML = orders.map((o, i) => `
    <tr data-i="${i}" class="${selected === o.id ? "selected" : ""}${o.done ? " done" : ""}">
      <td class="mark"><input type="checkbox" class="done" title="${esc(t("done"))}" aria-label="${esc(t("done"))}"${o.done ? " checked" : ""}>
        ${printedField(o.printed)}</td>
      <td class="pic">${thumb((o.items.find((x) => x.image) || {}).image)}</td>
      <td><div class="num">${esc(o.name)}</div><div class="small">${fmtDate(o.date)}</div></td>
      <td><div>${esc(o.customer)}</div><div class="small">${esc(o.address.city || "")}</div></td>
      <td>${summary(o)}</td>
      <td style="text-align:right;white-space:nowrap"><div>${money(o.total)}</div>
        ${o.cancelled ? badge(t("cancelled"), "b-red") : statusBadge(o.payment)}</td>
    </tr>`).join("") || `<tr><td class="empty">${esc(t("none"))}</td></tr>`;
}

function renderItem(i) {
  return `<div class="item ${i.removed ? "removed" : ""}">${thumb(i.image, "thumb big")}<div class="body">
    <div class="t">${esc(i.title)}${i.qty > 1 ? ` <span class="small">×${i.qty}</span>` : ""}</div>
    <div>${i.variant ? badge(i.variant) : ""}${i.sku ? `<span class="small">SKU ${esc(i.sku)}</span>` : ""}
      ${i.removed ? badge(t("removed"), "b-red") : ""}</div>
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
  const tracking = o.tracking.map((x) => (x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.number)}</a>` : esc(x.number))).join(", ");
  $("#detail").innerHTML = `
    <h2>${esc(o.name)}</h2>
    <div class="small">${fmtDate(o.date)}${o.total.amount ? ` · ${money(o.total)}` : ""}</div>
    <div style="margin-top:6px">${o.cancelled ? badge(t("cancelled"), "b-red") : ""}
      ${statusBadge(o.payment)} ${statusBadge(o.fulfillment)} ${o.tags.map((x) => badge(x)).join("")}
      ${o.highlights.map((x) => badge(x, "b-mark")).join("")}</div>
    <h3>${esc(t("hItems"))}</h3>${o.items.map(renderItem).join("") || `<div class="small">${esc(t("noItems"))}</div>`}
    <h3>${esc(t("hCustomer"))}</h3>
    <div class="grid">
      <div>${esc(t("name"))}</div><div>${esc(o.customer) || "–"}</div>
      <div>${esc(t("email"))}</div><div>${o.email ? `<a href="mailto:${esc(o.email)}">${esc(o.email)}</a>` : "–"}</div>
      <div>${esc(t("phone"))}</div><div>${esc(o.phone || "–")}</div>
      <div>${esc(t("shipTo"))}</div><div>${address || "–"}</div>
      <div>${esc(t("shipping"))}</div><div>${esc(o.shipping || "–")}</div>
      ${tracking ? `<div>${esc(t("tracking"))}</div><div>${tracking}</div>` : ""}
      ${o.note ? `<div>${esc(t("note"))}</div><div>${esc(o.note)}</div>` : ""}
    </div>
    ${o.metafields.length ? `<h3>${esc(t("hMeta"))}</h3><div class="grid">${o.metafields
      .map((m) => `<div>${esc(m.key)}</div><div class="meta">${linkify(m.value)}</div>`).join("")}</div>` : ""}`;
}

function renderPager(r) {
  const first = r.total ? (r.page - 1) * r.per_page + 1 : 0;
  const last = Math.min(r.page * r.per_page, r.total);
  const pages = Math.max(1, Math.ceil(r.total / r.per_page));
  $("#pager").hidden = pages === 1;
  $("#pager-text").textContent = t("range", first, last, r.total);
  $("#prev").textContent = `‹ ${t("prev")}`;
  $("#next").textContent = `${t("next")} ›`;
  $("#prev").disabled = r.page <= 1;
  $("#next").disabled = r.page >= pages;
}

// ---------------------------------------------------------------- filters
const isChosen = (n, v) => chosen.some(([a, b]) => a === n && b === v);
// The app's own marks (core.MARKS) are named by the server in English: shown in the page's language.
const filterName = (n) => ({ Done: t("done"), Printed: t("printed") })[n] ?? n;
const filterValue = (n, v) => {
  if (n === "Done" && v === "Yes") return t("yes");
  if (n === "Printed" && /^\d{4}-\d{2}-\d{2}$/.test(v)) return new Date(`${v}T12:00`).toLocaleDateString(lang, { dateStyle: "medium" });
  return v;
};

async function loadFilters() {
  const list = await fetch("/api/filters").then((res) => res.json());
  // A value no order has anymore (after a sync or a new grouping) is let go.
  chosen = chosen.filter(([n, v]) => list.some((f) => f.name === n && f.values.some((x) => x.value === v)));
  $("#filters").innerHTML = list.map((f, i) => {
    const on = f.values.filter((x) => isChosen(f.name, x.value)).map((x) => filterValue(f.name, x.value) || t("absent"));
    return `<details class="filter${on.length ? " on" : ""}" data-name="${esc(f.name)}"${openMenu === f.name ? " open" : ""}>
      <summary>${esc(filterName(f.name))}${on.length ? `: ${esc(on.join(", "))}` : ""}</summary>
      <div class="menu">${f.values.map((x) => `<label><input type="checkbox" data-i="${i}" value="${esc(x.value)}"
        ${isChosen(f.name, x.value) ? "checked" : ""}> ${x.value ? esc(filterValue(f.name, x.value)) : `<i>${esc(t("absent"))}</i>`} <span class="small">${x.count}</span></label>`).join("")}</div>
    </details>`;
  }).join("") + (chosen.length ? `<label class="strict" title="${esc(t("strictHelp"))}"><input type="checkbox" id="strict"
      ${strict ? "checked" : ""}> ${esc(t("strict"))}</label>
    <button type="button" class="secondary" id="clear">${esc(t("clear"))}</button>` : "");
  $("#filters").hidden = !list.length;
  $("#filters").dataset.names = JSON.stringify(list.map((f) => f.name));
}

$("#filters").addEventListener("change", (e) => {
  if (e.target.id === "strict") {
    strict = e.target.checked;
    search(1);
    return;
  }
  const name = JSON.parse($("#filters").dataset.names)[e.target.dataset.i];
  const value = e.target.value;
  chosen = e.target.checked ? [...chosen, [name, value]] : chosen.filter(([n, v]) => !(n === name && v === value));
  openMenu = name;
  loadFilters().then(() => search(1));
});
$("#filters").addEventListener("click", (e) => {
  if (e.target.id !== "clear") return;
  chosen = [];
  strict = false;
  openMenu = null;
  loadFilters().then(() => search(1));
});
$("#filters").addEventListener("toggle", (e) => {
  if (e.target.open) {
    openMenu = e.target.dataset.name;
    // One menu open at a time, like Shopify's filter pills.
    document.querySelectorAll("#filters details[open]").forEach((d) => { if (d !== e.target) d.open = false; });
  } else if (openMenu === e.target.dataset.name) openMenu = null;
}, true);

async function search(newPage = 1) {
  const q = $("#q").value;
  const f = encodeURIComponent(JSON.stringify(chosen));
  const only = strict && chosen.length ? "&strict=1" : "";
  const r = await fetch(`/api/orders?q=${encodeURIComponent(q)}&page=${newPage}&f=${f}${only}`).then((res) => res.json());
  orders = r.orders;
  page = r.page;
  $("#count").textContent = t("orders", r.total);
  renderPager(r);
  renderList();
  const typed = q.replace(/\D/g, "");
  if (orders.length === 1 || (orders[0] && /^\s*#?\d+\s*$/.test(q) && String(orders[0].number) === typed)) renderDetail(orders[0]);
  else if (!orders.some((o) => o.id === selected)) $("#detail").innerHTML = `<div class="empty">${esc(t("select"))}</div>`;
}

// ---------------------------------------------------------------- sync status
const ago = (iso) => {
  if (!iso || iso === "None") return t("never");
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return t("now");
  if (m < 60) return t("min", m);
  return m < 1440 ? t("hours", Math.round(m / 60)) : fmtDate(iso);
};

async function refreshStatus() {
  try {
    const s = await fetch("/api/status").then((res) => res.json());
    const failed = s.last_error && s.last_error !== "None";
    let cls = "ok";
    let text = t("synced", ago(s.last_success), s.orders);
    if (s.running) {
      cls = "running";
      text = t("syncing", s.progress && s.progress !== "None" ? s.progress : "");
    } else if (failed) {
      cls = "offline";
      text = t("offline", ago(s.last_success), s.orders);
    }
    $("#status").className = cls;
    $("#status-text").textContent = text;
    $("#status-text").title = failed ? s.last_error : "";
    $("#sync").disabled = s.running;
    if (wasRunning && !s.running) loadFilters().then(() => search(page)); // a sync just finished: refresh
    wasRunning = s.running;
  } catch {
    $("#status").className = "offline";
    $("#status-text").textContent = t("stopped");
  }
}

// ---------------------------------------------------------------- settings
function applyLanguage() {
  document.documentElement.lang = lang;
  $("#q").placeholder = t("search");
  $("#q").setAttribute("aria-label", t("search"));
  $("#sync").textContent = t("sync");
  $("#open-settings").title = t("settings");
  $("#open-settings").setAttribute("aria-label", t("settings"));
}

function renderSettings() {
  $("#settings-form").innerHTML = `
    <h2>${esc(t("settings"))}</h2>
    <label class="row">${esc(t("language"))}
      <select name="lang"><option value="fr"${lang === "fr" ? " selected" : ""}>Français</option>
        <option value="en"${lang === "en" ? " selected" : ""}>English</option></select></label>
    <h3>${esc(t("aliasesTitle"))}</h3>
    <p class="small">${esc(t("aliasesHelp"))}</p>
    <textarea name="aliases" rows="5" spellcheck="false">${esc(settings.aliases || "")}</textarea>
    <h3>${esc(t("fieldsTitle"))}</h3>
    <p class="small">${esc(t("fieldsHelp"))}</p>
    ${settings.available.map((f) => `<label class="check"><input type="checkbox" name="field" value="${esc(f.key)}"
      ${settings.fields.includes(f.key) ? "checked" : ""}> <span>${esc(t(`f_${f.key}`))}
      ${f.scope ? `<span class="small">· ${esc(t("scope", f.scope))}</span>` : ""}</span></label>`).join("")}
    <div class="actions"><button type="button" class="secondary" id="settings-cancel">${esc(t("cancel"))}</button>
      <button type="submit">${esc(t("save"))}</button></div>`;
  $("#settings-cancel").addEventListener("click", () => $("#settings").close());
}

async function loadSettings() {
  settings = await fetch("/api/settings").then((res) => res.json());
  if (settings.lang) lang = settings.lang;
  applyLanguage();
}

$("#open-settings").addEventListener("click", () => {
  renderSettings();
  $("#settings").showModal();
});
$("#settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = new FormData(e.target);
  const body = { fields: form.getAll("field"), lang: form.get("lang"), aliases: form.get("aliases") };
  settings = { ...settings, ...(await fetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((res) => res.json())) };
  lang = settings.lang || lang;
  $("#settings").close();
  applyLanguage();
  loadFilters().then(() => search(page));
  refreshStatus();
});

// ---------------------------------------------------------------- events
$("#q").addEventListener("input", () => {
  clearTimeout(timer);
  timer = setTimeout(() => search(1), 120);
});
const turn = (delta) => {
  search(page + delta).then(() => $("#list").scrollIntoView({ block: "start" }));
};
$("#prev").addEventListener("click", () => turn(-1));
$("#next").addEventListener("click", () => turn(1));
$("#rows").addEventListener("change", async (e) => {
  const tr = e.target.closest("tr[data-i]");
  if (!tr || !e.target.matches(".done, .printed")) return;
  const o = orders[tr.dataset.i];
  const body = { id: o.id, done: tr.querySelector(".done").checked, printed: tr.querySelector(".printed")?.value ?? "" };
  const res = await fetch("/api/mark", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) return;
  Object.assign(o, await res.json());
  tr.classList.toggle("done", o.done);
  loadFilters(); // the counts behind "Done" and "Printed" changed
});
$("#rows").addEventListener("click", (e) => {
  if (e.target.matches(".na")) {
    const cell = e.target.closest("td");
    e.target.outerHTML = dateInput("");
    const input = cell.querySelector(".printed");
    input.focus();
    try { input.showPicker(); } catch { /* not every browser opens it on demand */ }
  }
  if (e.target.closest("td.mark")) return; // ticking is not opening
  const tr = e.target.closest("tr[data-i]");
  if (tr) renderDetail(orders[tr.dataset.i]);
});
$("#sync").addEventListener("click", async () => {
  await fetch("/api/sync", { method: "POST" });
  refreshStatus();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && document.activeElement !== $("#q") && !$("#settings").open) {
    e.preventDefault();
    $("#q").focus();
  }
});

loadSettings().then(async () => {
  await loadFilters();
  search();
  refreshStatus();
  setInterval(refreshStatus, 3000);
});
