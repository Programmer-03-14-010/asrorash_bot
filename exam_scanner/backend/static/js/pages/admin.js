import { ApiError, blobUrl, del, get, isOwner, post, put } from "../api.js";
import { chip, confirmDialog, empty, fmtDate, h, mount, pageHeader, skeletons, spinner, tname, toast } from "../ui.js";
import { resultView } from "./scanpage.js";

const back = (href, text = "← Orqaga") => h("a", { href, class: "btn ghost sm" }, text);
const stat = (n, l) => h("div", { class: "stat" }, h("b", {}, n ?? 0), h("span", {}, l));
const err = (e) => toast(e.text || "Xatolik", "err");

export async function dashboard(root) {
  mount(root, pageHeader("Admin dashboard"), skeletons(3));
  try {
    const [d, act] = await Promise.all([get("/api/admin/dashboard"), get("/api/admin/tests?status=active&limit=20")]);
    mount(root, pageHeader("Admin dashboard", "Asrorxo'ja Education"),
      h("div", { class: "grid2" }, stat(d.tests.active, "Faol testlar"), stat(d.pending_review, "Tekshiruv kutmoqda"),
        stat(d.scans_24h, "Skan (24 soat)"), stat(d.failed_24h, "Xato skanlar (24 s)"), stat(d.students, "O'quvchilar")),
      act.items.length ? h("h2", {}, "Faol testlar") : null,
      ...act.items.map((t) => h("a", { class: "card tap", href: `#/admin/test/${t.id}` }, h("div", { class: "row between" },
        h("div", {}, h("b", {}, tname(t)), h("p", { class: "small" }, `#${t.public_code} • ${t.results} natija`)), chip("active", "active")))),
      h("a", { href: "#/admin/test/new", class: "btn mt" }, "➕ Yangi test yaratish"),
      h("a", { href: "#/admin/tests", class: "btn ghost mt" }, "📚 Testlar tarixi"),
      h("a", { href: "#/admin/scan", class: "btn ghost mt" }, "📷 O'quvchilarni skanerlash"),
      h("a", { href: "#/admin/review", class: "btn ghost mt" }, `🔎 Skanlarni tekshirish (${d.pending_review})`),
      h("a", { href: "#/admin/students", class: "btn ghost mt" }, "👥 O'quvchilar va ID"),
      h("a", { href: "#/admin/settings", class: "btn ghost mt" }, "⚙️ Sozlamalar"),
      isOwner() ? h("a", { href: "#/admin/admins", class: "btn ghost mt" }, "👮 Adminlar") : null);
  } catch (e) { err(e); }
}

export async function tests(root) {
  mount(root, pageHeader("Testlar tarixi"), skeletons(4));
  try {
    const { items } = await get("/api/admin/tests?limit=60");
    mount(root, back("#/admin"), pageHeader("Testlar tarixi", null, h("a", { href: "#/admin/test/new", class: "btn sm" }, "➕")),
      items.length ? items.map((t) => h("a", { class: "card tap", href: t.status === "draft" ? `#/admin/test/${t.id}/edit` : `#/admin/test/${t.id}` },
        h("div", { class: "row between" }, h("div", {}, h("b", {}, tname(t)), h("p", { class: "small" }, `#${t.public_code} • ${fmtDate(t.created_at)}`)),
          h("div", { class: "center" }, chip(t.status, t.status), h("p", { class: "small" }, `${t.results} natija`))))) : empty("📚", "Hali test yaratilmagan"));
  } catch (e) { err(e); }
}

export function newTest(root) {
  const code = h("input", { class: "codeinput", inputmode: "numeric", maxlength: 4, placeholder: "0000" });
  code.addEventListener("input", () => { code.value = code.value.replace(/\D/g, "").slice(0, 4); });
  const name = h("input", { placeholder: "Masalan: Matematika, 1-variant", maxlength: 120 });
  const btn = h("button", { class: "btn mt", onclick: async () => {
    if (name.value.trim().length < 2) return toast("Test nomini yozing", "err");
    if (code.value.length !== 4) return toast("Test ID 4 xonali bo'lishi kerak (0000–9999)", "err");
    btn.disabled = true;
    try { const t = await post("/api/admin/tests", { public_code: code.value, name: name.value.trim() }); location.hash = `#/admin/test/${t.id}/edit`; }
    catch (e) { err(e); btn.disabled = false; }
  } }, "Davom etish: javoblarni belgilash");
  mount(root, back("#/admin"), pageHeader("Yangi test"), h("div", { class: "card" },
    h("label", {}, "Test nomi"), name,
    h("label", {}, "4 xonali test ID (skanerlash uchun)"), code, h("p", { class: "small" }, "Takrorlanmaydi: arxivlangan test ID si ham band qoladi."), btn));
}

export async function editTest(root, params) {
  mount(root, pageHeader("Javoblar kaliti"), skeletons(4));
  try {
    const t = await get("/api/admin/tests/" + params.id);
    if (t.status !== "draft") { location.hash = `#/admin/test/${t.id}`; return; }
    // Yagona format: 45 savol / 55 maydon. 1–35: test (1–32 A–D, 33–35 A–F); 36–45: har birida (a) va (b) ALOHIDA qism.
    const MCQ = 35, OPEN_FROM = 36, OPEN_TO = 45, TOTAL = 55;
    const letters = (q) => (q >= 33 ? "ABCDEF" : "ABCD");
    const ans = {}; Object.entries(t.answers).forEach(([k, v]) => { if (/^\d+$/.test(k) && +k <= MCQ) ans[k] = v; });
    const counter = h("b", {}), bar = h("div", {}), cells = {};
    const refresh = () => {
      const n = Object.keys(ans).length + Object.keys(pans).length;
      counter.textContent = `${n} / ${TOTAL}`; bar.style.width = (n / TOTAL * 100) + "%";
      for (let q = 1; q <= MCQ; q++) cells[q].forEach((b, i) => b.classList.toggle("sel", ans[q] === letters(q)[i]));
      for (const [k, bt] of Object.entries(pcells)) bt.forEach((b, i) => b.classList.toggle("sel", pans[k] === ["T", "N"][i]));
      activate.disabled = n !== TOTAL;
    };
    const mcqRows = Array.from({ length: MCQ }, (_, i) => {
      const q = i + 1;
      const btns = letters(q).split("").map((L) => h("button", { onclick: () => { if (ans[q] === L) delete ans[q]; else ans[q] = L; refresh(); } }, L));
      cells[q] = btns;
      return h("div", { class: "krow" }, h("span", { class: "n" }, q), btns);
    });
    // 36–45: har bir qism uchun to'g'ri holat — "Bo'yalsin" (T) yoki "Bo'sh" (N)
    const pans = {};
    const pcells = {};
    for (let q = OPEN_FROM; q <= OPEN_TO; q++) for (const p of ["a", "b"]) { const k = `${q}${p}`; if (t.answers[k] === "T" || t.answers[k] === "N") pans[k] = t.answers[k]; }
    const openRows = Array.from({ length: OPEN_TO - OPEN_FROM + 1 }, (_, i) => {
      const q = OPEN_FROM + i;
      const mk = (p) => {
        const k = `${q}${p}`;
        const bt = [["T", "Bo'yalsin"], ["N", "Bo'sh"]].map(([v, txt]) => h("button", { onclick: () => { if (pans[k] === v) delete pans[k]; else pans[k] = v; refresh(); } }, txt));
        pcells[k] = bt;
        return h("span", { class: "row" }, h("span", { class: "muted" }, `(${p})`), bt);
      };
      return h("div", { class: "krow" }, h("span", { class: "n" }, q), mk("a"), mk("b"));
    });
    const save = async () => {
      const answers = { ...ans, ...pans };
      await put(`/api/admin/tests/${t.id}/answers`, { answers, replace: true });
    };
    const activate = h("button", { class: "btn ok", disabled: true, onclick: async () => {
      if (!await confirmDialog({ title: `«${tname(t)}» testini faollashtirasizmi?`, text: "Faollashtirilgach javoblar kalitini o'zgartirib bo'lmaydi.", confirmText: "Faollashtirish" })) return;
      try { await save(); await post(`/api/admin/tests/${t.id}/activate`); toast("Test faollashtirildi", "ok"); location.hash = `#/admin/test/${t.id}`; } catch (e) { err(e); }
    } }, "✅ Tasdiqlash va faollashtirish");
    mount(root, back("#/admin/tests"), pageHeader(tname(t), `#${t.public_code} • Javoblar kaliti`),
      h("div", { class: "card" }, h("div", { class: "row between" }, h("span", { class: "muted" }, "Belgilandi (45 savol = 55 maydon)"), counter), h("div", { class: "progress mt" }, bar)),
      h("h2", {}, "1–35-savollar (test)"), h("div", { class: "keygrid" }, h("div", {}, mcqRows)),
      h("h2", {}, "36–45-savollar: (a) va (b) alohida"),
      h("p", { class: "small" }, "O'quvchi (a) va (b) doirasini o'zi bo'yaydi. Har bir qism uchun to'g'ri holatni tanlang: «Bo'yalsin» yoki «Bo'sh» qolsin."),
      h("div", { class: "keygrid" }, h("div", {}, openRows)),
      h("div", { class: "grid2 mt" },
        h("button", { class: "btn ghost", onclick: async () => { try { await save(); toast("Draft saqlandi", "ok"); } catch (e) { err(e); } } }, "💾 Saqlash (draft)"),
        h("button", { class: "btn ghost", onclick: async () => { if (await confirmDialog({ title: "Hamma javoblarni tozalaysizmi?", danger: true, confirmText: "Tozalash" })) { Object.keys(ans).forEach((k) => delete ans[k]); Object.keys(pans).forEach((k) => delete pans[k]); refresh(); } } }, "🧹 Tozalash")),
      h("div", { class: "mt sticky" }, activate));
    refresh();
  } catch (e) { err(e); }
}

export async function testDetail(root, params) {
  mount(root, pageHeader("Test"), skeletons(4));
  const load = async () => {
    try {
      const [t, r] = await Promise.all([get("/api/admin/tests/" + params.id), get(`/api/admin/tests/${params.id}/results`)]);
      const s = t.summary;
      const finishBtn = t.status === "active" ? h("button", { class: "btn danger mt", onclick: () => finish(t) }, "🏁 Testni yakunlash") : null;
      const rename = h("button", { class: "btn ghost sm", onclick: async () => {
        const nm = await confirmDialog({ title: "Test nomini o'zgartirish", confirmText: "Saqlash", input: { label: "Yangi nom", placeholder: tname(t), min: 2 } });
        if (!nm) return;
        try { await put(`/api/admin/tests/${t.id}/name`, { name: nm }); toast("Saqlandi", "ok"); await load(); } catch (e) { err(e); }
      } }, "✏️ Nomi");
      mount(root, back("#/admin/tests"), pageHeader(tname(t), `#${t.public_code}`, h("div", { class: "center" }, chip(t.status, t.status), rename)),
        t.status === "active" ? h("div", { class: "card" }, h("p", {}, "Barcha titullar skanerlanib, tekshiruv tugagach testni yakunlang: reyting, ball va daraja (C…A+) qayd etiladi."), finishBtn) : null,
        h("div", { class: "grid3" }, stat(r.stats.participants, "Qatnashchi"), stat(r.stats.max, "Eng yuqori"), stat(r.stats.avg, "O'rtacha"),
          stat(r.stats.min, "Eng past"), stat(s.pending_review, "Tekshiruvda"), stat(s.failed, "Xato skan")),
        t.status === "active" ? h("a", { href: `#/admin/scan?code=${t.public_code}`, class: "btn mt" }, "📷 Skanerlash") : null,
        s.pending_review ? h("a", { href: `#/admin/review?test=${t.id}`, class: "btn ghost mt" }, `🔎 Tekshirish (${s.pending_review})`) : null,
        h("h2", {}, "Reyting"),
        r.items.length ? h("div", { class: "card" }, h("table", { class: "table" },
          h("thead", {}, h("tr", {}, ["#", "ID", "Ism", "T", "1–35", "36–45", "N", "B", "Ball", "Daraja"].map((x) => h("th", {}, x)))),
          h("tbody", {}, r.items.map((i) => h("tr", {}, h("td", { class: "num" }, i.rank), h("td", {}, i.student_code),
            h("td", {}, h("a", { href: `#/admin/scan/${i.scan_id}?result=${i.result_id}` }, i.full_name)),
            h("td", { class: "num" }, i.correct), h("td", { class: "num" }, i.mcq_correct), h("td", { class: "num" }, i.open_correct),
            h("td", { class: "num" }, i.wrong), h("td", { class: "num" }, i.blank), h("td", { class: "num" }, i.score == null ? "—" : i.score.toFixed(1)), h("td", {}, h("b", {}, i.level + (i.approx && i.level !== "—" ? "*" : ""))))))),
          r.items.some((i) => i.approx) ? h("p", { class: "small" }, "* Taxminiy: qatnashchilar 30 tadan kam — ball to'g'ri javoblar ulushidan (0–75) hisoblangan. 30+ qatnashchida Rasch bo'yicha aniqlanadi.") : null) : empty("📭", "Hali natija yo'q"),
        t.status !== "draft" && r.items.length >= 2 ? h("button", { class: "btn ghost mt", onclick: async () => { try { const x = await post(`/api/admin/tests/${t.id}/rasch`, {}); toast(`Ball/daraja hisoblandi (${x.persons} o'quvchi${x.converged ? "" : ", yaqinlashmadi"})`, "ok"); await load(); } catch (e) { err(e); } } }, "📐 Ball va darajani qayta hisoblash (Rasch)") : null,
        h("h2", {}, "Fayllar"), exportsBox(t));
    } catch (e) { err(e); }
  };
  await load();

  async function finish(t) {
    const sum = await get(`/api/admin/tests/${t.id}/finish-summary`);
    const lines = `Skanlar: ${sum.scans_total} • Natijalar: ${sum.results} • Tekshiruvda: ${sum.pending_review} • Jarayonda: ${sum.in_progress} • Xato: ${sum.failed}`;
    try {
      if (sum.pending_total > 0) {
        const note = await confirmDialog({ title: `⚠️ «${tname(t)}»: tekshirilmagan skanlar bor`, text: lines + ". Baribir yakunlasangiz bu skanlar natijaga kirmaydi. Sababini yozing:", danger: true, confirmText: "Baribir yakunlash", input: { label: "Qayd (majburiy)", min: 5 } });
        if (!note) return;
        await post(`/api/admin/tests/${t.id}/finish`, { force: true, note });
      } else {
        if (!await confirmDialog({ title: `«${tname(t)}» yakunlansinmi?`, text: lines + ". Yakunlangach natijalar faqat audit bilan tuzatiladi.", confirmText: "Yakunlash", danger: true })) return;
        await post(`/api/admin/tests/${t.id}/finish`, {});
      }
      toast("Test yakunlandi", "ok"); await load();
    } catch (e) { err(e); }
  }
}

function exportsBox(t) {
  const list = h("div", {});
  const refresh = async () => {
    const { items } = await get(`/api/admin/tests/${t.id}/exports`);
    mount(list, items.slice(0, 6).map((f) => h("div", { class: "list-item" },
      h("div", { class: "grow" }, h("b", {}, f.kind.toUpperCase()), h("p", { class: "small" }, `${f.name} • ${fmtDate(f.created_at)}`)),
      h("button", { class: "btn ghost sm", onclick: async () => { try { await post(`/api/admin/exports/${f.id}/send-telegram`); toast("Telegramga yuborildi", "ok"); } catch (e) { err(e); } } }, "📨"),
      h("button", { class: "btn ghost sm", onclick: async () => {
        try { const url = await blobUrl(`/api/admin/exports/${f.id}/download`); const a = h("a", { href: url, download: f.name }); document.body.append(a); a.click(); a.remove(); } catch (e) { err(e); }
      } }, "⬇️"))));
  };
  const gen = async (kinds) => {
    try {
      const r = await post(`/api/admin/tests/${t.id}/exports`, { kinds });
      let sent = true;
      for (const f of r.files) { try { await post(`/api/admin/exports/${f.id}/send-telegram`); } catch (e) { sent = false; } }
      toast(sent ? "Fayl tayyor va botga yuborildi 📨" : "Fayl tayyor (botga yuborib bo'lmadi: botda /start bosing)", sent ? "ok" : "err");
      await refresh();
    } catch (e) { err(e); }
  };
  refresh().catch(() => {});
  return h("div", { class: "card" },
    t.status === "finished" ? null : h("p", { class: "small" }, "Test hali yakunlanmagan: fayllarda oraliq natijalar bo'ladi."),
    h("div", { class: "grid3" }, h("button", { class: "btn sm", onclick: () => gen(["xlsx"]) }, "Excel"), h("button", { class: "btn sm", onclick: () => gen(["pdf"]) }, "PDF"), h("button", { class: "btn sm ghost", onclick: () => gen(["csv"]) }, "CSV")), list);
}

// ------------------------------------------------------------------- review / tuzatish
// Maydon uchun variantlar: 1–32 A–D, 33–35 A–F, 36(a)/(b): faqat T ("to'g'ri") yoki bo'sh
const optionsFor = (q) => (q >= 36 ? ["T", "BLANK"] : q >= 33 ? ["A", "B", "C", "D", "E", "F", "BLANK"] : ["A", "B", "C", "D", "BLANK"]);
const optText = (v) => (v === "BLANK" ? "Bo'sh" : v === "T" ? "To'g'ri" : v);
const pickDialog = (a, cur) => new Promise((resolve) => {
  const close = (v) => { o.remove(); resolve(v); };
  const o = h("div", { class: "overlay-modal", onclick: (e) => e.target === o && close(null) },
    h("div", { class: "modal" }, h("h1", {}, `Savol ${a.label}`), h("p", {}, `Hozir: ${cur || "—"}`),
      h("div", { class: "picker" }, optionsFor(a.q).map((v) => h("button", { onclick: () => close(v) }, optText(v))))));
  document.body.append(o);
});

export async function reviewList(root, _p, query) {
  mount(root, pageHeader("Skanlarni tekshirish"), skeletons(3));
  try {
    const test = query.get("test");
    const { items } = await get("/api/admin/review" + (test ? `?test_id=${test}` : ""));
    mount(root, back("#/admin"), pageHeader("Skanlarni tekshirish", `${items.length} ta kutmoqda`),
      items.length ? items.map((s) => h("a", { class: "card tap", href: `#/admin/scan/${s.id}` },
        h("div", { class: "row between" }, h("div", {}, h("b", {}, s.student_name || `ID ${s.id_read || "o'qilmadi"}`), h("p", { class: "small" }, `${tname({ name: s.test_name })} • #${s.test_code}`),
          ...s.reasons.slice(0, 3).map((r) => h("p", { class: "small" }, "• " + r.text))), chip("NEEDS_REVIEW", "NEEDS_REVIEW")))) : empty("✅", "Hamma skan tekshirilgan"));
  } catch (e) { err(e); }
}

export async function scanDetail(root, params, query) {
  mount(root, pageHeader("Skan"), spinner());
  try {
    const [s, tpl] = await Promise.all([get("/api/admin/scans/" + params.id), get("/api/template")]);
    const resultId = query.get("result");
    const review = s.status === "NEEDS_REVIEW", correctMode = !review && resultId && ["AUTO_OK", "CONFIRMED"].includes(s.status);
    const overrides = {};
    let sheetImg = null;
    if (s.has_sheet) { sheetImg = new Image(); sheetImg.src = await blobUrl(`/api/admin/scans/${s.id}/sheet.jpg`); await new Promise((r) => { sheetImg.onload = r; sheetImg.onerror = r; }); }

    const crop = (q) => {
      const c = h("canvas", { class: "crop" }); const pts = tpl.answers[String(q)];
      if (!sheetImg || !pts) return c;
      const x0 = Math.min(...pts.map((p) => p[0])) - 18, x1 = Math.max(...pts.map((p) => p[0])) + 18, y = pts[0][1];
      const w = x1 - x0, hh = 34; c.width = w * 2; c.height = hh * 2;
      c.getContext("2d").drawImage(sheetImg, x0, y - hh / 2, w, hh, 0, 0, c.width, c.height);
      return c;
    };
    const cardFor = (a) => {
      const pickers = h("div", { class: "picker" });
      const sel = () => [...pickers.children].forEach((b) => b.classList.toggle("sel", overrides[a.label] === b.dataset.v));
      optionsFor(a.q).forEach((v) => pickers.append(h("button", { dataset: { v }, onclick: () => { overrides[a.label] = v; sel(); } }, optText(v))));
      if (a.status === "MULTIPLE_MARK") pickers.append(h("button", { dataset: { v: "MULTIPLE_MARK" }, onclick: () => { overrides[a.label] = "MULTIPLE_MARK"; sel(); } }, "Ko'p"));
      const f = a.fills || {};
      return h("div", { class: "card" }, h("div", { class: "row between" }, h("b", {}, `Savol ${a.label}`), chip(a.status, a.status)),
        crop(a.q), h("p", { class: "small" }, Object.entries(f).map(([k, v]) => `${k === "T" ? "to'g'ri" : k} ${v}`).join(" • ")), pickers);
    };

    const head = [back(review ? "#/admin/review" : "#/admin/tests"), pageHeader(s.student ? s.student.name : tname({ name: s.test_name }), `${tname({ name: s.test_name })} • #${s.test_code} • urinish ${s.attempt_no}`, chip(s.status, s.status))];
    const info = h("div", { class: "card" },
      h("p", {}, `ID o'qildi: ${s.id_read || "—"}` + (s.student ? ` → ${s.student.name} (${s.student.code})` : " → topilmadi")),
      s.ocr_name ? h("p", {}, `Titul ismi (OCR): ${s.ocr_name}` + (s.ocr_match_score != null ? ` • moslik ${(s.ocr_match_score * 100).toFixed(0)}%` : "")) : null,
      s.result && (review || correctMode) ? h("p", {}, "Daraja: ", h("b", {}, s.result.level + (s.result.approx ? "*" : "")), s.result.score == null ? "" : ` • ${s.result.score.toFixed(1)} ball`) : null,
      ...s.reasons.map((r) => h("p", {}, "• " + r.text)));

    if (!review && !correctMode) { mount(root, ...head, info, resultView(s)); return; }

    const code = h("input", { inputmode: "numeric", maxlength: 4, placeholder: "O'quvchi ID (4 xona)", value: s.student ? s.student.code || "" : "" });
    const body = [];
    const flagged = s.answers.filter((a) => (review ? ["UNCERTAIN", "MULTIPLE_MARK"].includes(a.status) : false));
    if (review) {
      body.push(h("label", {}, "O'quvchi ID (kerak bo'lsa tuzating)"), code, h("h2", {}, `Ko'rib chiqish: ${flagged.length} ta maydon`), ...flagged.map(cardFor));
    } else {
      const grid = h("div", { class: "answers" }, s.answers.map((a) => {
        const cell = h("div", { class: "ans tap", onclick: async () => { const v = await pickDialog(a, overrides[a.label] || a.value || a.status); if (v) { overrides[a.label] = v; cell.querySelector("b").textContent = v === "BLANK" ? "—" : v; cell.classList.add("warn"); } } },
          h("span", { class: "muted" }, a.label), h("b", {}, a.status === "ANSWERED" ? a.value : a.status === "BLANK" ? "—" : a.status === "MULTIPLE_MARK" ? "×" : "?"));
        return cell;
      }));
      body.push(h("h2", {}, "Tuzatish (audit bilan)"), h("p", { class: "small" }, "Savolni bosib yangi javobni tanlang."), grid);
    }
    const act = review ? [
      h("button", { class: "btn ok", onclick: async () => {
        try { await post(`/api/admin/scans/${s.id}/resolve`, { student_code: code.value.trim() || null, overrides }); toast("Tasdiqlandi", "ok"); location.hash = "#/admin/review"; }
        catch (e) { if (e.code === "uncertain_remaining") toast(`Hal qilinmagan savollar: ${e.extra.qs.join(", ")}`, "err"); else err(e); }
      } }, "✅ Tasdiqlash"),
      h("button", { class: "btn danger", onclick: async () => { if (await confirmDialog({ title: "Skanni rad etasizmi?", danger: true, confirmText: "Rad etish" })) { try { await post(`/api/admin/scans/${s.id}/reject`); location.hash = "#/admin/review"; } catch (e) { err(e); } } } }, "Rad etish"),
    ] : [h("button", { class: "btn ok", onclick: async () => {
      if (!Object.keys(overrides).length) return toast("Hech narsa o'zgartirilmadi", "err");
      const reason = await confirmDialog({ title: "Natijani tuzatish", text: "Sabab audit logga yoziladi.", confirmText: "Tuzatish", input: { label: "Sabab", min: 5 } });
      if (!reason) return;
      try { const r = await post(`/api/admin/results/${resultId}/correct`, { overrides, reason }); toast(`To'g'ri: ${r.before.correct} → ${r.after.correct}`, "ok"); history.back(); } catch (e) { err(e); }
    } }, "💾 Tuzatishni saqlash")];
    mount(root, ...head, info,
      sheetImg ? h("details", { class: "card" }, h("summary", {}, "Butun titulni ko'rish"), h("img", { class: "sheetimg", src: sheetImg.src, alt: "titul" })) : null,
      ...body, h("div", { class: "grid2 mt sticky" }, act));
  } catch (e) { err(e); }
}

// ------------------------------------------------------------------- o'quvchilar va ID
export async function students(root) {
  const list = h("div", {}), q = h("input", { placeholder: "Ism yoki 4 xonali ID bo'yicha qidirish" });
  let timer = null;
  const load = async () => {
    mount(list, skeletons(3));
    try {
      const { items, total } = await get(`/api/admin/students?limit=50&q=${encodeURIComponent(q.value.trim())}`);
      mount(list, h("p", { class: "small" }, `${total} ta o'quvchi`), items.length ? items.map((s) => h("div", { class: "list-item" },
        h("div", { class: "grow" }, h("b", {}, s.full_name)), h("b", { class: "sid" }, s.student_code || "—"))) : empty("👥", "Topilmadi"));
    } catch (e) { err(e); }
  };
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 350); });
  const names = h("textarea", { rows: 5, placeholder: "Har qatorga bitta ism-familiya:\nAbdullaxo'ja Bahodirov\nMalika Karimova" });
  const result = h("div", {});
  const add = h("button", { class: "btn mt", onclick: async () => {
    const lines = names.value.split("\n").map((x) => x.trim()).filter(Boolean);
    if (!lines.length) { toast("Ism-familiya yozing", "err"); return; }
    try {
      const r = await post("/api/admin/students/bulk", { names: lines });
      mount(result, h("div", { class: "card" }, h("b", {}, `✅ ${r.created.length} ta o'quvchi qo'shildi`),
        r.created.map((s) => h("div", { class: "list-item" }, h("div", { class: "grow" }, s.full_name), h("b", { class: "sid" }, s.student_code))),
        r.skipped ? h("p", { class: "small" }, `⚠️ ${r.skipped} ta qator noto'g'ri bo'lgani uchun o'tkazib yuborildi`) : null));
      names.value = ""; load();
    } catch (e) { err(e); }
  } }, "Qo'shish va ID berish");
  mount(root, back("#/admin"), pageHeader("O'quvchilar va ID", "Har biriga avtomatik 4 xonali ID beriladi"),
    h("div", { class: "card" }, names, add), result, h("div", { class: "row" }, h("div", { class: "grow" }, q)), list);
  load();
}

export async function settings(root) {
  mount(root, pageHeader("Sozlamalar"), skeletons(3));
  try {
    const s = await get("/api/admin/settings");
    const save = async (key, value) => { try { await put("/api/admin/settings", { key, value }); toast("Saqlandi", "ok"); } catch (e) { err(e); } };
    const sw = (key, label, hint) => { const cb = h("input", { type: "checkbox", checked: s[key], onchange: () => save(key, cb.checked) }); cb.style.width = "auto"; return h("div", { class: "list-item" }, h("div", { class: "grow" }, h("b", {}, label), h("p", { class: "small" }, hint)), cb); };
    mount(root, back("#/admin"), pageHeader("Sozlamalar"), h("div", { class: "card" },
      sw("review_multiple_marks", "Ko'p belgini tekshiruvga yuborish", "Bir savolda 2+ doira bo'lsa admin ko'radi")));
  } catch (e) { err(e); }
}

export async function admins(root) {
  if (!isOwner()) { location.hash = "#/admin"; return; }
  const list = h("div", {});
  const load = async () => {
    mount(list, skeletons(2));
    try {
      const { items } = await get("/api/admin/admins");
      mount(list, items.length ? items.map((a) => h("div", { class: "list-item" },
        h("div", { class: "grow" }, h("b", {}, a.full_name), h("p", { class: "small" }, `ID ${a.telegram_id}`)),
        h("button", { class: "btn danger sm", onclick: async () => {
          if (!await confirmDialog({ title: "Adminlikdan olasizmi?", text: a.full_name, danger: true, confirmText: "O'chirish" })) return;
          try { await del(`/api/admin/admins/${a.telegram_id}`); toast("O'chirildi", "ok"); load(); } catch (e) { err(e); }
        } }, "O'chirish"))) : empty("👮", "Hali qo'shimcha admin yo'q"));
    } catch (e) { err(e); }
  };
  const id = h("input", { inputmode: "numeric", maxlength: 16, placeholder: "Masalan: 123456789" });
  id.addEventListener("input", () => { id.value = id.value.replace(/\D/g, ""); });
  const name = h("input", { maxlength: 120, placeholder: "Ism-familiya" });
  const add = h("button", { class: "btn mt", onclick: async () => {
    if (!id.value) { toast("Telegram ID yozing", "err"); return; }
    add.disabled = true;
    try {
      const r = await post("/api/admin/admins", { telegram_id: id.value, full_name: name.value.trim() });
      toast(r.notified ? "Admin qo'shildi va unga xabar yuborildi" : "Admin qo'shildi. U botda /start bossin", "ok");
      id.value = ""; name.value = ""; load();
    } catch (e) { err(e); }
    add.disabled = false;
  } }, "Admin qo'shish");
  mount(root, back("#/admin"), pageHeader("Adminlar"),
    h("div", { class: "card" }, h("label", {}, "Telegram ID"), id, h("p", { class: "small" }, "Qo'shiladigan odam botga /start bossa, ID raqamini ko'radi."),
      h("label", {}, "Ismi"), name, add), list);
  load();
}
