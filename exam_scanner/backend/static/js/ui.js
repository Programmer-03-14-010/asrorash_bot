// Xavfsiz DOM yordamchilari: faqat textContent / createElement (innerHTML ISHLATILMAYDI -> XSS yo'q).
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "dataset" && typeof v === "object") Object.assign(el.dataset, v);
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (["value", "checked", "disabled", "hidden", "selected"].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  const add = (k) => {
    if (k == null || k === false) return;
    if (Array.isArray(k)) return k.forEach(add);
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  };
  kids.forEach(add);
  return el;
}

export const $ = (sel, root = document) => root.querySelector(sel);
export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
// Massiv ichidagi massivlarni ham yoyib, faqat Node yoki matn qo'shadi (aks holda "[object HTMLDivElement]" chiqadi).
export function mount(el, ...kids) {
  clear(el);
  const add = (k) => {
    if (k == null || k === false) return;
    if (Array.isArray(k)) return k.forEach(add);
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  };
  kids.forEach(add);
}

export function toast(msg, kind = "") {
  const t = h("div", { class: "toast " + kind }, msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), 3800);
}

export const spinner = () => h("div", { class: "spinner" });
export const skeletons = (n = 3) => h("div", {}, Array.from({ length: n }, () => h("div", { class: "skeleton" })));
export const empty = (icon, text) => h("div", { class: "empty" }, h("i", {}, icon), text);
export const STATUS_UZ = { draft: "Qoralama", active: "Faol", finished: "Yakunlangan", archived: "Arxiv", NEEDS_REVIEW: "Tekshiruvda", AUTO_OK: "Tayyor", CONFIRMED: "Tasdiqlangan", REJECTED: "Rad etilgan", FAILED: "Xato", INVALID_IMAGE: "Yaroqsiz rasm", QUEUED: "Navbatda", PROCESSING: "Jarayonda", ANSWERED: "Belgilangan", BLANK: "Bo'sh", MULTIPLE_MARK: "Ko'p belgi", UNCERTAIN: "Noaniq" };
export const tname = (t) => ((t && t.name) || "").trim() || "Nomsiz test";
export const chip = (text, cls = "") => h("span", { class: "chip " + cls }, STATUS_UZ[text] || text);

export function fmtDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString("uz-UZ", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** Tasdiqlash oynasi. opts: {title, text, confirmText, danger, input:{label,placeholder,min}}; natija: true/ matn / false */
export function confirmDialog(opts) {
  return new Promise((resolve) => {
    let inputEl = null;
    const close = (v) => { overlay.remove(); resolve(v); };
    const ok = h("button", { class: "btn " + (opts.danger ? "danger" : ""), onclick: () => {
      if (inputEl) {
        const val = inputEl.value.trim();
        if (opts.input.min && val.length < opts.input.min) { toast(`Kamida ${opts.input.min} ta belgi yozing`, "err"); return; }
        return close(val);
      }
      close(true);
    } }, opts.confirmText || "Tasdiqlash");
    const body = [h("h1", {}, opts.title), opts.text ? h("p", {}, opts.text) : null];
    if (opts.input) {
      inputEl = h("textarea", { rows: 3, placeholder: opts.input.placeholder || "" });
      body.push(h("label", {}, opts.input.label || ""), inputEl);
    }
    const overlay = h("div", { class: "overlay-modal", onclick: (e) => e.target === overlay && close(false) },
      h("div", { class: "modal" }, body, h("div", { class: "grid2 mt" }, h("button", { class: "btn ghost", onclick: () => close(false) }, "Bekor qilish"), ok)));
    document.body.append(overlay);
  });
}

export function pageHeader(title, sub, right) {
  return h("div", { class: "row between" }, h("div", { class: "grow" }, h("h1", {}, title), sub ? h("p", {}, sub) : null), right || null);
}
