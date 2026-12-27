// Lays out SQL, colours it, and finds which words of the question became which part of the SQL.

const KEYWORDS = new Set(("select from where group by order having limit offset join left right inner outer cross on as and or not in is null " +
  "between like distinct union all intersect except case when then else end desc asc with exists over partition").split(" "));
const FUNCTIONS = new Set("count avg sum min max round substr strftime cast coalesce lower upper length abs date julianday total iif row_number rank".split(" "));
const TOKEN = /('(?:[^']|'')*'?)|("(?:[^"]|"")*"?)|(\d+(?:\.\d+)?)|([A-Za-z_]\w*)|(\s+)|(<>|<=|>=|!=|\|\||[^\s\w])/g;
const NEW_LINE = /^(from|where|group|order|having|limit|union|intersect|except|join|left|inner|cross)$/;

export function tokens(sql) {
  const found = [];
  for (const m of sql.matchAll(TOKEN)) {
    if (m[5]) { found.push({ kind: "space", text: " " }); continue; }
    const low = m[0].toLowerCase();
    const kind = m[1] ? "text" : m[2] ? "name" : m[3] ? "number" : m[4] ? (KEYWORDS.has(low) ? "word" : FUNCTIONS.has(low) ? "function" : "name") : "sign";
    found.push({ kind, text: kind === "word" ? m[0].toUpperCase() : m[0], low });
  }
  return found;
}

// Starts each main part on its own line. Parts inside brackets stay together.
export function lines(sql) {
  const all = tokens(sql.trim()), out = [[]];
  let depth = 0, before = "", between = false;
  for (const t of all) {
    if (t.text === "(") depth++;
    if (t.text === ")") depth--;
    if (t.kind === "word" && depth === 0) {
      const joined = (t.low === "join" && /^(left|inner|cross|outer)$/.test(before)) || (t.low === "all" && before === "union");
      if (NEW_LINE.test(t.low) && !joined) out.push([]);
      if (/^(and|or)$/.test(t.low) && !between) out.push([{ kind: "space", text: "  " }]);
      if (t.low === "between") between = true;
      else if (t.low === "and") between = false;
    }
    const line = out[out.length - 1];
    if (t.kind === "space" && (!line.length || line[line.length - 1].kind === "space")) continue;
    line.push(t);
    if (t.kind !== "space") before = t.low;
  }
  return out.filter((l) => l.some((t) => t.kind !== "space"));
}

export const laidOut = (sql) => lines(sql).map((l) => l.map((t) => t.text).join("").trimEnd()).join("\n");

const MEANS = {
  count: /\b(how many|number of|count of|most|percentage of|percent of|kitn[eia])\b/i, avg: /\b(average|mean|avg)\b/i, sum: /\b(total|sum of|percentage of)\b/i,
  max: /\b(highest|maximum|max|most|largest|biggest|latest)\b/i, min: /\b(lowest|minimum|min|least|smallest|earliest)\b/i,
};
const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

function wordsFor(token) {
  if (token.kind === "text" || token.kind === "number") {
    const value = token.text.replace(/^'|'$/g, "").replace(/%/g, "");
    return value.length > (token.kind === "text" ? 1 : 0) ? [new RegExp(`(?<![\\w.])${escape(value)}(?![\\w.]\\w)(?!\\w)`, "i")] : [];
  }
  if (token.kind === "function") return MEANS[token.low] ? [MEANS[token.low]] : [];
  if (token.kind !== "name") return [];
  const plain = token.text.replace(/"/g, "").replace(/_/g, " ").toLowerCase().trim();
  if (plain.length < 3) return [];
  const forms = (w) => new RegExp(`\\b${escape(w).replace(/ /g, "[ _-]")}(?:e?s)?\\b` + (w.endsWith("y") ? `|\\b${escape(w.slice(0, -1))}ies\\b` : "") + (w.endsWith("s") ? `|\\b${escape(w.slice(0, -1))}\\b` : ""), "i");
  const parts = plain.split(" ").filter((w) => w.length > 3 && !/^(name|date|type|code|number|total)$/.test(w));
  return [forms(plain), ...(plain.includes(" ") ? parts.map(forms) : [])];
}

// Returns where the linked words are in the question, and which link each token belongs to.
export function connect(question, sqlLines) {
  const ranges = [], links = new Map();
  for (const token of sqlLines.flat()) {
    for (const pattern of wordsFor(token)) {
      const m = pattern.exec(question);
      if (!m) continue;
      const start = m.index, end = start + m[0].length;
      let at = ranges.findIndex((r) => r.start === start && r.end === end);
      if (at < 0) {
        if (ranges.some((r) => start < r.end && end > r.start)) continue;
        at = ranges.push({ start, end }) - 1;
      }
      links.set(token, at);
      break;
    }
  }
  return { ranges, links };
}
