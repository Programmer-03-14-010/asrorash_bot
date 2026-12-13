import { ApiError, api, get, isAdmin, post } from "../api.js";
import { chip, clear, empty, h, mount, pageHeader, spinner, tname, toast } from "../ui.js";
import { Camera, cameraSupported } from "../camera.js";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));

export function resultView(scan, { onRetry, onNext } = {}) {
  const box = h("div", {});
  const st = scan.status;
  const r = scan.result;
  if ((st === "AUTO_OK" || st === "CONFIRMED") && r) {
    box.append(
      h("div", { class: "card center" },
        h("p", {}, `${r.student_name} • ID ${r.student_code} • ${r.test_name || "Nomsiz test"}`),
        h("div", { class: "big" }, `${r.correct} / ${r.total}`),
        h("p", {}, `${r.percent.toFixed(2)}%` + (r.rank ? ` • ${r.rank}-o'rin` : "")),
        h("p", {}, "Daraja: ", h("b", { class: "big" }, r.level + (r.approx ? "*" : "")), r.score == null ? "" : ` • ${r.score.toFixed(1)} ball (0–75)`),
        r.approx ? h("p", { class: "small" }, `* Taxminiy: qatnashchilar ${r.participants} ta (30 tadan kam). Ball to'g'ri javoblar ulushidan olingan; 30+ qatnashchida Rasch bo'yicha aniqlanadi.`) : null,
        r.final ? null : h("p", { class: "small" }, "Oraliq natija: test yakunlangach reyting chiqadi, daraja o'zgarishi mumkin")),
      h("div", { class: "grid3" },
        stat(r.correct, "To'g'ri"), stat(r.wrong, "Noto'g'ri"), stat(r.blank, "Bo'sh"),
        stat(`${r.mcq_correct}/${r.mcq_total}`, "1–35 to'g'ri"), stat(`${r.open_correct}/${r.open_total}`, "36–45 to'g'ri (a/b)"), r.score == null ? null : stat(r.score.toFixed(1), "Ball (0–75)"), stat(r.multiple, "Ko'p belgi"), stat(r.uncertain, "Noaniq"), stat(r.total, "Jami maydon")),
      h("h2", {}, "Maydonlar bo'yicha (45 savol / 55 maydon)"),
      r.key_revealed ? null : h("p", { class: "small" }, "To'g'ri javoblar test yakunlangach ko'rsatiladi."),
      h("div", { class: "answers" }, r.table.map((a) => {
        const cls = a.is_correct === true ? "ok" : a.is_correct === false ? "bad" : a.status === "ANSWERED" ? "" : "warn";
        const label = a.status === "ANSWERED" ? (a.value === "T" ? "●" : a.value) : a.status === "BLANK" ? "—" : a.status === "MULTIPLE_MARK" ? "×" : "?";
        return h("div", { class: "ans " + cls }, h("span", { class: "muted" }, a.label || a.q), h("b", {}, label), a.correct && a.is_correct === false ? h("span", { class: "small" }, "✓" + a.correct) : null);
      })));
  } else if (st === "NEEDS_REVIEW") {
    box.append(h("div", { class: "card" }, h("h1", {}, "🔎 Admin tekshiruvida"),
      h("p", {}, "Ba'zi javoblar yoki ID aniq o'qilmadi. Natija admin tasdiqlagach chiqadi."),
      ...scan.reasons.map((x) => h("p", {}, "• " + x.text))));
  } else if (st === "INVALID_IMAGE") {
    box.append(h("div", { class: "card" }, h("h1", {}, "📷 Rasm yaroqsiz"), ...scan.reasons.map((x) => h("p", {}, "• " + x.text))));
  } else if (st === "REJECTED") {
    box.append(h("div", { class: "card" }, h("h1", {}, "Skan rad etildi"), h("p", {}, "Qayta skanerlang yoki adminga murojaat qiling.")));
  } else {
    box.append(h("div", { class: "card" }, h("h1", {}, "Xatolik"), h("p", {}, "Skanni qayta ishlab bo'lmadi. Qayta urinib ko'ring.")));
  }
  const retry = ["NEEDS_REVIEW", "INVALID_IMAGE", "REJECTED", "FAILED"].includes(st);
  const btns = [];
  if (retry && onRetry) btns.push(h("button", { class: "btn", onclick: onRetry }, "📷 Qayta skanerlash"));
  if (onNext) btns.push(h("button", { class: "btn ghost", onclick: onNext }, "Keyingi titul"));
  if (btns.length) box.append(h("div", { class: "grid2 mt" }, btns));
  return box;
}
const stat = (n, l) => h("div", { class: "stat" }, h("b", {}, n), h("span", {}, l));

async function pollScan(id, onTick) {
  for (let i = 0; i < 120; i++) {
    const s = await get("/api/scans/" + id);
    if (!["QUEUED", "PROCESSING"].includes(s.status)) return s;
    onTick && onTick(s, i);
    await sleep(i < 5 ? 800 : 1500);
  }
  throw new ApiError(0, "network");
}

export function renderScan(root, query) {
  let cam = null;
  const admin = isAdmin();
  const cleanup = () => { if (cam) { cam.stop(); cam = null; } };
  const stepCode = (preset = "") => {
    cleanup();
    const list = h("div", {}, spinner());
    mount(root, pageHeader(admin ? "O'quvchilarni skanerlash" : "Testni tekshirish", "Testni tanlang"), list);
    const open = async (code, btn) => {
      if (btn) btn.disabled = true;
      try { const ex = await post("/api/tests/lookup", { code }); stepCamera(ex); }
      catch (e) { toast(e.text || "Xatolik", "err"); if (btn) btn.disabled = false; }
    };
    get("/api/admin/tests?status=active&limit=100").then(({ items }) => {
      if (preset.length === 4 && items.some((t) => t.public_code === preset)) { open(preset); return; }
      mount(list, items.length ? items.map((t) => {
        const card = h("button", { class: "card tap btnlike" }, h("b", {}, tname(t)), h("p", { class: "small" }, `#${t.public_code} • ${t.results} natija`));
        card.addEventListener("click", () => open(t.public_code, card));
        return card;
      }) : empty("📭", "Faol test yo'q. Avval testni faollashtiring."));
    }).catch((e) => toast(e.text || "Xatolik", "err"));
  };

  const stepCamera = (exam) => {
    const status = h("div", { class: "hint" }, "Kamera ishga tushmoqda…");
    const video = h("video", { playsinline: true, muted: true, autoplay: true });
    const overlay = h("canvas", { class: "overlay" });
    const camBox = h("div", { class: "cam" }, video, overlay, status);
    const shoot = h("button", { class: "btn", disabled: true }, "📸 Suratga olish");
    const fileCam = h("input", { type: "file", accept: "image/*", capture: "environment", hidden: true });
    const fileGal = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp", hidden: true });
    const send = async (blob) => { cleanup(); await upload(exam, blob); };
    fileCam.addEventListener("change", () => fileCam.files[0] && send(fileCam.files[0]));
    fileGal.addEventListener("change", () => fileGal.files[0] && send(fileGal.files[0]));
    shoot.addEventListener("click", async () => { shoot.disabled = true; send(await cam.capture()); });
    mount(root,
      pageHeader(exam.name || "Nomsiz test", `#${exam.public_code} • Titulni ramkaga joylang`, h("button", { class: "btn ghost sm", onclick: () => stepCode() }, "↩")),
      camBox, h("div", { class: "mt" }, shoot),
      h("div", { class: "grid2 mt" },
        h("button", { class: "btn ghost", onclick: () => fileCam.click() }, "Kamera (qo'lda)"),
        h("button", { class: "btn ghost", onclick: () => fileGal.click() }, "🖼 Galereya")),
      fileCam, fileGal,
      h("p", { class: "small center" }, "4 ta burchakdagi qora kvadrat ramkada ko'rinsin, yorug'lik tekis bo'lsin."));
    if (!cameraSupported()) { status.textContent = "Kamera mavjud emas: «Kamera (qo'lda)» yoki galereyadan foydalaning"; return; }
    cam = new Camera(video, overlay, (r) => { status.textContent = r.hint; shoot.disabled = !r.ok; camBox.classList.toggle("ready", r.ok); });
    cam.start().catch(() => { status.textContent = "Kamera ruxsati yo'q. «Kamera (qo'lda)» yoki galereyadan foydalaning."; });
  };

  const upload = async (exam, blob) => {
    mount(root, h("div", { class: "card center" }, spinner(), h("h1", {}, "Yuklanmoqda…"), h("p", {}, "Titul tekshirilmoqda, bir necha soniya kuting.")));
    const form = new FormData();
    form.append("test_code", exam.public_code);
    form.append("image", blob, "scan.jpg");
    try {
      const up = await api("/api/scans", { method: "POST", form, headers: { "Idempotency-Key": uuid() } });
      const scan = await pollScan(up.id);
      const retry = () => stepCamera(exam);
      mount(root, pageHeader("Natija", exam.name || `#${exam.public_code}`),
        resultView(scan, { onRetry: retry, onNext: admin ? retry : null }),
        h("div", { class: "mt" }, h("button", { class: "btn ghost", onclick: () => stepCode() }, "Boshqa test")));
    } catch (e) {
      toast(e.text || "Xatolik", "err");
      mount(root, h("div", { class: "card" }, h("h1", {}, "Yuborib bo'lmadi"), h("p", {}, e.text || "Xatolik"),
        h("button", { class: "btn mt", onclick: () => stepCamera(exam) }, "Qayta urinish")));
    }
  };

  stepCode(query.get("code") || "");
  return cleanup;
}
