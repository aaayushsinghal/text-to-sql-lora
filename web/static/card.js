// One question: the words, the SQL they became and the real result.
import { h, request, get, toast, copy, confirm, number, plural, chartImage } from "./ui.js";
import { lines, laidOut, connect } from "./sql.js";

function light(root) {
  const show = (id) => root.querySelectorAll("[data-link]").forEach((n) => n.classList.toggle("lit", n.dataset.link === id));
  root.addEventListener("pointerover", (e) => { const n = e.target.closest("[data-link]"); show(n ? n.dataset.link : null); });
  root.addEventListener("pointerleave", () => show(null));
}

function markedText(text, ranges) {
  const out = []; let at = 0;
  [...ranges.keys()].sort((a, b) => ranges[a].start - ranges[b].start).forEach((i) => {
    out.push(text.slice(at, ranges[i].start), h("mark", { "data-link": String(i) }, text.slice(ranges[i].start, ranges[i].end)));
    at = ranges[i].end;
  });
  return [...out, text.slice(at)];
}

export function sqlCode(sqlLines, links = new Map()) {
  return h("code", {}, sqlLines.map((line) => h("span.line", {}, line.map((t) =>
    t.kind === "space" ? t.text : h(`span.t-${t.kind}`, links.has(t) ? { "data-link": String(links.get(t)) } : {}, t.text)))));
}

export function resultTable(card) {
  const right = card.kinds.map((k) => k === "number");
  return h("div.table-box", { tabindex: "0", role: "region", "aria-label": "Result table" }, h("table", {},
    h("thead", {}, h("tr", {}, card.columns.map((c, i) => h(right[i] ? "th.num" : "th", { scope: "col", title: card.names[i] }, c)))),
    h("tbody", {}, card.rows.map((row) => h("tr", {}, row.map((v, i) => {
      if (v === null) return h("td.none", {}, "–");
      const text = right[i] ? number(v) : String(v);
      return h(right[i] ? "td.num" : "td", text.length > 60 ? { title: text } : {}, text);
    }))))));
}

const plainTable = (card) => [card.columns, ...card.rows].map((r) => r.map((v) => (v === null ? "" : String(v).replace(/[\t\n]/g, " "))).join("\t")).join("\n");

export function questionCard(card, { onChange, onDelete, onRetry, onAnyway }) {
  const root = h("article.card", { id: `card-${card.id}`, tabindex: "-1" });
  const draw = () => {
    const sqlLines = lines(card.sql || "");
    const rewritten = card.full !== card.question;
    const { ranges, links } = card.edited ? { ranges: [], links: new Map() } : connect(card.full, sqlLines);
    root.replaceChildren(h("header.card-head", {},
      h("h2.question", {}, rewritten ? card.question : markedText(card.question, ranges)),
      rewritten && h("p.read-as", {}, h("span", {}, "Read as"), " ", markedText(card.full, ranges))));
    if (card.sql) root.append(sqlPanel(sqlLines, links));
    root.append(card.error ? problem() : result());
  };

  function sqlPanel(sqlLines, links) {
    const body = h("pre.sql", { tabindex: "0", "aria-label": "SQL" }, sqlCode(sqlLines, links));
    const edit = h("button.tool", { type: "button", onclick: () => openEditor(panel) }, "Edit");
    const panel = h("section.sql-panel", {}, h("div.sql-bar", {}, h("strong", {}, "SQL"),
      card.first_sql && h("span.tag", { title: `First try: ${card.first_sql}` }, "Corrected by AskQL"), card.edited && h("span.tag", {}, "Edited by you"),
      h("span.push"), edit, h("button.tool", { type: "button", onclick: () => copy(laidOut(card.sql), "SQL copied") }, "Copy")), body);
    return panel;
  }

  function openEditor(panel) {
    const area = h("textarea.sql", { spellcheck: "false", "aria-label": "Edit the SQL", rows: String(lines(card.sql).length + 1) });
    area.value = laidOut(card.sql);
    const note = h("p.editor-note", { role: "alert" });
    const run = h("button.button", { type: "button" }, "Run SQL");
    const go = async () => {
      run.disabled = true; run.textContent = "Running"; note.textContent = "";
      try {
        Object.assign(card, { error: null }, await get(`/api/cards/${card.id}/sql`, { method: "POST", data: { sql: area.value } }));
        draw(); onChange(card); toast("Result updated");
      } catch (e) { note.textContent = e.message; run.disabled = false; run.textContent = "Run SQL"; }
    };
    run.addEventListener("click", go);
    area.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); go(); } if (e.key === "Escape") draw(); });
    panel.replaceChildren(h("div.sql-bar", {}, h("strong", {}, "Edit SQL"), h("span.push"), h("span.quiet", {}, "Read-only, so nothing can be changed")), area,
      h("div.editor-actions", {}, run, h("button.button.plain", { type: "button", onclick: draw }, "Cancel"), note));
    area.focus();
  }

  function result() {
    const box = h("section.result", {}, h("p.answer", {}, card.answer));
    if (card.warning) box.append(h("p.warning", {}, card.warning));
    const single = card.rows.length === 1 && card.columns.length === 1;
    const view = h("div.view");
    const footer = h("footer.card-foot", {}, h("span.quiet", {}, facts()), h("span.push"));
    if (card.rows.length && !single) {
      const table = () => view.replaceChildren(resultTable(card), card.total > card.rows.length || card.more ? h("p.quiet.more", {}, `Showing the first ${number(card.rows.length)}${card.total ? ` of ${number(card.total)}` : ""}. Download the table to get more.`) : "");
      if (card.chart) {
        const path = `/api/cards/${card.id}/chart.png?v=${card.sql.length}${card.edited ? "e" : ""}`;
        const chart = () => view.replaceChildren(chartImage(path, `${card.chart.title}. ${card.answer}`), card.chart.left_out ? h("p.quiet.more", {}, `The chart shows the first ${card.chart.labels.length}. The table has all of them.`) : "");
        const tabs = h("div.tabs", { role: "group", "aria-label": "Show as" });
        const pick = (n, show) => { [...tabs.children].forEach((b, i) => b.setAttribute("aria-pressed", String(i === n))); show(); };
        tabs.append(h("button", { type: "button", onclick: () => pick(0, chart) }, "Chart"), h("button", { type: "button", onclick: () => pick(1, table) }, "Table"));
        box.append(tabs); pick(0, chart);
        footer.append(h("a.tool", { href: `${path}&w=1200&download`, download: "" }, "Save chart"));
      } else table();
      box.append(view);
      footer.append(h("a.tool", { href: `/api/cards/${card.id}/table.csv`, download: "" }, "Save table"), h("button.tool", { type: "button", onclick: () => copy(plainTable(card), "Table copied") }, "Copy table"));
    } else if (card.rows.length) footer.append(h("button.tool", { type: "button", onclick: () => copy(card.answer, "Answer copied") }, "Copy answer"));
    footer.append(remove());
    box.append(footer);
    return box;
  }

  const remove = () => h("button.tool", { type: "button", onclick: () => confirm("Delete this question?", "The question and its result will be removed from this notebook. Your database isn't affected.", "Delete", async () => {
    await request(`/api/cards/${card.id}`, { method: "DELETE" }); root.remove(); onDelete(card); toast("Question deleted");
  }) }, "Delete");

  function facts() {
    const parts = [];
    if (card.total !== null && card.total !== undefined) parts.push(plural(card.total, "row"));
    if (card.seconds.model) parts.push(`SQL written in ${card.seconds.model.toFixed(1)} s`);
    if (card.seconds.query !== undefined) parts.push(`run in ${card.seconds.query < 0.01 ? "under 0.01" : card.seconds.query.toFixed(2)} s`);
    return parts.join(", ");
  }

  function problem() {
    const blocked = card.error.kind === "blocked", unsure = card.error.kind === "not_covered";
    return h("section.result", {}, h("p.answer.sorry", {}, unsure ? "Your data doesn't seem to cover this." : blocked ? "This was blocked to protect your data." : card.error.kind === "slow" ? "This query took too long." : "This question didn't work."),
      h("p.quiet", {}, card.error.help), !blocked && card.error.text && h("p.quiet.small", {}, card.error.text),
      h("footer.card-foot", {}, unsure && h("button.button.plain", { type: "button", onclick: () => onAnyway(card, root) }, "Answer anyway"), !blocked && !unsure && h("button.tool", { type: "button", onclick: () => onRetry(card.question) }, "Try again"), h("span.push"), remove()));
  }

  light(root);
  draw();
  return root;
}

// A question that is still being answered. The SQL appears while the model writes it.
export function liveCard(question, onStop) {
  const step = h("p.step", { role: "status" }, "Reading your question");
  const readAs = h("div");
  const code = h("pre.sql", {}, h("code"));
  const panel = h("section.sql-panel.live", { hidden: true }, h("div.sql-bar", {}, h("strong", {}, "SQL")), code);
  const bones = h("div.bones", { hidden: true }, h("i"), h("i"), h("i"));
  const root = h("article.card.working", {}, h("header.card-head", {}, h("h2.question", {}, question), readAs),
    panel, h("div.step-row", {}, step, h("button.tool", { type: "button", onclick: onStop }, "Stop")), bones);
  let sql = "";
  root.update = (event) => {
    if (event.step === "waiting") step.textContent = event.loading ? "Starting the AI model" : event.ahead > 0 ? "Waiting for another question to finish" : "Reading your question";
    if (event.step === "reading") step.textContent = "Reading your question";
    if (event.step === "checking") step.textContent = "Checking that your data covers this";
    if (event.step === "understood") readAs.replaceChildren(h("p.read-as", {}, h("span", {}, "Read as"), " ", event.full));
    if (event.step === "writing") { sql = ""; panel.hidden = false; code.firstChild.replaceChildren(); step.textContent = event.attempt > 1 ? "Found a mistake, writing the SQL again" : "Writing the SQL"; }
    if (event.step === "sql") { sql += event.text; code.replaceChildren(sqlCode(lines(sql.replace(/^```\w*\s*|```\s*$/g, "")))); }
    if (event.step === "running") { step.textContent = "Running it on your data"; bones.hidden = false; }
    if (event.step === "explaining") step.textContent = "Putting the result into words";
  };
  return root;
}
