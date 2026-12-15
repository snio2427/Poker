/**
 * Mobile PWA Controller: Touch table UI, Blob/External Web Worker,
 * Win % Tree renderer, 13x13 Range Matrix, and Screenshot Calibration.
 */
(function () {
  "use strict";

  const PE = window.PokerEngine;
  const SR = window.MobileScreenshotReader;

  const SCENARIOS = {
    "Flop 同花聽牌+高張 (AsKs on Qs7s2d)": {
      numPlayers: 6, heroPos: "BTN", street: "Flop",
      hero: "As Ks", board: "Qs 7s 2d", potBb: 12, toCallBb: 4, stackBb: 96, oppCount: 1, arch: "TAG"
    },
    "Turn 頂對面對半池 (AhQd on Qh9c4s2d)": {
      numPlayers: 6, heroPos: "CO", street: "Turn",
      hero: "Ah Qd", board: "Qh 9c 4s 2d", potBb: 18, toCallBb: 9, stackBb: 85, oppCount: 1, arch: "LAG"
    },
    "Preflop AKs 面對 3-Bet": {
      numPlayers: 6, heroPos: "HJ", street: "Preflop",
      hero: "As Ks", board: "", potBb: 13.5, toCallBb: 7.5, stackBb: 97, oppCount: 1, arch: "THREE_BET"
    },
    "River 抓詐唬兩難 (KsKh on Ad8c5s3h2d)": {
      numPlayers: 2, heroPos: "BB", street: "River",
      hero: "Ks Kh", board: "Ad 8c 5s 3h 2d", potBb: 36, toCallBb: 24, stackBb: 64, oppCount: 1, arch: "LAG"
    },
    "Flop 暗三條潮濕牌面 (7s7c on 9s8s7d)": {
      numPlayers: 6, heroPos: "BB", street: "Flop",
      hero: "7s 7c", board: "9s 8s 7d", potBb: 15, toCallBb: 0, stackBb: 92, oppCount: 1, arch: "TAG"
    },
  };

  const STREET_BOARD_SIZE = { Preflop: 0, Flop: 3, Turn: 4, River: 5 };

  const appState = {
    fourColor: true,
    street: "Flop",
    heroSlots: [null, null],
    boardSlots: [null, null, null, null, null],
    numPlayers: 6,
    heroPos: "BTN",
    oppCount: 1,
    arch: "TAG",
    customRange: null,
    potBb: 12,
    toCallBb: 4,
    stackBb: 96,
    rakePct: 5,
    autoFold: true,
    foldSlider: 48,
    treeMode: "outcome",
    lastReport: null,
    calcSeq: 0,
  };

  // Worker setup (supports HTTP worker.js, inline Blob worker for file:// standalone, or sync fallback)
  let worker = null;
  function initWorker() {
    if (typeof Worker === "undefined") return;
    try {
      if (window.__INLINE_WORKER_SRC__) {
        const blob = new Blob([window.__INLINE_WORKER_SRC__], { type: "application/javascript" });
        worker = new Worker(URL.createObjectURL(blob));
      } else if (window.location.protocol !== "file:") {
        worker = new Worker("./worker.js");
      }
      if (worker) {
        worker.onmessage = (e) => {
          const { seq, report, error } = e.data;
          if (seq !== appState.calcSeq) return;
          if (error) {
            document.getElementById("statusMsg").textContent = "計算錯誤：" + error;
            return;
          }
          applyReport(report);
        };
      }
    } catch (_e) {
      worker = null;
    }
  }

  // Register Service Worker for offline PWA caching
  if ("serviceWorker" in navigator && window.location.protocol.startsWith("http")) {
    navigator.serviceWorker.register("./sw.js").catch(() => {});
  }

  // DOM shortcuts
  const $ = (id) => document.getElementById(id);

  function initControls() {
    // Scenarios
    const scenSel = $("scenarioSelect");
    Object.keys(SCENARIOS).forEach((name) => {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      scenSel.appendChild(opt);
    });
    scenSel.addEventListener("change", () => loadScenario(scenSel.value));

    // Street pills
    const stRow = $("streetPills");
    ["Preflop", "Flop", "Turn", "River"].forEach((st) => {
      const div = document.createElement("div");
      div.className = "pill";
      div.dataset.street = st;
      div.textContent = st;
      div.addEventListener("click", () => {
        appState.street = st;
        const need = STREET_BOARD_SIZE[st];
        for (let i = need; i < 5; i++) appState.boardSlots[i] = null;
        renderTable();
        triggerAnalysis();
      });
      stRow.appendChild(div);
    });

    // Players 2..9
    const pSel = $("selectPlayers");
    for (let n = 2; n <= 9; n++) {
      const opt = document.createElement("option");
      opt.value = String(n);
      opt.textContent = `${n} 人桌`;
      pSel.appendChild(opt);
    }
    pSel.addEventListener("change", () => {
      appState.numPlayers = parseInt(pSel.value, 10);
      syncPositionOptions();
      syncOppCountOptions();
      triggerAnalysis();
    });

    $("selectHeroPos").addEventListener("change", (e) => {
      appState.heroPos = e.target.value;
      triggerAnalysis();
    });

    $("selectOppCount").addEventListener("change", (e) => {
      appState.oppCount = parseInt(e.target.value, 10);
      triggerAnalysis();
    });

    // Archetypes
    const aSel = $("selectArch");
    Object.values(PE.RANGE_PRESETS).forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p.key;
      opt.textContent = p.nameZh;
      aSel.appendChild(opt);
    });
    aSel.addEventListener("change", () => {
      appState.arch = aSel.value;
      appState.customRange = null;
      triggerAnalysis();
    });

    // Quick pot fraction chips
    document.querySelectorAll(".chip-btn[data-frac]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pot = Math.max(1, parseFloat($("inputPot").value) || 10);
        const val = Math.round(pot * parseFloat(btn.dataset.frac) * 10) / 10;
        $("inputToCall").value = String(val);
        appState.toCallBb = val;
        renderTable();
        triggerAnalysis();
      });
    });

    // Numeric input changes
    ["inputPot", "inputToCall", "inputStack", "inputRake"].forEach((id) => {
      $(id).addEventListener("change", () => {
        syncInputsToState();
        renderTable();
        triggerAnalysis();
      });
    });

    $("chkAutoFold").addEventListener("change", (e) => {
      appState.autoFold = e.target.checked;
      triggerAnalysis();
    });
    $("rangeFold").addEventListener("input", (e) => {
      appState.foldSlider = parseInt(e.target.value, 10);
      $("lblFoldVal").textContent = appState.foldSlider + "%";
      if (appState.autoFold) {
        appState.autoFold = false;
        $("chkAutoFold").checked = false;
      }
    });
    $("rangeFold").addEventListener("change", () => triggerAnalysis());

    $("btnAnalyze").addEventListener("click", () => {
      syncInputsToState();
      triggerAnalysis();
    });

    $("btnToggleFourColor").addEventListener("click", () => {
      appState.fourColor = !appState.fourColor;
      document.body.classList.toggle("two-color", !appState.fourColor);
      $("btnToggleFourColor").textContent = appState.fourColor ? "四色牌" : "雙色牌";
      renderTable();
      if (appState.lastReport) renderOutsTab(appState.lastReport);
    });

    $("btnRandomDeal").addEventListener("click", dealRandomHand);

    // Bottom Navigation
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchPage(btn.dataset.page));
    });

    // Tree mode pills
    $("tabOutcomeTree").addEventListener("click", () => {
      appState.treeMode = "outcome";
      $("tabOutcomeTree").classList.add("active");
      $("tabDecisionTree").classList.remove("active");
      if (appState.lastReport) renderTreeTab(appState.lastReport);
    });
    $("tabDecisionTree").addEventListener("click", () => {
      appState.treeMode = "decision";
      $("tabDecisionTree").classList.add("active");
      $("tabOutcomeTree").classList.remove("active");
      if (appState.lastReport) renderTreeTab(appState.lastReport);
    });
  }

  function switchPage(pageName) {
    document.querySelectorAll(".page").forEach((p) => p.classList.remove("active"));
    $("page-" + pageName).classList.add("active");
    document.querySelectorAll(".nav-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.page === pageName);
    });
  }

  function syncPositionOptions() {
    const positions = PE.POSITIONS_BY_COUNT[appState.numPlayers] || PE.POSITIONS_BY_COUNT[6];
    const sel = $("selectHeroPos");
    sel.innerHTML = "";
    positions.forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p;
      opt.textContent = p;
      sel.appendChild(opt);
    });
    if (!positions.includes(appState.heroPos)) appState.heroPos = positions[positions.length - 1];
    sel.value = appState.heroPos;
  }

  function syncOppCountOptions() {
    const maxOpp = Math.max(1, appState.numPlayers - 1);
    const sel = $("selectOppCount");
    sel.innerHTML = "";
    for (let k = 1; k <= maxOpp; k++) {
      const opt = document.createElement("option");
      opt.value = String(k);
      opt.textContent = `${k} 位對手`;
      sel.appendChild(opt);
    }
    if (appState.oppCount > maxOpp) appState.oppCount = maxOpp;
    sel.value = String(appState.oppCount);
  }

  function loadScenario(name) {
    const cfg = SCENARIOS[name];
    appState.numPlayers = cfg.numPlayers;
    $("selectPlayers").value = String(cfg.numPlayers);
    appState.heroPos = cfg.heroPos;
    syncPositionOptions();
    appState.oppCount = cfg.oppCount;
    syncOppCountOptions();

    appState.street = cfg.street;
    const hCards = PE.parseCards(cfg.hero);
    const bCards = PE.parseCards(cfg.board);
    appState.heroSlots = [hCards[0], hCards[1]];
    appState.boardSlots = [0, 1, 2, 3, 4].map((i) => (i < bCards.length ? bCards[i] : null));

    appState.potBb = cfg.potBb;
    appState.toCallBb = cfg.toCallBb;
    appState.stackBb = cfg.stackBb;
    appState.arch = cfg.arch;
    appState.customRange = null;

    $("inputPot").value = String(cfg.potBb);
    $("inputToCall").value = String(cfg.toCallBb);
    $("inputStack").value = String(cfg.stackBb);
    $("selectArch").value = cfg.arch;
    $("chkAutoFold").checked = true;
    appState.autoFold = true;

    renderTable();
    triggerAnalysis();
  }

  function syncInputsToState() {
    appState.potBb = Math.max(0.5, parseFloat($("inputPot").value) || 10);
    appState.toCallBb = Math.max(0, parseFloat($("inputToCall").value) || 0);
    appState.stackBb = Math.max(1, parseFloat($("inputStack").value) || 100);
    appState.rakePct = Math.max(0, Math.min(15, parseFloat($("inputRake").value) || 0));
  }

  function cardHtml(card, placeholder, isHero, disabled) {
    if (card === null || card === undefined) {
      return `<div class="playing-card ${isHero ? "hero-card" : ""} empty ${disabled ? "disabled" : ""}">${placeholder}</div>`;
    }
    const r = PE.RANK_DISPLAY[card >> 2];
    const s = PE.SUIT_SYMBOLS[card & 3];
    const sCls = "suit-" + PE.SUIT_CHARS[card & 3];
    return `<div class="playing-card ${isHero ? "hero-card" : ""} ${sCls}"><span class="rk">${r}</span><span class="st">${s}</span></div>`;
  }

  function renderTable() {
    $("tablePotBadge").textContent =
      `底池 ${appState.potBb.toFixed(1)} BB` +
      (appState.toCallBb > 0 ? ` ｜ 需跟注 ${appState.toCallBb.toFixed(1)} BB` : " ｜ 無人下注");

    document.querySelectorAll("#streetPills .pill").forEach((el) => {
      el.classList.toggle("active", el.dataset.street === appState.street);
    });

    const activeBoard = STREET_BOARD_SIZE[appState.street];
    const bRow = $("boardRow");
    bRow.innerHTML = "";
    ["F1", "F2", "F3", "T", "R"].forEach((ph, idx) => {
      const disabled = idx >= activeBoard;
      const wrap = document.createElement("div");
      wrap.innerHTML = cardHtml(appState.boardSlots[idx], ph, false, disabled);
      const node = wrap.firstElementChild;
      if (!disabled) {
        node.addEventListener("click", () => openCardPicker(`選擇公牌 ${ph}`, "board", idx));
      }
      bRow.appendChild(node);
    });

    const hRow = $("heroRow");
    hRow.innerHTML = "";
    [0, 1].forEach((idx) => {
      const wrap = document.createElement("div");
      wrap.innerHTML = cardHtml(appState.heroSlots[idx], `H${idx + 1}`, true, false);
      const node = wrap.firstElementChild;
      node.addEventListener("click", () => openCardPicker(`選擇 Hero 手牌 #${idx + 1}`, "hero", idx));
      hRow.appendChild(node);
    });
  }

  function dealRandomHand() {
    const deck = Array.from({ length: 52 }, (_, i) => i);
    for (let i = deck.length - 1; i > 0; i--) {
      const j = (Math.random() * (i + 1)) | 0;
      const tmp = deck[i]; deck[i] = deck[j]; deck[j] = tmp;
    }
    const needB = STREET_BOARD_SIZE[appState.street];
    appState.heroSlots = [deck[0], deck[1]];
    appState.boardSlots = [0, 1, 2, 3, 4].map((i) => (i < needB ? deck[2 + i] : null));
    renderTable();
    triggerAnalysis();
  }

  function buildEngineState() {
    const positions = PE.POSITIONS_BY_COUNT[appState.numPlayers] || PE.POSITIONS_BY_COUNT[6];
    const heroIdx = Math.max(0, positions.indexOf(appState.heroPos));
    const seats = positions.map((pos, idx) => ({
      seatIndex: idx,
      position: pos,
      isHero: idx === heroIdx,
      isActive: false,
      stackBb: appState.stackBb,
      archetype: appState.arch,
      customRange: appState.customRange,
    }));
    seats[heroIdx].isActive = true;
    let added = 0;
    for (let offset = 1; offset < positions.length && added < appState.oppCount; offset++) {
      const oi = (heroIdx - offset + positions.length) % positions.length;
      seats[oi].isActive = true;
      added++;
    }

    const needB = STREET_BOARD_SIZE[appState.street];
    return {
      numPlayers: appState.numPlayers,
      heroSeatIndex: heroIdx,
      heroCards: appState.heroSlots.slice(),
      boardCards: appState.boardSlots.slice(0, needB),
      street: appState.street,
      potBb: appState.potBb,
      toCallBb: appState.toCallBb,
      effectiveStackBb: appState.stackBb,
      rakePct: appState.rakePct,
      rakeCapBb: 3.0,
      includeImpliedOdds: true,
      foldOverridePct: appState.autoFold ? null : appState.foldSlider,
      seats,
    };
  }

  function triggerAnalysis() {
    syncInputsToState();
    const needB = STREET_BOARD_SIZE[appState.street];
    if (appState.heroSlots.some((c) => c === null)) {
      $("statusMsg").textContent = "請先點選 2 張 Hero 底牌";
      return;
    }
    if (appState.boardSlots.slice(0, needB).some((c) => c === null)) {
      $("statusMsg").textContent = `${appState.street} 尚需點選 ${needB} 張公牌`;
      return;
    }

    appState.calcSeq++;
    const seq = appState.calcSeq;
    const state = buildEngineState();
    $("statusMsg").textContent = "正在於背景執行勝率、EV 與勝率樹運算...";

    if (worker) {
      worker.postMessage({ seq, state, samples: 7000 });
    } else {
      setTimeout(() => {
        if (seq !== appState.calcSeq) return;
        const report = PE.analyzeTable(state, 7000);
        applyReport(report);
      }, 15);
    }
  }

  function applyReport(report) {
    appState.lastReport = report;
    const best = report.bestAction;
    $("statusMsg").textContent =
      `完成 (${report.equity.method} ${report.equity.samples.toLocaleString()} 次)｜推薦：${best.label} (${best.evBb >= 0 ? "+" : ""}${best.evBb.toFixed(2)} BB)`;

    // Page 2: EV
    $("evMethodTag").textContent = `${report.equity.method} · ${report.equity.activeOppCombos} 組對手牌`;
    const titleEl = $("bestActionTitle");
    titleEl.textContent = best.label;
    titleEl.className = "best-action-title" + (best.evBb < 0 ? " neg" : "");
    $("bestEvBadge").textContent = `預期 EV = ${best.evBb >= 0 ? "+" : ""}${best.evBb.toFixed(2)} BB`;
    $("mEquity").textContent = report.equity.equityPct.toFixed(1) + "%";
    $("mOdds").textContent = appState.toCallBb > 0 ? report.potOddsPct.toFixed(1) + "%" : "免費";
    $("mOuts").textContent = report.equity.outs ? `${report.equity.outs.totalOuts} 張` : "--";
    $("mSpr").textContent = report.spr.toFixed(2);
    $("summaryText").textContent = report.summaryZh;

    const maxAbs = Math.max(1, ...report.actions.map((a) => Math.abs(a.evBb)));
    const listEl = $("actionsList");
    listEl.innerHTML = "";
    report.actions.forEach((act) => {
      const pctW = Math.min(100, Math.max(3, (Math.abs(act.evBb) / maxAbs) * 100));
      const col = act.evBb >= 0 ? (act.isBest ? "var(--green)" : "#16A34A") : "var(--red)";
      const row = document.createElement("div");
      row.className = "ev-row";
      row.innerHTML = `
        <div class="ev-top">
          <span style="color:${act.isBest ? "var(--gold)" : "var(--text)"}">${act.isBest ? "★ " : ""}${act.label}</span>
          <span style="color:${col}">${act.evBb >= 0 ? "+" : ""}${act.evBb.toFixed(2)} BB</span>
        </div>
        <div class="ev-bar-track"><div class="ev-bar-fill" style="width:${pctW}%;background:${col};"></div></div>
        <div class="ev-sub">${act.note}</div>
      `;
      listEl.appendChild(row);
    });

    renderTreeTab(report);
    renderOutsTab(report);
  }

  function renderTreeNodeHtml(node, depth) {
    const winCls = node.winPct >= 55 ? "win-high" : (node.winPct < 35 ? "win-low" : "");
    const barCol = node.winPct >= 55 ? "var(--green)" : (node.winPct >= 35 ? "var(--amber)" : "var(--red)");
    const childrenHtml = node.children && node.children.length
      ? `<div class="tree-children" style="${depth >= 2 ? "display:none;" : ""}">
           ${node.children.map((ch) => renderTreeNodeHtml(ch, depth + 1)).join("")}
         </div>`
      : "";
    const toggleBtn = node.children && node.children.length
      ? `<button class="btn btn-sm tree-toggle-btn" style="padding:2px 7px;font-size:11px;">${depth >= 2 ? "展開" : "收合"}</button>`
      : "";

    return `
      <div class="tree-wrap">
        <div class="tree-node ${winCls}">
          <div class="tree-hdr">
            <span class="tree-title">${node.title}</span>
            <div style="display:flex;align-items:center;gap:4px;">
              ${depth > 0 ? `<span class="prob-badge">${node.branchProbPct.toFixed(1)}%</span>` : ""}
              ${toggleBtn}
            </div>
          </div>
          <div class="tree-sub">${node.subtitle}</div>
          <div class="win-bar-wrap">
            <div class="win-bar-track"><div class="win-bar-fill" style="width:${Math.min(100, Math.max(2, node.winPct))}%;background:${barCol};"></div></div>
            <span class="win-pct-txt" style="color:${barCol};">勝率 ${node.winPct.toFixed(1)}%</span>
          </div>
        </div>
        ${childrenHtml}
      </div>
    `;
  }

  function renderTreeTab(report) {
    const root = appState.treeMode === "outcome" ? report.outcomeTree : report.decisionTree;
    const container = $("treeContainer");
    container.innerHTML = renderTreeNodeHtml(root, 0);
    container.querySelectorAll(".tree-toggle-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const wrap = btn.closest(".tree-wrap");
        const chBox = wrap.querySelector(":scope > .tree-children");
        if (!chBox) return;
        const hidden = chBox.style.display === "none";
        chBox.style.display = hidden ? "block" : "none";
        btn.textContent = hidden ? "收合" : "展開";
      });
    });
  }

  function renderOutsTab(report) {
    const outs = report.equity.outs;
    const chipsBox = $("outsChips");
    chipsBox.innerHTML = "";
    if (!outs) {
      $("outsSummary").textContent = "僅 Flop 與 Turn 街道有後續補牌分析。";
    } else {
      $("outsSummary").textContent =
        `共 ${outs.totalOuts} 張 Outs｜下一張命中率 ${outs.turnHitPct.toFixed(1)}%｜到河牌命中率 ${outs.riverHitPct.toFixed(1)}%`;
      if (outs.totalOuts === 0) {
        chipsBox.innerHTML = `<div style="font-size:12px;color:var(--muted);">目前無直接升級為強牌型的補牌。</div>`;
      } else {
        Object.entries(outs.byLabel).forEach(([label, cards]) => {
          const row = document.createElement("div");
          row.style.marginBottom = "6px";
          const chips = cards
            .map((c) => `<span class="mini-chip suit-${PE.SUIT_CHARS[c & 3]}">${PE.cardToPretty(c)}</span>`)
            .join("");
          row.innerHTML = `<div style="font-size:12px;color:var(--blue);font-weight:700;margin-bottom:2px;">${label} (${cards.length}張)</div><div>${chips}</div>`;
          chipsBox.appendChild(row);
        });
      }
    }

    const distBox = $("handDistList");
    distBox.innerHTML = "";
    for (let cat = 8; cat >= 0; cat--) {
      const pct = report.equity.handDistribution[cat] || 0;
      const col = cat >= 4 ? "var(--gold)" : "var(--blue)";
      const row = document.createElement("div");
      row.style.marginBottom = "5px";
      row.innerHTML = `
        <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:2px;">
          <span>${PE.HAND_CATEGORY_NAMES_ZH[cat]}</span>
          <span style="font-weight:700;">${pct.toFixed(1)}%</span>
        </div>
        <div class="ev-bar-track"><div class="ev-bar-fill" style="width:${Math.min(100, pct)}%;background:${col};"></div></div>
      `;
      distBox.appendChild(row);
    }

    const rangeDesc = appState.customRange
      ? `自訂 13×13 範圍 (${appState.customRange.reduce((s, h) => s + PE.comboCountForHand(h), 0)}/1326 組)`
      : (PE.RANGE_PRESETS[appState.arch] || PE.RANGE_PRESETS.TAG).nameZh;
    $("rangeSummaryText").textContent =
      `活躍對手：${appState.oppCount} 位｜範圍設定：${rangeDesc}（場上剩餘有效組合 ${report.equity.activeOppCombos} 組）｜` +
      `勝 ${report.equity.winPct.toFixed(1)}% / 平 ${report.equity.tiePct.toFixed(1)}% / 負 ${report.equity.losePct.toFixed(1)}%`;
  }

  // ------------------------------------------------------------------
  // Modal 1: 52-Card Picker
  // ------------------------------------------------------------------
  let pickerCallback = null;
  function openCardPicker(title, targetType, slotIdx, allowUsedOverride) {
    const used = new Set();
    if (!allowUsedOverride) {
      appState.heroSlots.forEach((c) => { if (c !== null) used.add(c); });
      const needB = STREET_BOARD_SIZE[appState.street];
      appState.boardSlots.slice(0, needB).forEach((c) => { if (c !== null) used.add(c); });
      if (targetType === "hero" && appState.heroSlots[slotIdx] !== null) used.delete(appState.heroSlots[slotIdx]);
      if (targetType === "board" && appState.boardSlots[slotIdx] !== null) used.delete(appState.boardSlots[slotIdx]);
    }

    $("pickerTitle").textContent = title;
    const grid = $("pickerGrid");
    grid.innerHTML = "";
    for (let suit = 0; suit < 4; suit++) {
      const row = document.createElement("div");
      row.className = "picker-suit-row";
      for (let rank = 12; rank >= 0; rank--) {
        const card = (rank << 2) | suit;
        const btn = document.createElement("button");
        btn.type = "button";
        const isUsed = used.has(card);
        btn.className = `pick-card-btn suit-${PE.SUIT_CHARS[suit]} ${isUsed ? "used" : ""}`;
        btn.textContent = PE.cardToPretty(card);
        btn.disabled = isUsed;
        btn.addEventListener("click", () => {
          $("modalCardPicker").classList.remove("open");
          if (pickerCallback) pickerCallback(card);
        });
        row.appendChild(btn);
      }
      grid.appendChild(row);
    }

    pickerCallback = (card) => {
      if (targetType === "hero") appState.heroSlots[slotIdx] = card;
      else if (targetType === "board") appState.boardSlots[slotIdx] = card;
      if (targetType === "hero" || targetType === "board") {
        renderTable();
        triggerAnalysis();
      }
    };
    $("modalCardPicker").classList.add("open");
  }

  function openCustomCardPicker(title, onPick) {
    openCardPicker(title, "custom", 0, true);
    pickerCallback = onPick;
  }

  $("btnPickerClear").addEventListener("click", () => {
    $("modalCardPicker").classList.remove("open");
    if (pickerCallback) pickerCallback(null);
  });
  $("btnPickerClose").addEventListener("click", () => $("modalCardPicker").classList.remove("open"));

  // ------------------------------------------------------------------
  // Modal 2: 13x13 Range Matrix
  // ------------------------------------------------------------------
  let editingRangeSet = new Set();
  function initRangeEditor() {
    const presetsRow = $("rangePresetsRow");
    Object.values(PE.RANGE_PRESETS).forEach((p) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip-btn";
      btn.textContent = p.nameZh.split(" ")[0];
      btn.addEventListener("click", () => {
        editingRangeSet = new Set(p.hands);
        renderRangeGrid();
      });
      presetsRow.appendChild(btn);
    });

    const grid = $("rangeMatrixGrid");
    for (let r = 0; r < 13; r++) {
      for (let c = 0; c < 13; c++) {
        const h = PE.canonicalHandName(r, c);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "range-cell";
        btn.dataset.hand = h;
        btn.textContent = h;
        btn.addEventListener("click", () => {
          if (editingRangeSet.has(h)) editingRangeSet.delete(h);
          else editingRangeSet.add(h);
          renderRangeGrid();
        });
        grid.appendChild(btn);
      }
    }

    $("rangeTopSlider").addEventListener("input", (e) => {
      const pct = parseInt(e.target.value, 10);
      $("rangeTopVal").textContent = pct + "%";
      editingRangeSet = new Set(PE.topPercentMatrix(pct));
      renderRangeGrid();
    });

    $("btnOpenRange").addEventListener("click", () => {
      const cur = appState.customRange || (PE.RANGE_PRESETS[appState.arch] || PE.RANGE_PRESETS.TAG).hands;
      editingRangeSet = new Set(cur);
      renderRangeGrid();
      $("modalRangeEditor").classList.add("open");
    });

    $("btnRangeCancel").addEventListener("click", () => $("modalRangeEditor").classList.remove("open"));
    $("btnRangeApply").addEventListener("click", () => {
      if (editingRangeSet.size > 0) {
        appState.customRange = PE.CANONICAL_HANDS.filter((h) => editingRangeSet.has(h));
      }
      $("modalRangeEditor").classList.remove("open");
      triggerAnalysis();
    });
  }

  function renderRangeGrid() {
    let combos = 0;
    editingRangeSet.forEach((h) => { combos += PE.comboCountForHand(h); });
    $("rangeStatsBadge").textContent = `${combos}/1326 (${((combos / 1326) * 100).toFixed(1)}%)`;
    document.querySelectorAll("#rangeMatrixGrid .range-cell").forEach((btn) => {
      const h = btn.dataset.hand;
      btn.className = "range-cell";
      if (editingRangeSet.has(h)) {
        if (h.length === 2) btn.classList.add("on-pair");
        else if (h.endsWith("s")) btn.classList.add("on-suited");
        else btn.classList.add("on-off");
      }
    });
  }

  // ------------------------------------------------------------------
  // Modal 3: Mobile Camera & Screenshot Reader & Touch Calibration
  // ------------------------------------------------------------------
  let shotProfile = SR.loadProfile();
  let loadedShotSource = null; // HTMLImageElement or HTMLCanvasElement
  let lastShotResult = null;
  let detectedOutlines = [];
  let draggingBox = null;
  let camStream = null;
  let liveScanTimer = null;

  function stopCameraStream() {
    if (liveScanTimer) {
      clearInterval(liveScanTimer);
      liveScanTimer = null;
    }
    if (camStream) {
      camStream.getTracks().forEach((tr) => tr.stop());
      camStream = null;
    }
    const video = $("camVideo");
    if (video) {
      video.srcObject = null;
      video.classList.remove("active");
    }
    $("snipCanvas").classList.remove("overlay");
    $("btnToggleCam").textContent = "📹 開啟後鏡頭";
    $("btnSnapCam").style.display = "none";
    $("liveDetectedBar").style.display = "none";
  }

  async function startCameraStream() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      alert("此環境不支援即時鏡頭預覽（請確認使用 HTTPS 網址如 GitHub Pages，或改用下方「📷 原生相機」按鈕）。");
      return;
    }
    try {
      stopCameraStream();
      camStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      const video = $("camVideo");
      video.srcObject = camStream;
      await video.play();
      loadedShotSource = null;
      video.classList.add("active");
      $("snipCanvas").classList.add("overlay");
      $("btnToggleCam").textContent = "⏹ 關閉鏡頭";
      $("btnSnapCam").style.display = "inline-flex";
      $("liveDetectedBar").style.display = "flex";
      drawSnipCanvas();
      updateLiveScanLoop();
    } catch (err) {
      alert("無法開啟相機：" + (err && err.message ? err.message : err) + "\n您也可改點「📷 原生相機」拍照辨識。");
    }
  }

  function applyAutoDetectOnSource(source) {
    if (!source) return false;
    const det = SR.detectCardBoxesInSource(source, shotProfile.cropMode || "corner");
    detectedOutlines = det.cardOutlines || [];
    if (Object.keys(det.regions).length > 0) {
      shotProfile.regions = det.regions;
      SR.saveProfile(shotProfile);
      drawSnipCanvas();
      return true;
    }
    drawSnipCanvas();
    return false;
  }

  function updateLiveScanLoop() {
    if (liveScanTimer) {
      clearInterval(liveScanTimer);
      liveScanTimer = null;
    }
    if (!camStream || !$("chkLiveScan").checked) return;
    liveScanTimer = setInterval(() => {
      const video = $("camVideo");
      if (!camStream || !video || video.readyState < 2) return;
      if ($("chkAutoDetect").checked) {
        applyAutoDetectOnSource(video);
      }
      const resPack = SR.matchSource(shotProfile, video);
      lastShotResult = resPack;
      const h0 = resPack.results.hero_0 && resPack.results.hero_0.card;
      const h1 = resPack.results.hero_1 && resPack.results.hero_1.card;
      const bCards = [];
      for (let i = 0; i < 5; i++) {
        const r = resPack.results["board_" + i];
        if (r && r.card !== null) bCards.push(PE.cardToPretty(r.card));
      }
      const lockInfo = detectedOutlines.length ? `已鎖定 ${detectedOutlines.length} 張牌｜` : "";
      const hTxt = (h0 !== null && h0 !== undefined ? PE.cardToPretty(h0) : "?") + " " +
                   (h1 !== null && h1 !== undefined ? PE.cardToPretty(h1) : "?");
      $("liveDetectedText").textContent = `${lockInfo}Hero [${hTxt}] ｜ 公牌 [${bCards.length ? bCards.join(" ") : "--"}]`;
    }, 600);
  }

  function snapVideoToFrame() {
    const video = $("camVideo");
    if (!camStream || !video || video.readyState < 2) return;
    const frameCanvas = document.createElement("canvas");
    frameCanvas.width = video.videoWidth || 1280;
    frameCanvas.height = video.videoHeight || 720;
    frameCanvas.getContext("2d").drawImage(video, 0, 0, frameCanvas.width, frameCanvas.height);
    loadedShotSource = frameCanvas;
    stopCameraStream();
    if ($("chkAutoDetect").checked) {
      applyAutoDetectOnSource(loadedShotSource);
    } else {
      drawSnipCanvas();
    }
    runShotMatch();
  }

  function loadImageFileToSource(file) {
    if (!file) return;
    stopCameraStream();
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      loadedShotSource = img;
      if ($("chkAutoDetect").checked) {
        applyAutoDetectOnSource(loadedShotSource);
      } else {
        drawSnipCanvas();
      }
      runShotMatch();
      URL.revokeObjectURL(url);
    };
    img.src = url;
  }

  function syncProfilePills() {
    const isCam = shotProfile.name === "camera";
    $("profCamera").classList.toggle("active", isCam);
    $("profScreenshot").classList.toggle("active", !isCam);
    $("chkCamSmooth").checked = !!shotProfile.cameraSmooth;
    $("chkAutoDetect").checked = !!shotProfile.autoDetect;
    $("selectCropMode").value = shotProfile.cropMode || "corner";
  }

  function initScreenshotModal() {
    const slotSel = $("selectSnipSlot");
    SR.SLOT_KEYS.forEach((sk) => {
      const opt = document.createElement("option");
      opt.value = sk;
      opt.textContent = SR.SLOT_LABELS_ZH[sk];
      slotSel.appendChild(opt);
    });

    $("btnOpenScreenshot").addEventListener("click", () => {
      syncProfilePills();
      refreshShotStats();
      drawSnipCanvas();
      $("modalScreenshot").classList.add("open");
    });

    const closeModal = () => {
      stopCameraStream();
      $("modalScreenshot").classList.remove("open");
    };
    $("btnShotClose").addEventListener("click", closeModal);

    // Profile switch
    [$("profCamera"), $("profScreenshot")].forEach((pill) => {
      pill.addEventListener("click", () => {
        const target = pill.dataset.prof;
        shotProfile = SR.loadProfile(target);
        SR.saveProfile(shotProfile);
        syncProfilePills();
        refreshShotStats();
        drawSnipCanvas();
        if (loadedShotSource) runShotMatch();
        else $("shotSlotList").innerHTML = "";
      });
    });

    $("btnToggleCam").addEventListener("click", () => {
      if (camStream) stopCameraStream();
      else startCameraStream();
    });
    $("btnSnapCam").addEventListener("click", snapVideoToFrame);
    $("btnAutoDetectNow").addEventListener("click", () => {
      const src = loadedShotSource || (camStream ? $("camVideo") : null);
      if (!src) {
        alert("請先開啟後鏡頭或載入照片。");
        return;
      }
      const ok = applyAutoDetectOnSource(src);
      if (!ok) {
        alert("未偵測到明確的白色牌面輪廓，建議稍微拉近鏡頭或讓牌面與桌面底色保持對比。");
      } else {
        runShotMatch();
      }
    });
    $("chkAutoDetect").addEventListener("change", (e) => {
      shotProfile.autoDetect = e.target.checked;
      SR.saveProfile(shotProfile);
    });
    $("selectCropMode").addEventListener("change", (e) => {
      shotProfile.cropMode = e.target.value;
      SR.saveProfile(shotProfile);
      const src = loadedShotSource || (camStream ? $("camVideo") : null);
      if (src && $("chkAutoDetect").checked) {
        applyAutoDetectOnSource(src);
        runShotMatch();
      }
    });
    $("chkLiveScan").addEventListener("change", updateLiveScanLoop);
    $("chkCamSmooth").addEventListener("change", (e) => {
      shotProfile.cameraSmooth = e.target.checked;
      SR.saveProfile(shotProfile);
      if (loadedShotSource) runShotMatch();
    });

    $("btnLoadDefaultBoxes").addEventListener("click", () => {
      shotProfile.regions = SR.getDefaultCameraRegions();
      SR.saveProfile(shotProfile);
      refreshShotStats();
      drawSnipCanvas();
      if (loadedShotSource) runShotMatch();
    });

    $("btnAutoAlignBoard").addEventListener("click", () => {
      if (!shotProfile.regions.board_0) {
        alert("請先框選至少【翻牌 F1】（建議連同 F2 一起框選以取得間距）。");
        return;
      }
      shotProfile.regions = SR.autoAlignBoardFromFirstTwo(shotProfile.regions);
      SR.saveProfile(shotProfile);
      refreshShotStats();
      drawSnipCanvas();
      if (loadedShotSource) runShotMatch();
    });

    $("fileScreenshot").addEventListener("change", (e) => {
      loadImageFileToSource(e.target.files && e.target.files[0]);
      e.target.value = "";
    });
    $("fileCameraCapture").addEventListener("change", (e) => {
      loadImageFileToSource(e.target.files && e.target.files[0]);
      e.target.value = "";
    });

    // Clipboard paste support on desktop/mobile browsers
    window.addEventListener("paste", (e) => {
      if (!$("modalScreenshot").classList.contains("open")) return;
      const items = e.clipboardData && e.clipboardData.items;
      if (!items) return;
      for (const item of items) {
        if (item.type.startsWith("image/")) {
          loadImageFileToSource(item.getAsFile());
          break;
        }
      }
    });

    // Pointer drag boxing on snipCanvas
    const canvas = $("snipCanvas");
    function relPos(evt) {
      const rect = canvas.getBoundingClientRect();
      return {
        x: Math.max(0, Math.min(1, (evt.clientX - rect.left) / rect.width)),
        y: Math.max(0, Math.min(1, (evt.clientY - rect.top) / rect.height)),
      };
    }
    canvas.addEventListener("pointerdown", (e) => {
      if (!loadedShotSource && !camStream) return;
      canvas.setPointerCapture(e.pointerId);
      const p = relPos(e);
      draggingBox = { sx: p.x, sy: p.y, ex: p.x, ey: p.y };
    });
    canvas.addEventListener("pointermove", (e) => {
      if (!draggingBox) return;
      const p = relPos(e);
      draggingBox.ex = p.x;
      draggingBox.ey = p.y;
      drawSnipCanvas();
    });
    canvas.addEventListener("pointerup", () => {
      if (!draggingBox) return;
      const rx = Math.min(draggingBox.sx, draggingBox.ex);
      const ry = Math.min(draggingBox.sy, draggingBox.ey);
      const rw = Math.abs(draggingBox.ex - draggingBox.sx);
      const rh = Math.abs(draggingBox.ey - draggingBox.sy);
      draggingBox = null;
      if (rw >= 0.015 && rh >= 0.015) {
        const sk = slotSel.value;
        shotProfile.regions[sk] = { rx, ry, rw, rh };
        SR.saveProfile(shotProfile);
        const curIdx = SR.SLOT_KEYS.indexOf(sk);
        if (curIdx >= 0 && curIdx < SR.SLOT_KEYS.length - 1) {
          slotSel.value = SR.SLOT_KEYS[curIdx + 1];
        }
      }
      drawSnipCanvas();
      if (loadedShotSource) runShotMatch();
    });

    $("btnRunMatch").addEventListener("click", runShotMatch);
    $("btnClearShotProfile").addEventListener("click", () => {
      shotProfile = SR.defaultProfile(shotProfile.name);
      SR.saveProfile(shotProfile);
      refreshShotStats();
      drawSnipCanvas();
      $("shotSlotList").innerHTML = "";
    });

    $("btnApplyShot").addEventListener("click", applyShotToTable);
  }

  function refreshShotStats() {
    const nc = Object.keys(shotProfile.cardTemplates).length;
    const nr = Object.keys(shotProfile.rankTemplates).length;
    const ns = Object.keys(shotProfile.suitTemplates).length;
    const nreg = Object.keys(shotProfile.regions).length;
    $("shotStats").textContent = `[${shotProfile.name}] 已框選 ${nreg}/7 區｜已錄製 ${nc} 張牌 · ${nr}/13 點數 · ${ns}/4 花色`;
  }

  function drawSnipCanvas() {
    const canvas = $("snipCanvas");
    const ctx = canvas.getContext("2d");

    if (camStream) {
      const video = $("camVideo");
      const vw = video.clientWidth || 480;
      const vh = video.clientHeight || 270;
      canvas.width = vw;
      canvas.height = vh;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    } else if (!loadedShotSource) {
      canvas.width = 480;
      canvas.height = 190;
      ctx.fillStyle = "#0B1117";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#94A3B8";
      ctx.font = "13px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("點上方「📹 開啟後鏡頭」或「📷 原生相機 / 📁 選截圖」", 240, 96);
      return;
    } else {
      const srcW = loadedShotSource.naturalWidth || loadedShotSource.width;
      const srcH = loadedShotSource.naturalHeight || loadedShotSource.height;
      const maxW = 520;
      const scale = Math.min(1, maxW / srcW);
      canvas.width = Math.round(srcW * scale);
      canvas.height = Math.round(srcH * scale);
      ctx.drawImage(loadedShotSource, 0, 0, canvas.width, canvas.height);
    }

    // Draw auto-detected full card outlines in glowing green
    if (detectedOutlines && detectedOutlines.length) {
      ctx.save();
      ctx.setLineDash([5, 3]);
      ctx.strokeStyle = "#22C55E";
      ctx.lineWidth = 2;
      for (const box of detectedOutlines) {
        ctx.strokeRect(
          box.rx * canvas.width,
          box.ry * canvas.height,
          box.rw * canvas.width,
          box.rh * canvas.height
        );
      }
      ctx.restore();
    }

    for (const [sk, reg] of Object.entries(shotProfile.regions)) {
      const x = reg.rx * canvas.width;
      const y = reg.ry * canvas.height;
      const w = reg.rw * canvas.width;
      const h = reg.rh * canvas.height;
      ctx.strokeStyle = "#38BDF8";
      ctx.lineWidth = 2;
      ctx.strokeRect(x, y, w, h);
      ctx.fillStyle = "rgba(11,17,23,0.78)";
      ctx.fillRect(x, Math.max(0, y - 15), 76, 14);
      ctx.fillStyle = "#F59E0B";
      ctx.font = "bold 10px sans-serif";
      ctx.fillText(SR.SLOT_LABELS_ZH[sk], x + 2, Math.max(11, y - 4));
    }

    if (draggingBox) {
      const x = Math.min(draggingBox.sx, draggingBox.ex) * canvas.width;
      const y = Math.min(draggingBox.sy, draggingBox.ey) * canvas.height;
      const w = Math.abs(draggingBox.ex - draggingBox.sx) * canvas.width;
      const h = Math.abs(draggingBox.ey - draggingBox.sy) * canvas.height;
      ctx.strokeStyle = "#22C55E";
      ctx.lineWidth = 2.5;
      ctx.strokeRect(x, y, w, h);
    }
  }

  function runShotMatch() {
    refreshShotStats();
    const list = $("shotSlotList");
    list.innerHTML = "";
    const src = loadedShotSource || (camStream ? $("camVideo") : null);
    if (!src) return;

    lastShotResult = SR.matchSource(shotProfile, src);
    SR.SLOT_KEYS.forEach((sk) => {
      if (!shotProfile.regions[sk]) return;
      const res = lastShotResult.results[sk];
      const prev = lastShotResult.previews[sk];
      const row = document.createElement("div");
      row.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px;background:var(--bg-card);border-radius:8px;margin-bottom:4px;";

      const left = document.createElement("div");
      left.style.cssText = "display:flex;align-items:center;gap:8px;";
      if (prev && prev.previewCanvas) {
        prev.previewCanvas.style.cssText = "width:30px;height:40px;border-radius:4px;border:1px solid #334155;";
        left.appendChild(prev.previewCanvas);
      }
      const txt = document.createElement("div");
      let statusTxt = "未辨識";
      let col = "var(--gold)";
      if (res && res.method === "empty") { statusTxt = "空槽位"; col = "var(--muted)"; }
      else if (res && res.card !== null) {
        statusTxt = `${PE.cardToPretty(res.card)} (${(res.confidence * 100).toFixed(0)}%)`;
        col = "var(--green)";
      }
      txt.innerHTML = `<div style="font-size:12px;font-weight:700;">${SR.SLOT_LABELS_ZH[sk]}</div><div style="font-size:12px;font-weight:800;color:${col};">${statusTxt}</div>`;
      left.appendChild(txt);

      const right = document.createElement("div");
      right.style.cssText = "display:flex;gap:4px;";
      const btnTag = document.createElement("button");
      btnTag.type = "button";
      btnTag.className = "btn btn-sm btn-blue";
      btnTag.textContent = "標記牌";
      btnTag.addEventListener("click", () => {
        openCustomCardPicker(`標記【${SR.SLOT_LABELS_ZH[sk]}】`, (card) => {
          if (card === null) return;
          SR.recordSample(shotProfile, sk, prev.rgb, PE.cardToStr(card), false);
          SR.saveProfile(shotProfile);
          runShotMatch();
        });
      });
      const btnEmpty = document.createElement("button");
      btnEmpty.type = "button";
      btnEmpty.className = "btn btn-sm";
      btnEmpty.textContent = "空位";
      btnEmpty.addEventListener("click", () => {
        SR.recordSample(shotProfile, sk, prev.rgb, null, true);
        SR.saveProfile(shotProfile);
        runShotMatch();
      });
      right.appendChild(btnTag);
      right.appendChild(btnEmpty);

      row.appendChild(left);
      row.appendChild(right);
      list.appendChild(row);
    });
  }

  function applyShotToTable() {
    if (!lastShotResult && camStream) {
      lastShotResult = SR.matchSource(shotProfile, $("camVideo"));
    }
    if (!lastShotResult) return;
    const res = lastShotResult.results;
    const h0 = res.hero_0 ? res.hero_0.card : null;
    const h1 = res.hero_1 ? res.hero_1.card : null;
    if (h0 === null || h1 === null) {
      alert("尚未辨識出完整的 2 張 Hero 底牌，請先點擊「📸 拍照鎖定辨識」並用「標記牌」錄製樣板。");
      return;
    }
    const board = [];
    for (let i = 0; i < 5; i++) {
      const r = res["board_" + i];
      if (!r || r.card === null) break;
      board.push(r.card);
    }
    if (board.length >= 5) appState.street = "River";
    else if (board.length === 4) appState.street = "Turn";
    else if (board.length >= 3) appState.street = "Flop";
    else appState.street = "Preflop";

    appState.heroSlots = [h0, h1];
    const needB = STREET_BOARD_SIZE[appState.street];
    appState.boardSlots = [0, 1, 2, 3, 4].map((i) => (i < needB ? board[i] : null));
    stopCameraStream();
    $("modalScreenshot").classList.remove("open");
    renderTable();
    triggerAnalysis();
  }

  // Boot
  initWorker();
  initControls();
  initRangeEditor();
  initScreenshotModal();
  loadScenario($("scenarioSelect").value);
})();
