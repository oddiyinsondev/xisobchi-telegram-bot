"use strict";
const tg = window.Telegram?.WebApp;
const app = document.getElementById("app");
const tabs = document.getElementById("tabs");

let me;
const view = { tab: "statistics", period: "month", offset: 0, currency: null, kind: "expense", filter: null, month: 0, demo: false };
let stats = null, month = null, dayItems = null, items = [], more = false, today = "";

/* ---------- helpers ---------- */
const el = (tag, props = {}, ...children) => {
  const { style, ...rest } = props;
  const node = Object.assign(document.createElement(tag), rest);
  if (style) for (const [k, v] of Object.entries(style)) node.style.setProperty(k, v);
  node.append(...children.flat().filter(c => c != null && c !== false));
  return node;
};
const svg = (tag, attrs = {}, ...children) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
};
const s = key => me.strings[key];
const list = key => s(key).split(",");

class Locked extends Error {}  // the subscription ended while the page was open; the payment screen is already shown

async function api(path, method = "GET", body) {
  const r = await fetch("/api" + path, {
    method, body: body && JSON.stringify(body),
    headers: { Authorization: "tma " + (tg?.initData ?? ""), "Content-Type": "application/json" },
  });
  if (r.status === 402) { me = await api("/me"); render(); throw new Locked(); }
  if (!r.ok) throw new Error(r.status);
  return r.status === 204 ? null : r.json();
}

const number = x => {
  const [whole, part] = Math.abs(x).toFixed(Number.isInteger(x) ? 0 : 2).split(".");
  return whole.replace(/\B(?=(\d{3})+$)/g, "\u00a0") + (part ? "," + part : "");
};
const money = (x, currency) => (x < 0 ? "−" : "") + number(x) + "\u00a0" + s("cur_" + currency);
const short = x => {
  for (const [size, key] of [[1e9, "short_billion"], [1e6, "short_million"], [1e3, "short_thousand"]])
    if (x >= size) return String(+(x / size).toFixed(1)).replace(".", ",") + "\u00a0" + s(key);
  return String(x);
};
const parts = iso => iso.split("-").map(Number);
const dayName = iso => { const [, m, d] = parts(iso); return me.language === "ru" ? `${d} ${list("months_day")[m - 1]}` : `${d}-${list("months_day")[m - 1]}`; };
const capital = x => x[0].toUpperCase() + x.slice(1);
const daysBetween = (a, b) => Math.round((Date.parse(a) - Date.parse(b)) / 864e5);
const ICON = {
  food: "🛒", transport: "🚕", home: "🏠", utilities: "💡", health: "💊", clothes: "👕", communication: "📱", education: "🎓",
  entertainment: "🎬", business: "💼", salary: "💰", sales: "🏷️", other: "📦",
};
const badge = category => el("span", { className: "badge", ariaHidden: "true", style: { "--c": `var(--${category})` } }, ICON[category]);
const kindColor = kind => ({ "--kind": `var(--${kind})`, "--full": `var(--${kind}-full)` });

/** Run an action; keep the current screen, dimmed, while it loads. */
function guard(action) {
  return async () => {
    app.classList.add("busy");
    document.querySelector("[role=alert]")?.remove();
    try { await action(); } catch (e) {
      if (e instanceof Locked) return;
      const note = me ? s("load_error") : "Bu sahifani Telegramdagi bot orqali oching. / Откройте эту страницу через бота в Telegram.";
      const alert = el("p", { className: "card" }, note);
      alert.setAttribute("role", "alert");
      app.prepend(alert);
    } finally { app.classList.remove("busy"); }
  };
}

function segments(options, current, choose) {
  return el("div", { className: "segments" }, options.map(([value, label]) => {
    const b = el("button", { onclick: () => choose(value) }, label);
    b.setAttribute("aria-pressed", value === current);
    return b;
  }));
}

/* ---------- statistics ---------- */
async function loadStats() {
  const q = new URLSearchParams({ period: view.period, offset: view.offset });
  if (view.currency) q.set("currency", view.currency);
  const calls = [api("/stats?" + q)];
  if (view.period === "day") {
    const c = view.currency ? "&currency=" + view.currency : "";
    calls.push(api(`/stats?period=month&offset=${view.month}${c}`));
  }
  [stats, month] = await Promise.all(calls);
  dayItems = view.period === "day" ? await api("/transactions?" + new URLSearchParams({ start: stats.start, end: stats.end, currency: stats.currency })) : null;
}
const show = change => guard(async () => { Object.assign(view, change); await loadStats(); render(); })();

function periodName() {
  const [y, m] = parts(stats.start);
  if (view.period === "year") return String(y);
  if (view.period === "day") return dayName(stats.start);
  if (view.period === "month") return `${capital(list("months")[m - 1])} ${y}`;
  return `${dayName(stats.start)} – ${dayName(stats.end)}`;
}

function delta() {
  const now = stats.totals[view.kind], before = stats.previous[view.kind];
  if (!before || !now || view.period === "day") return null;
  const change = Math.round((now - before) / before * 100);
  if (!change || change > 999) return null;
  const good = (change > 0) === (view.kind === "income");
  const words = [el("b", { className: good ? "good" : "bad" }, s(change > 0 ? "more_by" : "less_by").replace("{n}", Math.abs(change))), s("vs_" + view.period)];
  if (me.language !== "ru") words.reverse();
  return el("p", { className: "delta" }, s(view.kind), " ", words[0], " ", words[1]);
}

/** One bar a day (a month, in the year view). Only the largest is labelled; a touch shows any other. */
function chart() {
  const rows = stats.buckets, kind = view.kind, W = Math.min(568, document.documentElement.clientWidth - 56), H = 150;
  if (rows.filter(r => r[kind]).length < 2) return null;
  const max = Math.max(...rows.map(r => r[kind])), bottom = H - 22, head = 22;
  const slot = W / rows.length, width = Math.min(30, slot * .7);
  const isYear = view.period === "year", isWeek = view.period === "week";
  const label = r => isYear ? capital(list("months")[parts(r.date)[1] - 1]) : dayName(r.date);
  const current = r => isYear ? r.date.slice(0, 7) === stats.today.slice(0, 7) : r.date === stats.today;

  const root = svg("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, tabindex: 0, role: "img" });
  root.setAttribute("aria-label", `${s(kind)}: ${rows.filter(r => r[kind]).map(r => `${label(r)} ${money(r[kind], stats.currency)}`).join("; ")}`);
  root.append(svg("line", { class: "grid", x1: 0, x2: W, y1: bottom, y2: bottom }));
  const largest = rows.findIndex(r => r[kind] === max);
  const bars = rows.map((r, i) => {
    const middle = slot * (i + .5), x = middle - width / 2, h = r[kind] / max * (bottom - head), c = Math.min(5, width / 2, h);
    const [, m, d] = parts(r.date);
    const name = isWeek ? list("weekdays")[i] : isYear ? String(m) : (d - 1) % 5 || d > 29 ? "" : String(d);
    if (name) root.append(svg("text", { class: current(r) ? "now" : "", x: middle, y: H - 5, "text-anchor": "middle" }, name));
    if (h <= 0) return null;
    const bar = svg("path", { class: "bar", d: `M${x} ${bottom}v${-(h - c)}q0 ${-c} ${c} ${-c}h${width - 2 * c}q${c} 0 ${c} ${c}v${h - c}z` });
    root.append(bar);
    if (isWeek || i === largest) root.append(svg("text", { class: "value", x: Math.min(W - 24, Math.max(24, middle)), y: bottom - h - 6, "text-anchor": "middle" }, short(r[kind])));
    return bar;
  });

  // The value of the touched bar is shown in the heading, where a finger can't cover it.
  const note = el("span", { className: "muted" });
  let picked = -1;
  const pick = i => {
    bars[picked]?.classList.remove("on");
    picked = i;
    bars[i]?.classList.add("on");
    root.classList.toggle("picked", !!bars[i]);
    note.replaceChildren(...(i < 0 ? [] : [`${label(rows[i])}: `, el("b", { style: { color: "var(--text)" } }, money(rows[i][kind], stats.currency))]));
  };
  const at = e => {
    const box = root.getBoundingClientRect();
    return Math.max(0, Math.min(rows.length - 1, Math.floor((e.clientX - box.left) * W / box.width / slot)));
  };
  root.addEventListener("pointermove", e => pick(at(e)));
  root.addEventListener("pointerdown", e => pick(at(e)));
  root.addEventListener("pointerleave", e => { if (e.pointerType === "mouse") pick(-1); });
  root.addEventListener("keydown", e => {
    if (e.key === "ArrowRight") pick(Math.min(rows.length - 1, picked + 1));
    else if (e.key === "ArrowLeft") pick(Math.max(0, picked - 1));
    else if (e.key === "Escape") pick(-1);
    else return;
    e.preventDefault();
  });
  return el("section", { className: "card", style: kindColor(kind) },
    el("div", { className: "head" }, el("h2", {}, s(isYear ? "by_month" : "by_day")), note), root);
}

/** Pick a day. Dots show on which days money was spent (red) or came in (green). */
function calendar() {
  const [y, m] = parts(month.start), first = (new Date(month.start + "T00:00Z").getUTCDay() + 6) % 7;
  const move = (text, label, by, disabled) => {
    const b = el("button", { disabled, onclick: () => show({ month: view.month + by }) }, text);
    b.setAttribute("aria-label", s(label));
    return b;
  };
  const cells = month.buckets.map(r => {
    const b = el("button", { disabled: r.date > stats.today, onclick: () => show({ offset: daysBetween(r.date, stats.today) }) },
      String(parts(r.date)[2]), el("span", {}, r.expense ? el("i", { style: { background: "var(--expense)" } }) : null, r.income ? el("i", { style: { background: "var(--income)" } }) : null));
    b.setAttribute("aria-label", [dayName(r.date), ...["expense", "income"].filter(k => r[k]).map(k => `${s(k)} ${money(r[k], stats.currency)}`)].join(", "));
    b.setAttribute("aria-pressed", r.date === stats.start);
    if (r.date === stats.today) b.className = "now";
    return b;
  });
  if (cells[0]) cells[0].style.gridColumnStart = first + 1;
  return el("section", { className: "card calendar" },
    el("div", { className: "period" }, move("‹", "previous_month", -1, false), el("strong", {}, `${capital(list("months")[m - 1])} ${y}`), move("›", "next_month", 1, view.month === 0)),
    el("div", { className: "days" }, list("weekdays").map(d => el("small", { ariaHidden: "true" }, d)), cells));
}

function dayRecords() {
  if (!dayItems.items.length) return null;
  return el("section", { className: "group" }, el("h2", {}, s("records_day")), dayItems.items.map(recordRow),
    dayItems.more && el("button", { className: "link", style: { padding: "0 16px" }, onclick: () => openRecords({ start: stats.start, end: stats.end, currency: stats.currency, name: periodName() }) }, s("more")));
}

function ring(rows, total) {
  const R = 62, length = 2 * Math.PI * R, gap = rows.length > 1 ? 3 : 0;
  const root = svg("svg", { class: "ring", viewBox: "0 0 160 160", "aria-hidden": "true" });
  let done = 0;
  for (const c of rows) {
    const part = c.total / total * length;
    if (part > gap) root.append(svg("circle", {
      cx: 80, cy: 80, r: R, style: `stroke: var(--${c.category})`, transform: "rotate(-90 80 80)",
      "stroke-dasharray": `${part - gap} ${length}`, "stroke-dashoffset": -done,
    }));
    done += part;
  }
  root.append(svg("text", { class: "total", x: 80, y: 82, "text-anchor": "middle" }, short(total)),
    svg("text", { x: 80, y: 101, "text-anchor": "middle" }, s("cur_" + stats.currency)));
  return root;
}

function categories() {
  const kind = view.kind, rows = stats.categories[kind], total = stats.totals[kind];
  return el("section", { className: "group" }, el("h2", {}, s("where_" + kind)), ring(rows, total), rows.map(c => {
    const share = c.total / total * 100;
    return el("button", { className: "category", onclick: () => openRecords({ category: c.category, type: kind, currency: stats.currency, start: stats.start, end: stats.end, name: periodName() }) },
      badge(c.category), el("span", {}, s("cat_" + c.category), el("small", {}, share < 1 ? "<1%" : Math.round(share) + "%")), el("b", {}, money(c.total, stats.currency)));
  }));
}

function empty(text) {
  return el("div", { className: "card empty" }, el("strong", {}, text), el("span", { className: "muted" }, s("empty_hint")));
}

function statistics() {
  const { expense, income } = stats.totals;
  const kinds = el("div", { className: "kinds" }, ["expense", "income"].map(kind => {
    const day = view.period === "day";  // both are listed below, so there is nothing to choose
    const b = el(day ? "div" : "button", { className: day ? "full" : "", style: kindColor(kind), onclick: day ? null : () => { view.kind = kind; render(); } },
      el("span", {}, (kind === "expense" ? "↑ " : "↓ ") + s(kind)), el("b", {}, number(stats.totals[kind])), el("span", {}, s("cur_" + stats.currency)));
    if (!day) b.setAttribute("aria-pressed", view.kind === kind);
    return b;
  }));
  const left = income - expense;
  const arrow = (text, label, by, disabled) => {
    const b = el("button", { disabled, onclick: () => show({ offset: view.offset + by }) }, text);
    b.setAttribute("aria-label", s(label));
    return b;
  };
  return [
    daysLeft(false),
    stats.currencies.length > 1 && segments(stats.currencies.map(c => [c, s("cur_" + c)]), stats.currency, c => show({ currency: c })),
    segments(["day", "week", "month", "year"].map(p => [p, s(p)]), view.period, p => show({ period: p, offset: 0, month: 0 })),
    view.period === "day" ? calendar() : el("div", { className: "period" }, arrow("‹", "previous_period", -1, false), el("strong", {}, periodName()), arrow("›", "next_period", 1, view.offset === 0)),
    view.period === "day" && el("h1", {}, stats.start === stats.today ? `${s("today")}, ${periodName()}` : periodName()),
    kinds,
    expense && income ? el("div", { className: "card balance" }, el("span", {}, s("balance")), el("b", { className: left < 0 ? "bad" : "good" }, money(left, stats.currency))) : null,
    delta(),
    ...(view.period === "day" && (expense || income) ? [dayRecords()]
      : stats.totals[view.kind] ? [categories(), chart()] : [empty(s("no_records_period"))]),
  ];
}

/* ---------- records ---------- */
async function loadRecords(fresh) {
  const { name, ...filter } = view.filter ?? {};
  const page = await api("/transactions?" + new URLSearchParams({ ...filter, skip: fresh ? 0 : items.length }));
  items = fresh ? page.items : items.concat(page.items);
  ({ more, today } = page);
}
const openRecords = filter => guard(async () => { Object.assign(view, { tab: "transactions", filter }); await loadRecords(true); render(); scrollTo(0, 0); })();

const recordRow = x => el("button", { className: "row", onclick: guard(() => detail(x.id)) },
  badge(x.category), el("span", {}, x.description || s("cat_" + x.category), el("small", {}, s("cat_" + x.category))), amount(x));
const amount = x => el("span", { className: "amount " + x.type }, money(x.amount, x.currency));

function records() {
  const out = [];
  if (view.filter) out.push(el("h1", {}, view.filter.category ? `${ICON[view.filter.category]} ${s("cat_" + view.filter.category)}, ${view.filter.name}` : view.filter.name),
    el("button", { className: "chip", onclick: () => openRecords(null) }, "✕ " + s("all_records")));
  if (!items.length) return [...out, empty(s("empty"))];
  let day = null, group;
  for (const x of items) {
    if (x.date !== day) {
      day = x.date;
      const ago = daysBetween(today, day), year = parts(day)[0];
      const name = ago === 0 ? s("today") : ago === 1 ? s("yesterday") : dayName(day) + (year === parts(today)[0] ? "" : " " + year);
      out.push(el("h2", { className: "day" }, name), group = el("div", { className: "group" }));
    }
    group.append(recordRow(x));
  }
  if (more) out.push(el("button", { className: "link", onclick: guard(async () => { await loadRecords(false); render(); }) }, s("more")));
  return out;
}

async function detail(id) {
  const x = await api("/transactions/" + id);
  const field = (label, value) => value && el("div", { className: "field" }, el("small", {}, s(label)), value);
  const choice = el("select", { ariaLabel: s("category") }, Object.keys(me.strings).filter(k => k.startsWith("cat_")).map(k =>
    el("option", { value: k.slice(4), selected: k === "cat_" + x.category }, s(k))));
  choice.onchange = guard(async () => { await api("/transactions/" + id, "PATCH", { category: choice.value }); await reload(); });
  const back = () => render();
  const reload = () => view.tab === "statistics" ? loadStats() : loadRecords(true);
  const remove = el("div", { className: "group" });
  const ask = () => remove.replaceChildren(el("button", { className: "danger", onclick: () => {
    remove.replaceChildren(el("p", { className: "field" }, s("delete_sure")),
      el("button", { className: "danger", onclick: guard(async () => { await api("/transactions/" + id, "DELETE"); await reload(); back(); }) }, s("delete_yes")),
      el("button", { className: "row", onclick: ask }, s("delete_no")));
  } }, s("delete")));
  ask();
  app.replaceChildren(
    el("button", { className: "link", onclick: back }, "‹ " + s("back")),
    el("div", { className: "group" },
      el("div", { className: "row" }, el("strong", {}, s(x.type)), amount(x)),
      field("date", `${dayName(x.date)} ${parts(x.date)[0]}`), field("category", choice), field("description", x.description),
      field("counterparty", x.counterparty), field("original", x.original),
      x.normalized !== x.original && field("normalized", x.normalized)),
    remove);
  scrollTo(0, 0);
}

/* ---------- subscription ---------- */
const expired = () => me.subscription.state === "expired";
const fill = (key, values) => s(key).replace(/\{(\w+)\}/g, (_, name) => values[name]);

const pay = guard(async () => {
  const { url } = await api("/payment", "POST");
  tg?.openLink ? tg.openLink(url) : window.open(url, "_blank", "noopener");
});

async function refreshAccess() {
  const before = expired();
  me = await api("/me");
  if (before && !expired()) await open("statistics");
  return !expired();
}

const price = x => x.price > 0 && el("p", { className: "price" }, el("b", {}, number(x.price)), " " + s("cur_UZS"), el("small", {}, fill("for_days", { n: x.period_days })));

/** The payment screen before Click is connected. It asks for nothing and says that it is a demo. */
function demo() {
  const note = el("p", { className: "muted" }, s("demo_text"));
  note.setAttribute("role", "status");
  const leave = () => { view.demo = false; render(); };
  return [el("section", { className: "card paywall" },
    el("span", { className: "demo-tag" }, s("demo")),
    el("span", { className: "lock", ariaHidden: "true" }, "💳"),
    el("h1", {}, s("subscription")), price(me.subscription), note,
    el("button", { className: "primary", onclick: () => { note.textContent = s("demo_done"); } }, s("pay_click")),
    el("button", { className: "secondary", onclick: leave }, s("back")))];
}

function payment() {
  const x = me.subscription;
  const note = el("p", { className: "muted" });
  note.setAttribute("role", "status");
  return [el("section", { className: "card paywall" },
    el("span", { className: "lock", ariaHidden: "true" }, "🔒"),
    el("h1", {}, s("expired")),
    el("p", { className: "muted" }, s("expired_text"), " ", s("data_kept")),
    price(x),
    x.can_pay
      ? [el("button", { className: "primary", onclick: pay }, s("pay_click")),
        el("button", { className: "secondary", onclick: guard(async () => { if (!await refreshAccess()) note.textContent = s("not_paid_yet"); }) }, s("check_payment"))]
      : el("p", {}, s("pay_later")),
    note)];
}

/** A line above the statistics while days are running out. */
function daysLeft(always) {
  const { state, days_left: n, can_pay } = me.subscription;
  if (me.subscription.demo) {
    return el("div", { className: "left trial" }, el("span", {}, s("demo_banner")),
      el("button", { onclick: () => { view.demo = true; render(); scrollTo(0, 0); } }, s("demo_open")));
  }
  if (state !== "trial" && !(state === "paid" && (always || n <= 3))) return null;
  return el("div", { className: "left " + state }, el("span", {}, fill(state === "trial" ? "trial_left" : "paid_left", { n })),
    can_pay && el("button", { onclick: pay }, s("pay_click")));
}

/* ---------- settings and frame ---------- */
function settings() {
  const left = daysLeft(true);
  return [left && el("h1", {}, s("subscription")), left, el("h1", {}, s("interface_language")),
    el("div", { className: "group" }, Object.entries(me.languages).map(([code, name]) => {
      const input = el("input", { type: "radio", name: "language", checked: code === me.language });
      input.onchange = guard(async () => { me = await api("/me/language", "PUT", { language: code }); render(); });
      return el("label", { className: "row" }, el("span", {}, name), input);
    })),
    el("p", { className: "muted", style: { padding: "0 4px" } }, s("language_note"))];
}

const ICONS = {
  statistics: "M4 20V11M12 20V4M20 20v-6",
  transactions: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
};

async function open(tab) {
  if (tab === "statistics") await loadStats();
  if (tab === "transactions") { view.filter = null; await loadRecords(true); }
  view.tab = tab;
  view.demo = false;
  render();
  scrollTo(0, 0);
}

function render() {
  document.documentElement.lang = { "uz-latn": "uz-Latn", "uz-cyrl": "uz-Cyrl", ru: "ru" }[me.language];
  tabs.hidden = expired();
  tabs.replaceChildren(...Object.keys(ICONS).map(name => {
    const b = el("button", { onclick: guard(() => open(name)) }, svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[name] })), s(name));
    if (view.tab === name) b.setAttribute("aria-current", "page");
    return b;
  }));
  app.replaceChildren(...(expired() ? payment : view.demo ? demo : { statistics, transactions: records, settings }[view.tab])().filter(Boolean));
}

function theme() {
  const dark = tg?.initData ? tg.colorScheme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

theme();
tg?.onEvent?.("themeChanged", theme);
tg?.ready();
tg?.expand?.();
guard(async () => { me = await api("/me"); expired() ? render() : await open("statistics"); })();

// Records are added in the chat, so refresh when the person comes back to the open page.
document.addEventListener("visibilitychange", () => {
  if (document.hidden || !me) return;
  guard(async () => {
    if (expired()) { await refreshAccess(); return; }
    if (me.subscription.state !== "free") me = await api("/me");
    if (view.tab === "statistics") await loadStats();
    if (view.tab === "statistics" || expired()) render();
  })();
});
