/**
 * Mobile Camera & Screenshot Card Reader (HTML5 Video/Canvas + localStorage)
 * Features:
 *  - Automatic white/bright card rectangle detection & Hero/Board assignment
 *  - Built-in Rank+Suit template seeding for out-of-the-box recognition
 *  - Live rear camera viewfinder alignment, moiré smoothing, & chroma matching
 */
(function (global) {
  "use strict";

  const STORAGE_PREFIX = "poker_mobile_reader_v3_";
  const ACTIVE_PROFILE_KEY = "poker_mobile_reader_active_v3";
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

  function seedBuiltInTemplates(profile, overwrite = false) {
    if (typeof document === "undefined") return profile;
    const ranks = [
      ["A", "A"], ["K", "K"], ["Q", "Q"], ["J", "J"], ["T", "10"],
      ["9", "9"], ["8", "8"], ["7", "7"], ["6", "6"], ["5", "5"],
      ["4", "4"], ["3", "3"], ["2", "2"],
    ];
    const suits = [
      ["s", "♠", "#111827"],
      ["h", "♥", "#DC2626"],
      ["d", "♦", "#DC2626"],
      ["c", "♣", "#111827"],
    ];

    const off = document.createElement("canvas");
    off.width = NORM_W;
    off.height = NORM_H;
    const ctx = off.getContext("2d", { willReadFrequently: true });

    for (const [rKey, rText] of ranks) {
      if (!overwrite && profile.rankTemplates[rKey]) continue;
      ctx.fillStyle = "#F8FAFC";
      ctx.fillRect(0, 0, NORM_W, NORM_H);
      ctx.fillStyle = "#111827";
      ctx.font = rText === "10" ? "bold 19px Arial, sans-serif" : "bold 22px Arial, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(rText, NORM_W / 2, 13);
      const data = ctx.getImageData(0, 0, NORM_W, RANK_SPLIT_Y).data;
      const gray = new Array(NORM_W * RANK_SPLIT_Y);
      for (let i = 0, p = 0; p < gray.length; i += 4, p++) {
        gray[p] = (0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]) / 255;
      }
      profile.rankTemplates[rKey] = gray;
    }

    const suitH = NORM_H - RANK_SPLIT_Y;
    for (const [sKey, sSym, sCol] of suits) {
      if (!overwrite && profile.suitTemplates[sKey]) continue;
      ctx.fillStyle = "#F8FAFC";
      ctx.fillRect(0, 0, NORM_W, NORM_H);
      ctx.fillStyle = sCol;
      ctx.font = "21px Arial, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(sSym, NORM_W / 2, RANK_SPLIT_Y + suitH / 2);
      const data = ctx.getImageData(0, RANK_SPLIT_Y, NORM_W, suitH).data;
      const rgb = new Array(NORM_W * suitH * 3);
      for (let i = 0, j = 0; i < data.length; i += 4, j += 3) {
        rgb[j] = data[i] / 255;
        rgb[j + 1] = data[i + 1] / 255;
        rgb[j + 2] = data[i + 2] / 255;
      }
      profile.suitTemplates[sKey] = rgb;
    }
    return profile;
  }

  function defaultProfile(name = "camera") {
    const prof = {
      name,
      threshold: 0.65,
      cameraSmooth: true,
      autoDetect: name === "camera",
      cropMode: "corner", // "corner" (top-left index) or "full"
      regions: name === "camera" ? getDefaultCameraRegions() : {},
      cardTemplates: {},
      rankTemplates: {},
      suitTemplates: {},
      emptyTemplates: {},
    };
    return seedBuiltInTemplates(prof, true);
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
      const merged = { ...defaultProfile(profName), ...parsed, name: profName };
      return seedBuiltInTemplates(merged, false);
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

  /**
   * Automatically detect bright rectangular playing-card faces in an image or video frame.
   * Returns { regions, cardOutlines } in normalized [0..1] coordinates.
   */
  function detectCardBoxesInSource(source, cropMode = "corner") {
    const sw = source.videoWidth || source.naturalWidth || source.width;
    const sh = source.videoHeight || source.naturalHeight || source.height;
    if (!sw || !sh) return { regions: {}, cardOutlines: [] };

    const scanW = 320;
    const scanH = Math.max(80, Math.round((sh / sw) * scanW));
    const off = document.createElement("canvas");
    off.width = scanW;
    off.height = scanH;
    const ctx = off.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(source, 0, 0, scanW, scanH);
    const data = ctx.getImageData(0, 0, scanW, scanH).data;

    const totalPx = scanW * scanH;
    const lum = new Uint8Array(totalPx);
    const sat = new Uint8Array(totalPx);
    let lumSum = 0;
    for (let i = 0, p = 0; p < totalPx; i += 4, p++) {
      const r = data[i], g = data[i + 1], b = data[i + 2];
      const y = (77 * r + 150 * g + 29 * b) >> 8;
      const mx = r > g ? (r > b ? r : b) : (g > b ? g : b);
      const mn = r < g ? (r < b ? r : b) : (g < b ? g : b);
      lum[p] = y;
      sat[p] = mx - mn;
      lumSum += y;
    }

    const meanY = lumSum / totalPx;
    const yThresh = Math.max(132, Math.min(205, Math.round(meanY + 26)));
    const mask = new Uint8Array(totalPx);
    for (let p = 0; p < totalPx; p++) {
      if (lum[p] >= yThresh && sat[p] <= 88) mask[p] = 1;
    }

    // 4-connected components BFS
    const visited = new Uint8Array(totalPx);
    const queue = new Int32Array(totalPx);
    const rawBoxes = [];

    for (let p = 0; p < totalPx; p++) {
      if (!mask[p] || visited[p]) continue;
      let head = 0, tail = 0;
      queue[tail++] = p;
      visited[p] = 1;

      let minX = scanW, maxX = 0, minY = scanH, maxY = 0, count = 0;
      while (head < tail) {
        const cur = queue[head++];
        const cx = cur % scanW;
        const cy = (cur / scanW) | 0;
        if (cx < minX) minX = cx;
        if (cx > maxX) maxX = cx;
        if (cy < minY) minY = cy;
        if (cy > maxY) maxY = cy;
        count++;

        if (cx > 0) {
          const n = cur - 1;
          if (mask[n] && !visited[n]) { visited[n] = 1; queue[tail++] = n; }
        }
        if (cx + 1 < scanW) {
          const n = cur + 1;
          if (mask[n] && !visited[n]) { visited[n] = 1; queue[tail++] = n; }
        }
        if (cy > 0) {
          const n = cur - scanW;
          if (mask[n] && !visited[n]) { visited[n] = 1; queue[tail++] = n; }
        }
        if (cy + 1 < scanH) {
          const n = cur + scanW;
          if (mask[n] && !visited[n]) { visited[n] = 1; queue[tail++] = n; }
        }
      }

      const bw = maxX - minX + 1;
      const bh = maxY - minY + 1;
      const boxArea = bw * bh;
      const areaFrac = boxArea / totalPx;
      if (areaFrac < 0.005 || areaFrac > 0.22) continue;
      if (bw > scanW * 0.52 || bh > scanH * 0.55) continue;
      const fillRatio = count / boxArea;
      if (fillRatio < 0.45) continue;
      const aspect = bw / bh;
      if (aspect < 0.38 || aspect > 1.95) continue;

      const rx = minX / scanW;
      const ry = minY / scanH;
      const rw = bw / scanW;
      const rh = bh / scanH;

      // Split touching side-by-side hole cards if wide blob
      if (aspect >= 1.12) {
        rawBoxes.push({ rx, ry, rw: rw * 0.50, rh, cy: ry + rh / 2, cx: rx + rw * 0.25 });
        rawBoxes.push({ rx: rx + rw * 0.50, ry, rw: rw * 0.50, rh, cy: ry + rh / 2, cx: rx + rw * 0.75 });
      } else {
        rawBoxes.push({ rx, ry, rw, rh, cy: ry + rh / 2, cx: rx + rw / 2 });
      }
    }

    if (!rawBoxes.length) return { regions: {}, cardOutlines: [] };

    // Keep at most 7 largest plausible card rectangles
    const cards = rawBoxes
      .sort((a, b) => (b.rw * b.rh) - (a.rw * a.rh))
      .slice(0, 7);

    // Cluster into Hero (bottom row) vs Board (upper/middle row)
    const byY = cards.slice().sort((a, b) => a.cy - b.cy);
    let maxGap = 0, gapIdx = -1;
    for (let i = 0; i < byY.length - 1; i++) {
      const gap = byY[i + 1].cy - byY[i].cy;
      if (gap > maxGap) { maxGap = gap; gapIdx = i; }
    }

    let heroCards = [];
    let boardCards = [];
    if (maxGap > 0.13 && gapIdx >= 0) {
      const upper = byY.slice(0, gapIdx + 1);
      const lower = byY.slice(gapIdx + 1);
      if (lower.length <= 2) {
        heroCards = lower.sort((a, b) => a.cx - b.cx);
        boardCards = upper.sort((a, b) => a.cx - b.cx).slice(0, 5);
      } else {
        boardCards = upper.sort((a, b) => a.cx - b.cx).slice(0, 5);
        heroCards = lower.sort((a, b) => a.cx - b.cx).slice(0, 2);
      }
    } else {
      const avgCy = cards.reduce((s, c) => s + c.cy, 0) / cards.length;
      if (cards.length <= 2 && avgCy > 0.52) {
        heroCards = cards.slice().sort((a, b) => a.cx - b.cx);
      } else {
        boardCards = cards.slice().sort((a, b) => a.cx - b.cx).slice(0, 5);
      }
    }

    const toCornerOrFull = (box) => {
      if (cropMode === "full") {
        return {
          rx: Math.min(0.98, box.rx + box.rw * 0.05),
          ry: Math.min(0.98, box.ry + box.rh * 0.05),
          rw: Math.max(0.02, box.rw * 0.90),
          rh: Math.max(0.02, box.rh * 0.90),
        };
      }
      // Top-left Rank+Suit index area of a card
      return {
        rx: Math.min(0.98, box.rx + box.rw * 0.04),
        ry: Math.min(0.98, box.ry + box.rh * 0.04),
        rw: Math.max(0.02, box.rw * 0.42),
        rh: Math.max(0.02, box.rh * 0.48),
      };
    };

    const regions = {};
    const cardOutlines = [];
    heroCards.forEach((b, i) => {
      const sk = "hero_" + i;
      regions[sk] = toCornerOrFull(b);
      cardOutlines.push({ slotKey: sk, ...b });
    });
    boardCards.forEach((b, i) => {
      const sk = "board_" + i;
      regions[sk] = toCornerOrFull(b);
      cardOutlines.push({ slotKey: sk, ...b });
    });

    return { regions, cardOutlines };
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

    const thresh = profile.threshold || 0.65;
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
    seedBuiltInTemplates,
    detectCardBoxesInSource,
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
