// Small building blocks: elements, requests, messages and pop-ups.

export function h(tag, options = {}, ...children) {
  const [name, ...classes] = tag.split(".");
  const node = document.createElement(name || "div");
  if (classes.length) node.className = classes.join(" ");
  for (const [key, value] of Object.entries(options)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "vars") Object.entries(value).forEach(([k, v]) => node.style.setProperty(k, v));
    else if (key in node && key !== "list" && typeof value !== "string") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(9).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

export class Problem extends Error {
  constructor(message, kind) { super(message); this.kind = kind; }
}

export async function request(path, { method = "GET", data, form, signal } = {}) {
  const headers = { "X-AskQL": "1" };
  if (data) headers["Content-Type"] = "application/json";
  let answer;
  try {
    answer = await fetch(path, { method, headers, body: data ? JSON.stringify(data) : form, signal });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Problem("AskQL isn't running. Start it again in the terminal, then reload this page.", "offline");
  }
  if (!answer.ok) {
    const details = await answer.json().catch(() => ({}));
    throw new Problem(details.error || "Something went wrong.", details.kind);
  }
  return answer;
}
export const get = async (path, options) => (await request(path, options)).json();

export function toast(text, action) {
  const node = h("div.toast", {}, h("span", {}, text));
  const leave = () => { node.classList.add("leaving"); setTimeout(() => node.remove(), 200); };
  if (action) node.append(h("button.link", { type: "button", onclick: () => { action.run(); leave(); } }, action.text));
  const box = document.getElementById("toasts");
  while (box.children.length > 2) box.firstChild.remove();
  box.append(node);
  setTimeout(leave, action ? 6000 : 3200);
}

export function modal(title, content, { wide = false } = {}) {
  const box = h(wide ? "dialog.modal.wide" : "dialog.modal", { "aria-label": title });
  const close = () => box.close();
  box.append(h("div.modal-head", {}, h("h2", {}, title), h("button.icon", { type: "button", "aria-label": "Close", onclick: close }, "✕")), h("div.modal-body", {}, typeof content === "function" ? content(close) : content));
  box.addEventListener("click", (e) => { if (e.target === box) close(); });
  box.addEventListener("close", () => box.remove());
  document.body.append(box);
  box.showModal();
  return box;
}

export function confirm(title, text, button, run) {
  modal(title, (close) => [h("p", {}, text), h("div.actions", {},
    h("button.button.danger", { type: "button", onclick: async () => { close(); try { await run(); } catch (e) { toast(e.message); } } }, button),
    h("button.button.plain", { type: "button", onclick: close }, "Cancel"))]);
}

export async function copy(text, said) {
  try { await navigator.clipboard.writeText(text); toast(said); } catch { toast("Your browser blocked copying. Select the text and copy it instead."); }
}

export const number = (n) => (typeof n === "number" ? n.toLocaleString("en-US", { maximumFractionDigits: Math.abs(n) >= 1 ? 2 : 4 }) : n);
export const size = (bytes) => { for (const [s, u] of [[1e9, "GB"], [1e6, "MB"], [1e3, "KB"]]) if (bytes >= s) return `${(bytes / s).toFixed(1)} ${u}`; return `${bytes} bytes`; };
export const plural = (n, word) => `${number(n)} ${word}${n === 1 ? "" : "s"}`;
export function ago(when) {
  const seconds = (Date.now() - new Date(when)) / 1000;
  if (seconds < 60) return "just now";
  for (const [s, u] of [[86400, "day"], [3600, "hour"], [60, "min"]]) if (seconds >= s) { const n = Math.floor(seconds / s); return `${n} ${u}${n > 1 && u !== "min" ? "s" : ""} ago`; }
}

// A chart image drawn by Matplotlib for exactly the width it has on the page.
const watched = new Set();
export function chartImage(path, title) {
  const img = h("img.chart", { alt: title, decoding: "async" });
  const box = h("div.chart-box.loading", {}, img);
  let now = 0;
  const load = () => {
    if (!box.isConnected) return;
    const width = Math.round(box.clientWidth / 20) * 20;
    if (!width || Math.abs(width - now) < 40) return;
    now = width;
    img.src = `${path}${path.includes("?") ? "&" : "?"}w=${width}`;
  };
  img.addEventListener("load", () => box.classList.remove("loading"));
  img.addEventListener("error", () => { box.classList.remove("loading"); box.replaceChildren(h("p.quiet", {}, "The chart couldn't be drawn. The table still has the numbers.")); });
  box.reload = load;
  watched.add(box);
  requestAnimationFrame(load);
  return box;
}
let timer;
addEventListener("resize", () => { clearTimeout(timer); timer = setTimeout(() => watched.forEach((b) => (b.isConnected ? b.reload() : watched.delete(b))), 250); });
