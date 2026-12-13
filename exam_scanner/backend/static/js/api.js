const tg = window.Telegram && window.Telegram.WebApp;
let token = null;
export let profile = null;

const MESSAGES = {
  admin_only: "Bu ilova faqat administratorlar uchun.",
  owner_only: "Adminlarni faqat asosiy admin boshqaradi.", bad_admin_id: "Telegram ID faqat raqam bo'ladi.",
  already_admin: "Bu odam allaqachon admin.", admin_not_found: "Admin topilmadi.", owner_protected: "Asosiy adminni o'chirib bo'lmaydi.",
  invalid_init_data: "Ilovani Telegram ichidan oching.",
  exam_not_found: "Bunday test topilmadi.", exam_not_active: "Bu test hozir faol emas.",
  code_taken: "Bu kod band. Boshqasini tanlang.", key_incomplete: "Javoblar kaliti to'liq emas (45 savol = 55 maydon).",
  key_locked: "Faollashtirilgan testning javoblarini o'zgartirib bo'lmaydi.",
  no_student_id: "Sizga hali o'quvchi ID berilmagan. Admin ID berishini kuting.",
  already_submitted: "Siz bu testni allaqachon topshirgansiz.", scan_in_progress: "Oldingi skaningiz hali qayta ishlanmoqda.",
  attempt_limit: "Urinishlar limiti tugadi. Adminga murojaat qiling.", rate_limited: "Juda tez-tez so'rov. Biroz kuting.",
  file_too_large: "Rasm juda katta.", unsupported_format: "Faqat JPG, PNG yoki WEBP rasm qabul qilinadi.",
  corrupt_image: "Rasm buzilgan.", image_too_large: "Rasm o'lchami juda katta.", queue_unavailable: "Server band, qayta urinib ko'ring.",
  uncertain_remaining: "Hali hal qilinmagan noaniq javoblar bor.", pending_scans: "Tekshirilmagan skanlar bor.",
  force_note_required: "Majburiy yakunlash uchun sabab yozing.", unknown_student_id: "Bu ID bilan o'quvchi topilmadi.",
  student_required: "O'quvchi ID kiriting.", not_in_review: "Bu skan tekshiruvda emas.",
  network: "Internet bilan muammo.", exam_finished: "Test yakunlangan.",
};
export const errText = (code) => MESSAGES[code] || "Xatolik yuz berdi. Qayta urinib ko'ring.";

export class ApiError extends Error {
  constructor(status, code, extra) { super(code); this.status = status; this.code = code; this.extra = extra || {}; }
  get text() { return errText(this.code); }
}

async function login() {
  if (!tg || !tg.initData) throw new ApiError(401, "invalid_init_data");
  const r = await raw("/api/auth/telegram", { method: "POST", body: { init_data: tg.initData }, auth: false });
  token = r.access_token; profile = r.profile;
  return profile;
}
export const init = login;

async function raw(path, { method = "GET", body, form, headers = {}, auth = true, blob = false } = {}) {
  const opts = { method, headers: { ...headers } };
  if (auth && token) opts.headers.Authorization = "Bearer " + token;
  if (form) opts.body = form;
  else if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  let resp;
  try { resp = await fetch(path, opts); } catch (e) { throw new ApiError(0, "network"); }
  if (!resp.ok) {
    let d = {}; try { d = (await resp.json()).detail; } catch (e) { /* bo'sh */ }
    if (typeof d === "string") d = { code: d };
    if (Array.isArray(d)) d = { code: "validation" };
    const { code, ...extra } = d || {};
    throw new ApiError(resp.status, code || "http_" + resp.status, extra);
  }
  return blob ? resp.blob() : resp.json();
}

export async function api(path, opts = {}) {
  try { return await raw(path, opts); }
  catch (e) {
    if (e instanceof ApiError && e.status === 401 && opts.auth !== false && e.code !== "invalid_init_data") {
      await login();               // token muddati tugagan bo'lsa bir marta qayta kirish
      return raw(path, opts);
    }
    throw e;
  }
}

export const get = (p) => api(p);
export const post = (p, body) => api(p, { method: "POST", body: body ?? {} });
export const put = (p, body) => api(p, { method: "PUT", body });
export const del = (p) => api(p, { method: "DELETE" });
export async function blobUrl(path) { return URL.createObjectURL(await api(path, { blob: true })); }
export const isAdmin = () => !!(profile && profile.is_admin);
export const isOwner = () => !!(profile && profile.is_owner);
export const telegram = tg;
