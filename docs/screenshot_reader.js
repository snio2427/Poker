/**
 * Mobile Camera & Screenshot Card Reader (HTML5 Video/Canvas + localStorage)
 * Supports live rear camera viewfinder alignment, photo capture, moiré smoothing,
 * white-balance-resilient chroma matching, and Rank+Suit NCC template matching.
 */
(function (global) {
  "use strict";

  const STORAGE_PREFIX = "poker_mobile_reader_v2_";
  const ACTIVE_PROFILE_KEY = "poker_mobile_reader_active_v2";
  const NORM_W = 36;
  const NORM_H = 48;
  const RANK_SPLIT_Y = 25;

  const SLOT_KEYS = ["hero_0", "hero_1", "board_0", "board_1", "board_2", "board_3", "board_4"];
  const SLOT_LABELS_ZH = {
    hero_0: "Hero 手牌 #1",
    hero_1: "Hero 手牌 #2",
    board_0: "翻牌 F1",
    board_1: "翻牌 F2",
    board_2: "翻牌 F3",
    board_3: "轉牌 Turn",
    board_4: "河牌 River",
  };

  function getDefaultCameraRegions() {
    return {
      board_0: { rx: 0.10, ry: 0.22, rw: 0.13, rh: 0.17 },
      board_1: { rx: 0.27, ry: 0.22, rw: 0.13, rh: 0.17 },
      board_2: { rx: 0.44, ry: 0.22, rw: 0.13, rh: 0.17 },
      board_3: { rx: 0.61, ry: 0.22, rw: 0.13, rh: 0.17 },
      board_4: { rx: 0.78, ry: 0.22, rw: 0.13, rh: 0.17 },
      hero_0:  { rx: 0.33, ry: 0.58, rw: 0.14, rh: 0.19 },
      hero_1:  { rx: 0.53, ry: 0.58, rw: 0.14, rh: 0.19 },
    };
  }

  function defaultProfile(name = "camera") {
    return {
      name,
      threshold: 0.68,
      cameraSmooth: true,
      regions: name === "camera" ? getDefaultCameraRegions() : {},
      cardTemplates: {},  // "As" -> number[] (NORM_H * NORM_W * 3)
      rankTemplates: {},  // "A"  -> number[] (RANK_SPLIT_Y * NORM_W)
      suitTemplates: {},  // "s"  -> number[] ((NORM_H - RANK_SPLIT_Y) * NORM_W * 3)
      emptyTemplates: {}, // slotKey -> number[]
    };
  }

  function getActiveProfileName() {
    try {
      return localStorage.getItem(ACTIVE_PROFILE_KEY) || "camera";
    } catch (_e) {
      return "camera";
    }
  }

  function setActiveProfileName(name) {
    try {
      localStorage.setItem(ACTIVE_PROFILE_KEY, name);
    } catch (_e) {}
  }

  function loadProfile(name) {
    const profName = name || getActiveProfileName();
    try {
      const raw = localStorage.getItem(STORAGE_PREFIX + profName);
      if (!raw) return defaultProfile(profName);
      const parsed = JSON.parse(raw);
      return { ...defaultProfile(profName), ...parsed, name: profName };
    } catch (_e) {
      return defaultProfile(profName);
    }
  }

  function saveProfile(profile) {
    try {
      const name = profile.name || "camera";
      localStorage.setItem(STORAGE_PREFIX + name, JSON.stringify(profile));
      setActiveProfileName(name);
      return true;
    } catch (_e) {
      return false;
    }
  }

  function smoothRgb3x3(rgb) {
    const out = new Array(rgb.length);
    for (let y = 0; y < NORM_H; y++) {
      for (let x = 0; x < NORM_W; x++) {
        let r = 0, g = 0, b = 0, cnt = 0;
        for (let dy = -1; dy <= 1; dy++) {
          const yy = y + dy;
          if (yy < 0 || yy >= NORM_H) continue;
          for (let dx = -1; dx <= 1; dx++) {
            const xx = x + dx;
            if (xx < 0 || xx >= NORM_W) continue;
            const idx = (yy * NORM_W + xx) * 3;
            r += rgb[idx];
            g += rgb[idx + 1];
            b += rgb[idx + 2];
            cnt++;
          }
        }
        const outIdx = (y * NORM_W + x) * 3;
        out[outIdx] = r / cnt;
        out[outIdx + 1] = g / cnt;
        out[outIdx + 2] = b / cnt;
      }
    }
    return out;
  }

  function extractNormalizedPatch(source, reg, useSmooth = false) {
    const sw = source.videoWidth || source.naturalWidth || source.width;
    const sh = source.videoHeight || source.naturalHeight || source.height;
    const sx = Math.max(0, Math.round(reg.rx * sw));
    const sy = Math.max(0, Math.round(reg.ry * sh));
    const w = Math.max(4, Math.min(sw - sx, Math.round(reg.rw * sw)));
    const h = Math.max(4, Math.min(sh - sy, Math.round(reg.rh * sh)));

    const off = document.createElement("canvas");
    off.width = NORM_W;
    off.height = NORM_H;
    const ctx = off.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(source, sx, sy, w, h, 0, 0, NORM_W, NORM_H);
    const data = ctx.getImageData(0, 0, NORM_W, NORM_H).data;

    let rgb = new Array(NORM_W * NORM_H * 3);
    for (let i = 0, j = 0; i < data.length; i += 4, j += 3) {
      rgb[j] = data[i] / 255;
      rgb[j + 1] = data[i + 1] / 255;
      rgb[j + 2] = data[i + 2] / 255;
    }
    if (useSmooth) {
      rgb = smoothRgb3x3(rgb);
    }
    return { rgb, previewCanvas: off };
  }

  function toGray(rgb, startPx, endPx) {
    const n = endPx - startPx;
    const out = new Array(n);
    for (let p = 0; p < n; p++) {
      const i = (startPx + p) * 3;
      out[p] = 0.299 * rgb[i] + 0.587 * rgb[i + 1] + 0.114 * rgb[i + 2];
    }
    return out;
  }

  function ncc(a, b) {
    const n = a.length;
    let ma = 0, mb = 0;
    for (let i = 0; i < n; i++) { ma += a[i]; mb += b[i]; }
    ma /= n; mb /= n;
    let num = 0, da = 0, db = 0;
    for (let i = 0; i < n; i++) {
      const xa = a[i] - ma;
      const xb = b[i] - mb;
      num += xa * xb;
      da += xa * xa;
      db += xb * xb;
    }
    const denom = Math.sqrt(da * db);
    if (denom < 1e-6) return 1 - Math.min(1, Math.abs(ma - mb));
    return num / denom;
  }

  function colorSim(a, b) {
    // Compare both RGB and luminance-invariant chroma (R-G, G-B) for camera lighting stability
    let rgbDiff = 0;
    let chromaDiff = 0;
    const pxCount = a.length / 3;
    for (let i = 0; i < a.length; i += 3) {
      const ar = a[i], ag = a[i + 1], ab = a[i + 2];
      const br = b[i], bg = b[i + 1], bb = b[i + 2];
      rgbDiff += Math.abs(ar - br) + Math.abs(ag - bg) + Math.abs(ab - bb);
      chromaDiff += Math.abs((ar - ag) - (br - bg)) + Math.abs((ag - ab) - (bg - bb));
    }
    const rawScore = Math.max(0, 1 - (rgbDiff / a.length) * 1.6);
    const chromaScore = Math.max(0, 1 - (chromaDiff / (pxCount * 2)) * 2.1);
    return 0.45 * rawScore + 0.55 * chromaScore;
  }

  function stdDev(arr) {
    let m = 0;
    for (let i = 0; i < arr.length; i++) m += arr[i];
    m /= arr.length;
    let v = 0;
    for (let i = 0; i < arr.length; i++) { const d = arr[i] - m; v += d * d; }
    return Math.sqrt(v / arr.length);
  }

  function recordSample(profile, slotKey, rgb, cardStr, isEmpty) {
    if (isEmpty) {
      profile.emptyTemplates[slotKey] = rgb;
      return;
    }
    if (!cardStr) return;
    const c = global.PokerEngine.cardFromStr(cardStr);
    const canon = global.PokerEngine.cardToStr(c);
    const rCh = canon[0], sCh = canon[1];
    profile.cardTemplates[canon] = rgb;
    profile.rankTemplates[rCh] = toGray(rgb, 0, RANK_SPLIT_Y * NORM_W);
    profile.suitTemplates[sCh] = rgb.slice(RANK_SPLIT_Y * NORM_W * 3);
  }

  function matchSlot(profile, slotKey, rgb) {
    const totalPx = NORM_W * NORM_H;
    const gray = toGray(rgb, 0, totalPx);

    if (profile.emptyTemplates[slotKey]) {
      const emp = profile.emptyTemplates[slotKey];
      const sc = 0.60 * ncc(rgb, emp) + 0.40 * colorSim(rgb, emp);
      if (sc >= 0.89) return { slotKey, card: null, cardStr: null, confidence: sc, method: "empty" };
    }
    if (stdDev(gray) < 0.04) {
      return { slotKey, card: null, cardStr: null, confidence: 0.9, method: "empty" };
    }

    let bestLabel = null, bestExact = -1;
    for (const [label, tpl] of Object.entries(profile.cardTemplates)) {
      const shape = ncc(gray, toGray(tpl, 0, totalPx));
      const col = colorSim(rgb, tpl);
      const sc = 0.72 * shape + 0.28 * col;
      if (sc > bestExact) { bestExact = sc; bestLabel = label; }
    }

    const thresh = profile.threshold || 0.68;
    if (bestLabel && bestExact >= Math.max(0.84, thresh)) {
      return {
        slotKey,
        card: global.PokerEngine.cardFromStr(bestLabel),
        cardStr: bestLabel,
        confidence: bestExact,
        method: "exact",
      };
    }

    const upperGray = gray.slice(0, RANK_SPLIT_Y * NORM_W);
    let bestRank = null, bestRankSc = -1;
    for (const [rCh, rTpl] of Object.entries(profile.rankTemplates)) {
      const sc = ncc(upperGray, rTpl);
      if (sc > bestRankSc) { bestRankSc = sc; bestRank = rCh; }
    }

    const lowerRgb = rgb.slice(RANK_SPLIT_Y * NORM_W * 3);
    const lowerGray = gray.slice(RANK_SPLIT_Y * NORM_W);
    const lowerPx = (NORM_H - RANK_SPLIT_Y) * NORM_W;
    let bestSuit = null, bestSuitSc = -1;
    for (const [sCh, sTpl] of Object.entries(profile.suitTemplates)) {
      const shape = ncc(lowerGray, toGray(sTpl, 0, lowerPx));
      const col = colorSim(lowerRgb, sTpl);
      const sc = 0.65 * shape + 0.35 * col;
      if (sc > bestSuitSc) { bestSuitSc = sc; bestSuit = sCh; }
    }

    if (bestRank && bestSuit) {
      const comboSc = 0.55 * bestRankSc + 0.45 * bestSuitSc;
      if (comboSc >= thresh) {
        const lbl = bestRank + bestSuit;
        return {
          slotKey,
          card: global.PokerEngine.cardFromStr(lbl),
          cardStr: lbl,
          confidence: comboSc,
          method: "rank+suit",
        };
      }
    }

    if (bestLabel && bestExact >= thresh) {
      return {
        slotKey,
        card: global.PokerEngine.cardFromStr(bestLabel),
        cardStr: bestLabel,
        confidence: bestExact,
        method: "exact",
      };
    }

    return { slotKey, card: null, cardStr: null, confidence: Math.max(0, bestExact), method: "unknown" };
  }

  function matchSource(profile, source) {
    const raw = {};
    const previews = {};
    const useSmooth = !!profile.cameraSmooth;
    for (const sk of SLOT_KEYS) {
      const reg = profile.regions[sk];
      if (!reg) continue;
      const { rgb, previewCanvas } = extractNormalizedPatch(source, reg, useSmooth);
      previews[sk] = { rgb, previewCanvas };
      raw[sk] = matchSlot(profile, sk, rgb);
    }

    const seen = new Set();
    const sorted = Object.values(raw).sort((a, b) => b.confidence - a.confidence);
    for (const res of sorted) {
      if (res.card === null) continue;
      if (seen.has(res.card)) {
        res.card = null;
        res.cardStr = null;
        res.method = "unknown";
      } else {
        seen.add(res.card);
      }
    }
    return { results: raw, previews };
  }

  function autoAlignBoardFromFirstTwo(regions) {
    const f1 = regions.board_0;
    if (!f1) return regions;
    const f2 = regions.board_1;
    const step = f2 ? Math.max(0.05, f2.rx - f1.rx) : f1.rw * 1.25;
    const next = { ...regions };
    for (let i = 1; i < 5; i++) {
      const rx = Math.min(0.95 - f1.rw, f1.rx + step * i);
      next["board_" + i] = { rx, ry: f1.ry, rw: f1.rw, rh: f1.rh };
    }
    return next;
  }

  global.MobileScreenshotReader = {
    SLOT_KEYS,
    SLOT_LABELS_ZH,
    getDefaultCameraRegions,
    loadProfile,
    saveProfile,
    defaultProfile,
    getActiveProfileName,
    extractNormalizedPatch,
    recordSample,
    matchImage: matchSource,
    matchSource,
    autoAlignBoardFromFirstTwo,
  };
})(window);
