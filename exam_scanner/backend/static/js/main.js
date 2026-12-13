import { ApiError, init, isAdmin, profile, telegram } from "./api.js";
import { clear, h, mount, toast } from "./ui.js";
import { renderScan } from "./pages/scanpage.js";
import * as A from "./pages/admin.js";

const app = document.getElementById("app");
let cleanup = null;

const routes = [
  [/^\/admin$/, A.dashboard, null, true], [/^\/admin\/tests$/, A.tests, null, true], [/^\/admin\/test\/new$/, A.newTest, null, true],
  [/^\/admin\/test\/([^/]+)\/edit$/, A.editTest, ["id"], true], [/^\/admin\/test\/([^/]+)$/, A.testDetail, ["id"], true],
  [/^\/admin\/scan$/, (r, p, q) => renderScan(r, q), null, true], [/^\/admin\/review$/, A.reviewList, null, true],
  [/^\/admin\/scan\/([^/]+)$/, A.scanDetail, ["id"], true], [/^\/admin\/students$/, A.students, null, true], [/^\/admin\/settings$/, A.settings, null, true], [/^\/admin\/admins$/, A.admins, null, true],
];

function tabs() {
  // Ilova FAQAT adminlar uchun
  const items = [["#/admin", "🛠", "Panel"], ["#/admin/scan", "📷", "Skaner"], ["#/admin/students", "👥", "O'quvchilar"], ["#/admin/tests", "📚", "Testlar"], ["#/admin/review", "🔎", "Tekshiruv"]];
  const cur = location.hash || "#/admin";
  return h("nav", { class: "tabs" }, h("div", { class: "tabs-in" }, items.map(([href, icon, label]) =>
    h("a", { class: "tab" + (cur === href || (href.length > 7 && cur.startsWith(href)) ? " on" : ""), href }, h("i", {}, icon), label))));
}

async function route() {
  if (cleanup) { try { cleanup(); } catch (e) { /* e'tiborsiz */ } cleanup = null; }
  document.querySelectorAll(".tabs, .overlay-modal").forEach((n) => n.remove());
  const [path, qs] = (location.hash.slice(1) || "/admin").split("?");
  const query = new URLSearchParams(qs || "");
  for (const [re, fn, names, adminOnly] of routes) {
    const m = path.match(re);
    if (!m) continue;
    if (adminOnly && !isAdmin()) { location.hash = "#/admin"; return; }
    const params = {}; (names || []).forEach((n, i) => (params[n] = decodeURIComponent(m[i + 1])));
    const page = h("div", {}); mount(app, h("div", { class: "logo-bar" }, h("img", { class: "logo", src: "logo.png", alt: "Asrorxo'ja Education" }), isAdmin() ? h("span", { class: "badge" }, "ADMIN") : null), page);
    document.body.append(tabs());
    const ret = await fn(page, params, query);
    if (typeof ret === "function") cleanup = ret;
    window.scrollTo(0, 0);
    return;
  }
  location.hash = "#/admin";
}

async function boot() {
  if (telegram) { telegram.ready(); telegram.expand(); }
  try { await init(); }
  catch (e) {
    const msg = e instanceof ApiError ? e.text : "Xatolik yuz berdi.";
    mount(app, h("div", { class: "boot" }, h("img", { class: "boot-logo", src: "logo.png", alt: "" }), h("h1", {}, "Kirish mumkin emas"), h("p", {}, msg)));
    return;
  }
  // Bot tugmalari ilovani aynan kerakli sahifada ochadi: .../app/?go=/admin/test/<id>
  const go = new URLSearchParams(location.search).get("go");
  if (go && go.startsWith("/admin")) { history.replaceState(null, "", location.pathname + "#" + go); }
  window.addEventListener("hashchange", route);
  route();
}
boot();
