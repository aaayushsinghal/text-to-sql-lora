// The pages: home, ask, dashboard and data.
import { h, request, get, toast, modal, confirm, number, size, plural, ago, chartImage } from "./ui.js";
import { lines } from "./sql.js";
import { questionCard, liveCard, sqlCode } from "./card.js";

const main = document.getElementById("main");
const remember = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private window */ } } };
const state = { sources: [], source: "main", model: "loading", details: {}, visit: 0, running: null };

// ---- moving between pages ----
const go = (path) => { if (path !== location.pathname) history.pushState(null, "", path); show(); };
addEventListener("popstate", show);
document.addEventListener("click", (e) => {
  const link = e.target.closest("a[data-go]");
  if (link && !e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) { e.preventDefault(); go(link.getAttribute("href")); }
});
addEventListener("keydown", (e) => {
  if (e.key === "/" && !/INPUT|TEXTAREA/.test(document.activeElement.tagName) && !document.querySelector("dialog[open]")) {
    const box = document.querySelector(".ask-box textarea"); if (box) { e.preventDefault(); box.focus(); }
  }
});

async function show() {
  const path = location.pathname, visit = ++state.visit;
  const page = path.startsWith("/ask") ? "ask" : path === "/dashboard" ? "dashboard" : path === "/data" ? "data" : "home";
  document.body.dataset.page = page;
  document.title = { ask: "Ask · AskQL", dashboard: "Dashboard · AskQL", data: "Data · AskQL", home: "AskQL" }[page];
  document.querySelectorAll(".nav nav a").forEach((a) => (a.getAttribute("href") === `/${page}` ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  main.replaceChildren(h("div.page-wait", { "aria-label": "Loading" }));
  scrollTo(0, 0);
  try {
    const content = await pages[page](path.split("/")[2]);
    if (visit !== state.visit) return;
    main.replaceChildren(...[content].flat());
    main.querySelector("[data-start]")?.dispatchEvent(new Event("start"));
  } catch (problem) {
    if (visit === state.visit) main.replaceChildren(trouble(problem));
  }
}

const trouble = (problem) => h("section.trouble", {}, h("h1", {}, problem.kind === "database" ? "Your database can't be reached" : problem.kind === "offline" ? "AskQL has stopped" : "This page didn't load"),
  h("p", {}, problem.message), h("div.actions", {}, h("button.button", { type: "button", onclick: show }, "Try again"), problem.kind === "database" && h("button.button.plain", { type: "button", onclick: chooseSource }, "Choose another database")));

// ---- the connected database ----
const details = async () => (state.details[state.source] ??= await get(`/api/sources/${state.source}`));

async function status() {
  try {
    const now = await get("/api/status");
    Object.assign(state, { sources: now.sources, model: now.model });
    if (!now.sources.some((s) => s.id === state.source)) state.source = "main";
    document.getElementById("source-name").textContent = now.sources.find((s) => s.id === state.source).name;
    document.getElementById("dot").className = `dot ${now.model}`;
    document.getElementById("source").title = { ready: "Connected. The AI model is ready.", loading: "Connected. The AI model is starting.", failed: now.problem }[now.model];
    if (now.model === "loading") setTimeout(status, 1500);
  } catch { document.getElementById("dot").className = "dot failed"; }
}

function useSource(id) {
  state.source = id; remember.set("askql-source", id);
  state.running?.abort();
  status();
  location.pathname.startsWith("/ask/") ? go("/ask") : show();
}

function chooseSource() {
  modal("Your databases", (close) => [
    h("ul.choices", {}, state.sources.map((s) => h("li", {}, h("button", { type: "button", "aria-pressed": String(s.id === state.source), onclick: () => { close(); if (s.id !== state.source) { useSource(s.id); toast(`Now using ${s.name}`); } } },
      h("strong", {}, s.name), h("span", {}, s.id === state.source ? "In use" : "Switch"))))),
    h("div.actions", {}, h("button.button", { type: "button", onclick: () => { close(); connectDatabase(); } }, "Connect a database"))]);
}
document.getElementById("source").addEventListener("click", chooseSource);

function connectDatabase() {
  modal("Connect a database", (close) => {
    const input = h("input", { type: "file", accept: ".db,.sqlite,.sqlite3,.db3", id: "file" });
    const note = h("p.quiet", { role: "status" }, "Choose a SQLite file, up to 1 GB.");
    const drop = h("label.drop", { for: "file" }, h("strong", {}, "Choose a file"), h("span", {}, "or drop it here"), input);
    const send = async (file) => {
      if (!file) return;
      note.textContent = `Adding ${file.name}…`; drop.classList.add("busy");
      const form = new FormData(); form.append("file", file);
      try {
        const added = await get("/api/sources", { method: "POST", form });
        await status(); close(); useSource(added.id); toast(`${added.name} is connected`);
      } catch (e) { note.textContent = e.message; drop.classList.remove("busy"); input.value = ""; }
    };
    input.addEventListener("change", () => send(input.files[0]));
    ["dragover", "dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.toggle("over", t === "dragover"); if (t === "drop") send(e.dataTransfer.files[0]); }));
    return [drop, note, h("p.quiet.small", {}, "AskQL keeps its own copy on this computer and only reads from it. Nothing is uploaded to the internet.")];
  });
}

// ---- the question box ----
function askBox(onAsk, { label, placeholder }) {
  const area = h("textarea", { rows: "1", maxlength: "500", placeholder, "aria-label": label });
  const button = h("button.button", { type: "submit" }, "Ask");
  const form = h("form.ask-box", { onsubmit: (e) => { e.preventDefault(); const q = area.value.trim(); if (q) { area.value = ""; fit(); onAsk(q); } else area.focus(); } }, area, button);
  const fit = () => { area.style.height = "auto"; area.style.height = `${Math.min(area.scrollHeight, 140)}px`; };
  area.addEventListener("input", fit);
  area.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  form.area = area; form.button = button;
  return form;
}
const suggestions = (list, onAsk) => h("ul.suggestions", {}, list.map((q) => h("li", {}, h("button", { type: "button", onclick: () => onAsk(q) }, q))));

// ---- home ----
let pending = null; // a question typed on another page
const askThis = (q) => { pending = q; go("/ask"); };

function translation(example) {
  if (!example) return null;
  const part = ([text, key]) => (key ? h("span.part", { "data-part": key }, text) : text);
  const most = Math.max(...example.rows.map((r) => Number(r[1].replace(/,/g, ""))));
  const box = h("figure.translation", { "aria-label": "An example from your data" },
    h("p.said", {}, example.question.map(part)),
    h("pre.sql", {}, h("code", {}, example.sql.map((line) => h("span.line", {}, line.map(part))))),
    h("ol.mini", { "data-part": "" }, example.rows.map((r) => h("li", { vars: { "--share": Number(r[1].replace(/,/g, "")) / most } }, h("span", {}, r[0]), h("b", {}, r[1])))),
    h("figcaption", {}, "A live result from your database"));
  const keys = ["column", "count", "limit"]; let n = 0;
  const light = (key) => box.querySelectorAll("[data-part]").forEach((p) => p.classList.toggle("lit", p.dataset.part === key));
  light(keys[0]);
  const timer = setInterval(() => { if (!box.isConnected && n > 0) return clearInterval(timer); if (!box.matches(":hover")) light(keys[++n % 3]); }, 2200);
  box.addEventListener("pointerover", (e) => { const key = e.target.closest("[data-part]")?.dataset.part; if (key) light(key); });
  return box;
}

async function home() {
  const [info, tiles, notebooks] = await Promise.all([details(), get(`/api/sources/${state.source}/tiles`), get(`/api/sources/${state.source}/notebooks`)]);
  const rows = info.tables.reduce((n, t) => n + t.rows, 0), columns = info.tables.reduce((n, t) => n + t.columns.length, 0);
  const chart = tiles.find((t) => t.kind === "trend") || tiles.find((t) => t.kind === "split");
  const second = tiles.find((t) => t.kind === "split" && t !== chart);
  return [
    h("section.hero", {},
      h("div.hero-words", {},
        h("h1", {}, "Ask in plain words. ", h("br"), h("span.marker", {}, "See the SQL.")),
        h("p.lead", {}, "AskQL turns your question into a database query, runs it on your own data and shows you the real result."),
        askBox(askThis, { label: "Your question", placeholder: "Ask about your data" }),
        suggestions(info.suggestions.slice(0, 3), askThis)),
      translation(info.example)),
    h("section.bento", { "aria-label": "Your data at a glance" },
      h("a.cell.big", { href: "/data", "data-go": "" }, h("b.figure", {}, compact(rows)), h("span", {}, `rows in ${info.name}, ready to ask about`)),
      chart && lazyTile(chart, "cell wide"),
      h("div.cell.loud", {}, h("h2", {}, "Look, don't touch."), h("p", {}, "The connection can only read. Even if someone asks to delete everything, it gets blocked.")),
      second && lazyTile(second, "cell half"),
      h("div.cell.half", {}, h("h2", {}, notebooks.length ? "Pick up where you left off" : "Nothing asked yet"),
        notebooks.length ? h("ul.recent", {}, notebooks.slice(0, 5).map((n) => h("li", {}, h("a", { href: `/ask/${n.id}`, "data-go": "" }, h("span", {}, n.title), h("small", {}, ago(n.changed))))))
          : h("p.quiet", {}, `Your questions will be saved here. ${plural(info.tables.length, "table")} and ${plural(columns, "column")} are ready to explore.`),
        h("a.button.plain", { href: "/dashboard", "data-go": "" }, "Open the dashboard"))),
  ];
}
const compact = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(2).replace(/0$/, "")}M` : number(n));

// ---- ask ----
async function ask(id) {
  const [info, notebooks, opened] = await Promise.all([details(), get(`/api/sources/${state.source}/notebooks`), id ? get(`/api/notebooks/${id}`) : null]);
  if (opened && opened.source !== state.source) { state.source = opened.source; remember.set("askql-source", opened.source); await status(); return ask(id); }
  let notebook = id || null, busy = false;
  const cards = h("div.cards"), rail = h("div.rail-list"), tables = h("div.table-list");
  const box = askBox((q) => run(q), { label: "Your question", placeholder: matchMedia("(max-width: 620px)").matches ? "Ask or follow up" : "Ask about your data, or follow up on the last result" });

  const drawRail = (list) => rail.replaceChildren(list.length ? h("ul", {}, list.map((n) => h("li", {},
    h("a", { href: `/ask/${n.id}`, "data-go": "", "aria-current": n.id === notebook ? "page" : null }, h("span", {}, n.title), h("small", {}, `${plural(n.cards, "question")}, ${ago(n.changed)}`)),
    h("button.icon", { type: "button", "aria-label": `Options for ${n.title}`, onclick: () => notebookOptions(n) }, "⋯")))) : h("p.quiet", {}, "Your notebooks will be saved here."));
  const refreshRail = async () => { try { drawRail(await get(`/api/sources/${state.source}/notebooks`)); } catch { /* the list is only a help */ } };

  function notebookOptions(n) {
    modal("Notebook", (close) => {
      const name = h("input", { type: "text", maxlength: "80", value: n.title, "aria-label": "Name" });
      return [h("form", { onsubmit: async (e) => { e.preventDefault(); if (!name.value.trim()) return; try { await request(`/api/notebooks/${n.id}`, { method: "PATCH", data: { title: name.value } }); close(); refreshRail(); toast("Notebook renamed"); } catch (x) { toast(x.message); } } },
        h("label.field", {}, "Name", name),
        h("div.actions", {}, h("button.button", { type: "submit" }, "Save name"), h("button.button.plain", { type: "button", onclick: () => { close(); confirm("Delete this notebook?", `“${n.title}” and its ${plural(n.cards, "question")} will be deleted for good. Your database isn't affected.`, "Delete notebook", async () => { await request(`/api/notebooks/${n.id}`, { method: "DELETE" }); toast("Notebook deleted"); n.id === notebook ? go("/ask") : refreshRail(); }); } }, "Delete")))];
    });
  }

  function drawTables(used = []) {
    const on = new Set(used);
    tables.replaceChildren(...info.tables.map((t) => h("details", { open: info.tables.length < 3 || on.has(t.name) }, h("summary", { class: on.has(t.name) ? "used" : null }, h("strong", {}, t.name), h("small", {}, plural(t.rows, "row"))),
      h("ul", {}, [...t.columns].sort((a, b) => on.has(`${t.name}.${b.name}`) - on.has(`${t.name}.${a.name}`)).map((c) => h("li", { class: on.has(`${t.name}.${c.name}`) ? "used" : null, title: c.examples.length ? `For example: ${c.examples.join(", ")}` : null }, h("span", {}, c.name), h("small", {}, c.type)))))));
  }

  const events = { onChange: (c) => drawTables(c.used), onDelete: () => { refreshRail(); if (!cards.children.length) empty(); }, onRetry: (q) => run(q),
    onAnyway: async (card, node) => { if (busy) return; try { await request(`/api/cards/${card.id}`, { method: "DELETE" }); node.remove(); run(card.full, true); } catch (e) { toast(e.message); } } };
  const place = (card) => { const node = questionCard(card, events); node.addEventListener("pointerenter", () => drawTables(card.used)); return node; };
  const empty = () => cards.replaceChildren(h("section.start", {}, h("h1", {}, "What do you want to know?"), h("p.lead", {}, `Ask about ${info.tables.length > 1 ? `the ${info.tables.length} tables` : info.tables[0].label.toLowerCase()} in ${info.name}. You'll see the SQL, then the real result.`), suggestions(info.suggestions, run)));

  async function run(question, anyway = false) {
    if (busy) { toast("One question at a time. Stop this one or wait a moment."); box.area.value = question; return; }
    busy = true; box.classList.add("busy");
    const stop = new AbortController(); state.running = stop;
    cards.querySelector(".start")?.remove();
    const live = liveCard(question, () => stop.abort());
    cards.append(live);
    live.scrollIntoView({ behavior: "smooth", block: "start" });
    try {
      const reader = (await request("/api/ask", { method: "POST", data: { source: state.source, notebook, question, anyway }, signal: stop.signal })).body.getReader();
      const decode = new TextDecoder(); let text = "", done = null;
      while (!done) {
        const part = await reader.read();
        if (part.done) break;
        text += decode.decode(part.value, { stream: true });
        const parts = text.split("\n"); text = parts.pop();
        for (const line of parts) {
          if (!line.trim()) continue;
          const event = JSON.parse(line);
          if (event.step === "failed") throw new Error(event.error);
          if (event.step === "done") done = event; else live.update(event);
        }
      }
      if (!done) throw new Error("The connection was lost before the answer arrived.");
      if (!notebook) { notebook = done.notebook; if (live.isConnected) history.replaceState(null, "", `/ask/${notebook}`); }
      const node = place(done.card);
      live.replaceWith(node);
      if (node.isConnected) { drawTables(done.card.used); node.scrollIntoView({ behavior: "smooth", block: "start" }); refreshRail(); }
    } catch (problem) {
      live.remove();
      if (problem.name === "AbortError") toast("Stopped"); else toast(problem.message);
      if (!box.area.value) box.area.value = question;
      if (!cards.children.length) empty();
    } finally { busy = false; box.classList.remove("busy"); if (state.running === stop) state.running = null; if (matchMedia("(pointer: fine)").matches) box.area.focus({ preventScroll: true }); }
  }

  drawRail(notebooks);
  if (opened?.cards.length) { cards.append(...opened.cards.map(place)); drawTables(opened.cards.at(-1).used); } else { empty(); drawTables(); }
  const sheet = (title, content) => () => { const home = content.parentNode; const mark = document.createComment(""); content.replaceWith(mark); const m = modal(title, content); m.classList.add("sheet"); m.addEventListener("click", (e) => { if (e.target.closest("a")) m.close(); }); m.addEventListener("close", () => (home.isConnected || true) && mark.replaceWith(content)); };
  const layout = h("div.workspace", { "data-start": "" },
    h("aside.rail", { "aria-label": "Notebooks" }, h("a.button.plain.new", { href: "/ask", "data-go": "" }, "New notebook"), rail),
    h("div.middle", {},
      h("div.small-tools", {}, h("button.tool", { type: "button", onclick: sheet("Notebooks", rail) }, "Notebooks"), h("button.tool.for-tables", { type: "button", onclick: sheet("Tables", tables) }, "Tables"), h("span.push"), h("a.tool", { href: "/ask", "data-go": "" }, "New notebook")),
      cards, h("div.dock", {}, box)),
    h("aside.tables", { "aria-label": "Tables and columns" }, h("h2", {}, "Tables"), tables));
  layout.addEventListener("start", () => {
    if (pending) { const q = pending; pending = null; run(q); }
    else if (opened?.cards.length) cards.lastChild.scrollIntoView({ block: "start" });
    else if (matchMedia("(pointer: fine)").matches) box.area.focus();
  });
  return layout;
}

// ---- dashboard ----
function lazyTile(tile, classes) {
  const box = h(`article.${classes.split(" ").join(".")}`, {}, h("div.bones", {}, h("i"), h("i"), h("i")));
  get(`/api/sources/${state.source}/tiles/${tile.id}`).then((t) => {
    const path = `/api/sources/${state.source}/tiles/${t.id}/chart.png?s=${state.source}`;
    if (t.kind === "count" || t.kind === "average") {
      box.replaceChildren(h("span", {}, t.title), h("b.figure", {}, t.value === null ? "–" : number(Math.abs(t.value) >= 1000 ? Math.round(t.value) : t.value)));
      return;
    }
    box.replaceChildren(t.has_chart ? chartImage(path, `${t.title}. ${t.note}`) : h("h2", {}, t.title), h("div.tile-foot", {}, h("p.quiet", {}, t.note || t.empty),
      t.has_chart && h("button.tool", { type: "button", onclick: () => modal(t.title, [h("pre.sql.framed", {}, sqlCode(lines(t.sql))), h("div.table-box", { tabindex: "0" }, h("table", {}, h("tbody", {}, t.table[0].map((name, i) => h("tr", {}, h("td", {}, number(name)), h("td.num", {}, number(t.table[1][i]))))))),
        h("div.actions", {}, h("a.button.plain", { href: `${path}&w=1200&download`, download: "" }, "Save chart"))], { wide: true }) }, "SQL and numbers")));
  }).catch((e) => box.replaceChildren(h("h2", {}, tile.title), h("p.quiet", {}, e.message)));
  return box;
}

async function dashboard() {
  const [info, tiles] = await Promise.all([details(), get(`/api/sources/${state.source}/tiles`)]);
  const figures = tiles.filter((t) => t.kind === "count" || t.kind === "average"), rest = tiles.filter((t) => !figures.includes(t));
  if (!tiles.length) return h("section.trouble", {}, h("h1", {}, "No data to show yet"), h("p", {}, `The tables in ${info.name} are empty.`));
  return h("div.page", {},
    h("header.page-head", {}, h("h1", {}, info.name), h("p.lead", {}, "AskQL looked at your tables and chose what is worth seeing first.")),
    h("section.figures", { "aria-label": "Key numbers" }, figures.map((t) => lazyTile(t, "metric"))),
    h("section.board", { "aria-label": "Charts" }, rest.map((t) => lazyTile(t, t.kind === "trend" ? "cell full" : "cell"))),
    h("section.next", {}, h("h2", {}, "Want to know something else?"), h("a.button", { href: "/ask", "data-go": "" }, "Ask a question")));
}

// ---- data ----
async function data() {
  const info = await details();
  const row = (name, value) => h("div", {}, h("dt", {}, name), h("dd", {}, value));
  return h("div.page", {},
    h("header.page-head", {}, h("h1", {}, "Your data"), h("p.lead", {}, "What AskQL is connected to, and what it can see.")),
    h("section.connection", {},
      h("div", {}, h("p.connected", {}, h("i.dot.ready"), "Connected"), h("h2", {}, info.name),
        h("div.actions", {}, h("button.button", { type: "button", onclick: connectDatabase }, "Connect a database"), state.sources.length > 1 && h("button.button.plain", { type: "button", onclick: chooseSource }, "Switch"),
          info.uploaded && h("button.button.plain", { type: "button", onclick: () => confirm(`Remove ${info.name}?`, "This deletes AskQL's copy and its notebooks. Your original file isn't touched.", "Remove", async () => { await request(`/api/sources/${info.id}`, { method: "DELETE" }); toast(`${info.name} removed`); await status(); useSource("main"); }) }, "Remove"))),
      h("dl", {}, row("File", `${info.uploaded ? "A copy kept by AskQL" : info.file}, ${size(info.bytes)}`), row("Type", "SQLite, on this computer"), row("Permission", "Read only. Nothing can be changed or deleted."), row("Time limit", `A query stops after ${info.limit} seconds`))),
    info.links.length > 0 && h("section", {}, h("h2.section-title", {}, "How the tables connect"), h("ul.links", {}, info.links.map((l) => h("li", {}, h("p", {}, l.text), h("code", {}, `${l.from}.${l.column} = ${l.to}.${l.key}`))))),
    h("section", {}, h("h2.section-title", {}, plural(info.tables.length, "table")), info.tables.map((t, i) => h("details.table-card", { open: i === 0 },
      h("summary", {}, h("strong", {}, t.label), h("span", {}, `${plural(t.rows, "row")}, ${plural(t.columns.length, "column")}`)),
      h("div.table-box", { tabindex: "0", role: "region", "aria-label": `Columns of ${t.name}` }, h("table", {}, h("thead", {}, h("tr", {}, ["What it is", "Kind", "Examples", "Name in SQL"].map((x) => h("th", { scope: "col" }, x)))),
        h("tbody", {}, t.columns.map((c) => h("tr", {}, h("td", {}, c.label), h("td", {}, c.type), h("td.examples", {}, c.private ? "Hidden, this looks personal" : c.examples.join(", ") || "–"), h("td", {}, h("code", {}, c.name)))))))))));
}

const pages = { home, ask, dashboard, data };
state.source = remember.get("askql-source") || "main";
await status();
show();
