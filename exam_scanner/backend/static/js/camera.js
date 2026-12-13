// Kamera + real-time yo'riqnoma (brauzerda yengil tekshiruv). Yakuniy qaror serverda (OMR) qabul qilinadi.
const GUIDE_ASPECT = 210 / 297;   // A4 kenglik/balandlik
const WORK_W = 320;

export class Camera {
  constructor(video, overlay, onState) {
    this.video = video; this.overlay = overlay; this.onState = onState;
    this.work = document.createElement("canvas");
    this.stream = null; this.timer = null; this.ready = false;
  }

  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" }, width: { ideal: 2560 }, height: { ideal: 1920 } }, audio: false,
    });
    this.video.srcObject = this.stream;
    await this.video.play();
    this.timer = setInterval(() => this.tick(), 350);
  }

  stop() {
    clearInterval(this.timer);
    if (this.stream) this.stream.getTracks().forEach((t) => t.stop());
    this.stream = null;
  }

  guideRect(w, h) {           // video koordinatalarida markazlashgan A4 ramka
    const gh = h * 0.9, gw = Math.min(w * 0.94, gh * GUIDE_ASPECT);
    return { x: (w - gw) / 2, y: (h - gh) / 2, w: gw, h: gw / GUIDE_ASPECT };
  }

  analyze() {
    const vw = this.video.videoWidth, vh = this.video.videoHeight;
    if (!vw || !vh) return { ok: false, hint: "Kamera ishga tushmoqda…" };
    const g = this.guideRect(vw, vh), s = WORK_W / vw;
    const cw = WORK_W, ch = Math.round(vh * s);
    this.work.width = cw; this.work.height = ch;
    const ctx = this.work.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(this.video, 0, 0, cw, ch);
    const data = ctx.getImageData(0, 0, cw, ch).data;
    const gray = new Float32Array(cw * ch);
    for (let i = 0, p = 0; i < gray.length; i++, p += 4) gray[i] = 0.299 * data[p] + 0.587 * data[p + 1] + 0.114 * data[p + 2];

    const gx = Math.round(g.x * s), gy = Math.round(g.y * s), gw = Math.round(g.w * s), gh = Math.round(g.h * s);
    let sum = 0, n = 0;
    for (let y = gy; y < gy + gh; y += 2) for (let x = gx; x < gx + gw; x += 2) { sum += gray[y * cw + x]; n++; }
    const mean = sum / n;
    if (mean < 60) return { ok: false, hint: "Yorug'roq joy kerak" };

    // xiralik: Laplasian dispersiyasi
    let lap = 0, ln = 0;
    for (let y = gy + 1; y < gy + gh - 1; y += 2) for (let x = gx + 1; x < gx + gw - 1; x += 2) {
      const i = y * cw + x;
      const v = 4 * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - cw] - gray[i + cw];
      lap += v * v; ln++;
    }
    const sharp = lap / ln;

    // 4 burchak markeri: har burchak oynasida ixcham qora kvadrat
    const win = Math.round(gw * 0.2), thr = mean * 0.45, found = [];
    const corners = [[gx, gy], [gx + gw - win, gy], [gx, gy + gh - win], [gx + gw - win, gy + gh - win]];
    for (const [ox, oy] of corners) {
      let minx = 1e9, miny = 1e9, maxx = -1, maxy = -1, cnt = 0;
      for (let y = oy; y < oy + win; y++) for (let x = ox; x < ox + win; x++) {
        if (gray[y * cw + x] < thr) { cnt++; if (x < minx) minx = x; if (x > maxx) maxx = x; if (y < miny) miny = y; if (y > maxy) maxy = y; }
      }
      const bw = maxx - minx + 1, bh = maxy - miny + 1;
      const compact = cnt > 6 && bw / bh > 0.6 && bw / bh < 1.6 && cnt / (bw * bh) > 0.6 && bw > gw * 0.02 && bw < gw * 0.14;
      found.push(compact);
    }
    const nf = found.filter(Boolean).length;
    if (nf < 4) return { ok: false, hint: `Burchak belgilari ${nf}/4. Varaqni ramkaga to'liq joylang`, corners: found };
    if (sharp < 40) return { ok: false, hint: "Xira: telefonni qimirlatmang, fokusni kuting", corners: found };
    return { ok: true, hint: "Tayyor! Suratga oling", corners: found };
  }

  tick() {
    let r;
    try { r = this.analyze(); } catch (e) { r = { ok: false, hint: "Tahlil qilib bo'lmadi" }; }
    this.ready = r.ok;
    this.draw(r);
    this.onState(r);
  }

  draw(r) {
    const c = this.overlay, w = c.clientWidth, h = c.clientHeight;
    if (c.width !== w) { c.width = w; c.height = h; }
    const ctx = c.getContext("2d");
    ctx.clearRect(0, 0, w, h);
    // video object-fit: cover ekanini hisobga olib ramkani o'lchaymiz
    const vw = this.video.videoWidth || w, vh = this.video.videoHeight || h;
    const k = Math.max(w / vw, h / vh), ox = (w - vw * k) / 2, oy = (h - vh * k) / 2;
    const g = this.guideRect(vw, vh);
    const x = ox + g.x * k, y = oy + g.y * k, gw = g.w * k, gh = g.h * k, L = Math.min(gw, gh) * 0.12;
    ctx.strokeStyle = r.ok ? "#2ecc8f" : "#f5b942"; ctx.lineWidth = 4; ctx.lineCap = "round";
    for (const [cx, cy, dx, dy] of [[x, y, 1, 1], [x + gw, y, -1, 1], [x, y + gh, 1, -1], [x + gw, y + gh, -1, -1]]) {
      ctx.beginPath(); ctx.moveTo(cx + dx * L, cy); ctx.lineTo(cx, cy); ctx.lineTo(cx, cy + dy * L); ctx.stroke();
    }
  }

  /** To'liq o'lchamli kadrni JPEG Blob qilib qaytaradi (uzun tomoni <= 2200). */
  capture() {
    const vw = this.video.videoWidth, vh = this.video.videoHeight, k = Math.min(1, 2200 / Math.max(vw, vh));
    const c = document.createElement("canvas");
    c.width = Math.round(vw * k); c.height = Math.round(vh * k);
    c.getContext("2d").drawImage(this.video, 0, 0, c.width, c.height);
    return new Promise((res) => c.toBlob(res, "image/jpeg", 0.9));
  }
}

export const cameraSupported = () => !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
