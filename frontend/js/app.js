import { ApiClient, getDefaultApiBase } from "./api-client.js";

const STORAGE_KEYS = {
  apiBase: "kiwoom.frontend.apiBase",
  userId: "kiwoom.frontend.userId",
};

const LOCALE = "ko-KR";

const SIGNAL_LABELS = {
  BULLISH_CANDIDATE: "상승 후보",
  BEARISH_WATCH: "하락 주의",
  BREAKDOWN: "지지 이탈",
  NEUTRAL: "관망",
};

const PATTERN_LABELS = {
  EARLY_TURN: "초기 반전",
  TIGHT_BASE: "타이트 베이스",
  BREAKOUT_READY: "돌파 직전",
  UP_CHANNEL: "상승 채널",
  EXTENDED: "과열",
  WEAK_MIXED: "약세 혼합",
  NONE: "패턴 없음",
};

const TRADE_SETUP_LABELS = {
  breakout: "돌파 전략",
  pullback: "눌림 전략",
  rebound: "반등 전략",
  breakdown_follow: "이탈 추세",
  none: "관망",
};

const STATUS_LABELS = {
  now: "즉시 검토",
  wait: "대기",
  chase_forbidden: "추격 금지",
  ready: "준비됨",
  OPEN: "보유 중",
  CLOSED: "종료",
  STOPPED: "중지",
  RUNNING: "실행 중",
  IDLE: "대기",
};

const MODE_LABELS = {
  real: "실거래",
  paper: "모의투자",
};

const ORDER_ACTION_LABELS = {
  BUY: "매수",
  SELL: "매도",
  buy: "매수",
  sell: "매도",
};

const SYMBOL_NAME_OVERRIDES = {
  "005930": "삼성전자",
};

const dom = {
  connectionForm: document.querySelector("#connection-form"),
  apiBaseInput: document.querySelector("#api-base-input"),
  userIdInput: document.querySelector("#user-id-input"),
  sidebarApiStatus: document.querySelector("#sidebar-api-status"),
  sidebarSnapshotTime: document.querySelector("#sidebar-snapshot-time"),
  sidebarUser: document.querySelector("#sidebar-user"),
  healthPill: document.querySelector("#health-pill"),
  metricServerTime: document.querySelector("#metric-server-time"),
  metricServerNote: document.querySelector("#metric-server-note"),
  metricSnapshotItems: document.querySelector("#metric-snapshot-items"),
  metricSnapshotNote: document.querySelector("#metric-snapshot-note"),
  metricSignalRatio: document.querySelector("#metric-signal-ratio"),
  metricSignalNote: document.querySelector("#metric-signal-note"),
  metricWatchlistTotal: document.querySelector("#metric-watchlist-total"),
  metricWatchlistNote: document.querySelector("#metric-watchlist-note"),
  dashboardSignalBreakdown: document.querySelector("#dashboard-signal-breakdown"),
  dashboardWatchlistPreview: document.querySelector("#dashboard-watchlist-preview"),
  dashboardFilterPresets: document.querySelector("#dashboard-filter-presets"),
  dashboardSchemaVersion: document.querySelector("#dashboard-schema-version"),
  dashboardWeightsNote: document.querySelector("#dashboard-weights-note"),
  recommendationsBody: document.querySelector("#recommendations-body"),
  refreshRecommendations: document.querySelector("#refresh-recommendations"),
  watchlistList: document.querySelector("#watchlist-list"),
  refreshWatchlist: document.querySelector("#refresh-watchlist"),
  chartTitle: document.querySelector("#chart-title"),
  chartSymbol: document.querySelector("#chart-symbol"),
  chartCanvas: document.querySelector("#chart-canvas"),
  chartLastClose: document.querySelector("#chart-last-close"),
  chartRange: document.querySelector("#chart-range"),
  chartBias: document.querySelector("#chart-bias"),
  refreshAutotrade: document.querySelector("#refresh-autotrade"),
  autotradeModePill: document.querySelector("#autotrade-mode-pill"),
  autotradeState: document.querySelector("#autotrade-state"),
  autotradeStateNote: document.querySelector("#autotrade-state-note"),
  autotradePositionsOpen: document.querySelector("#autotrade-positions-open"),
  autotradePositionsNote: document.querySelector("#autotrade-positions-note"),
  autotradeReadyCount: document.querySelector("#autotrade-ready-count"),
  autotradeReadyNote: document.querySelector("#autotrade-ready-note"),
  autotradeRealizedPnl: document.querySelector("#autotrade-realized-pnl"),
  autotradeUpdatedAt: document.querySelector("#autotrade-updated-at"),
  autotradeCandidatesBody: document.querySelector("#autotrade-candidates-body"),
  autotradePositionsList: document.querySelector("#autotrade-positions-list"),
  autotradeOrdersList: document.querySelector("#autotrade-orders-list"),
  navLinks: Array.from(document.querySelectorAll(".nav-link")),
  workspaceChips: Array.from(document.querySelectorAll(".workspace-chip")),
  sections: Array.from(document.querySelectorAll("main section[id]")),
};

const initialApiBase =
  new URLSearchParams(window.location.search).get("apiBase")
  || localStorage.getItem(STORAGE_KEYS.apiBase)
  || getDefaultApiBase();

const initialUserId = localStorage.getItem(STORAGE_KEYS.userId) || "default";

const state = {
  apiBase: initialApiBase,
  userId: initialUserId,
  selectedCode: null,
  unsupportedChartCodes: new Set(),
};

const api = new ApiClient(state.apiBase);

dom.apiBaseInput.value = state.apiBase;
dom.userIdInput.value = state.userId;
dom.sidebarUser.textContent = state.userId;

function formatNumber(value, options = {}) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "--";
  }
  return new Intl.NumberFormat(LOCALE, options).format(Number(value));
}

function formatDateTime(value) {
  if (!value) {
    return "대기 중";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return String(value);
  }
  return new Intl.DateTimeFormat(LOCALE, {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll("\"", "&quot;")
    .replaceAll("'", "&#39;");
}

function setPillStatus(element, variant, text) {
  element.className = `status-pill ${variant}`;
  element.textContent = text;
}

function setActiveNavigation(sectionId) {
  const targetHash = sectionId ? `#${sectionId}` : "#dashboard";
  [...dom.navLinks, ...dom.workspaceChips].forEach((link) => {
    const isActive = link.getAttribute("href") === targetHash;
    link.classList.toggle("active", isActive);
    if (isActive) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  });
}

function syncNavigationFromHash() {
  const hash = window.location.hash || "#dashboard";
  const nextSectionId = hash.startsWith("#") ? hash.slice(1) : "dashboard";
  setActiveNavigation(nextSectionId || "dashboard");
}

function bindSectionObserver() {
  if (!("IntersectionObserver" in window) || !dom.sections.length) {
    syncNavigationFromHash();
    return;
  }
  const observer = new IntersectionObserver((entries) => {
    const visibleEntry = entries
      .filter((entry) => entry.isIntersecting)
      .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
    if (visibleEntry?.target?.id) {
      setActiveNavigation(visibleEntry.target.id);
    }
  }, {
    rootMargin: "-22% 0px -55% 0px",
    threshold: [0.2, 0.35, 0.55],
  });
  dom.sections.forEach((section) => observer.observe(section));
}

function signalClass(signalState) {
  if ((signalState || "").includes("BULLISH")) {
    return "bullish";
  }
  if ((signalState || "").includes("BEAR") || (signalState || "").includes("BREAK")) {
    return "bearish";
  }
  return "neutral";
}

function sanitizeName(name, fallbackCode = "") {
  const raw = String(name ?? "").trim();
  if (!raw || /^[?？�]+$/.test(raw)) {
    if (fallbackCode && SYMBOL_NAME_OVERRIDES[fallbackCode]) {
      return SYMBOL_NAME_OVERRIDES[fallbackCode];
    }
    return fallbackCode || "종목명 확인 필요";
  }
  return raw;
}

function labelSignal(signalState) {
  return SIGNAL_LABELS[signalState] || signalState || "관망";
}

function labelPattern(patternName) {
  return PATTERN_LABELS[patternName] || patternName || "--";
}

function labelSetup(setup) {
  return TRADE_SETUP_LABELS[setup] || setup || "--";
}

function labelStatus(status) {
  return STATUS_LABELS[status] || status || "--";
}

function labelMode(mode) {
  return MODE_LABELS[mode] || mode || "모의투자";
}

function labelOrderAction(action) {
  return ORDER_ACTION_LABELS[action] || action || "이벤트";
}

function labelBlockReason(reason) {
  const raw = String(reason ?? "").trim();
  if (!raw) {
    return "";
  }
  const lower = raw.toLowerCase();
  if (lower.includes("rule_engine_buy")) return "자동매수 규칙";
  if (lower.includes("warning")) return "경고 문구로 제외";
  if (lower.includes("score below")) return "점수 기준 미달";
  if (lower.includes("risk reward")) return "손익비 기준 미달";
  if (lower.includes("not bullish")) return "상승 후보 아님";
  if (lower.includes("unsupported")) return "지원하지 않는 전략";
  if (lower.includes("execution status")) return "실행 상태로 제외";
  if (lower.includes("extended")) return "과열 패턴 제외";
  if (lower.includes("current price")) return "현재가 없음";
  return raw;
}

function humanizeError(error, fallback = "요청을 처리하지 못했습니다.") {
  const raw = String(error?.message || error || "").trim();
  if (!raw) {
    return fallback;
  }
  if (raw.includes("Failed to fetch")) {
    return "서버에 연결하지 못했습니다. API 주소와 서버 상태를 확인해 주세요.";
  }
  if (raw.includes("종목을 찾을 수 없습니다")) {
    return "이 종목은 현재 웹 차트를 제공하지 않습니다.";
  }
  return raw;
}

function isChartUnavailable(error) {
  const raw = String(error?.message || error || "").trim();
  return raw.includes("종목을 찾을 수 없습니다");
}

function isUnsupportedChartCode(code) {
  return Boolean(code) && state.unsupportedChartCodes.has(code);
}

function symbolActionLabel(code, fallback = "차트 보기") {
  return isUnsupportedChartCode(code) ? "차트 없음" : fallback;
}

function symbolActionDisabledAttr(code) {
  return isUnsupportedChartCode(code) ? 'disabled aria-disabled="true"' : "";
}

function syncSymbolButtonsForCode(code) {
  if (!code) {
    return;
  }
  document.querySelectorAll(`[data-code="${code}"]`).forEach((button) => {
    if (isUnsupportedChartCode(code)) {
      button.disabled = true;
      button.setAttribute("aria-disabled", "true");
      button.textContent = "차트 없음";
      button.title = "이 종목은 현재 웹 차트를 제공하지 않습니다.";
      return;
    }
    button.disabled = false;
    button.removeAttribute("aria-disabled");
    button.title = "";
    button.textContent = button.classList.contains("symbol-button") && button.closest("#autotrade")
      ? "상세 보기"
      : "차트 보기";
  });
}

function renderDashboardUnavailable(message) {
  dom.metricServerTime.textContent = "--";
  dom.metricServerNote.textContent = message;
  dom.metricSnapshotItems.textContent = "--";
  dom.metricSnapshotNote.textContent = message;
  dom.metricSignalRatio.textContent = "-- / --";
  dom.metricSignalNote.textContent = "신호 분포를 불러오지 못했습니다.";
  dom.metricWatchlistTotal.textContent = "--";
  dom.metricWatchlistNote.textContent = "관심종목 합계를 확인하지 못했습니다.";
  dom.dashboardSignalBreakdown.innerHTML = `<span class="signal-tag neutral">데이터 없음</span>`;
  dom.dashboardWatchlistPreview.innerHTML = `<div class="stack-mini-item muted">대시보드 미리보기를 불러오지 못했습니다.</div>`;
  dom.dashboardFilterPresets.innerHTML = `<span class="signal-tag neutral">메타데이터 없음</span>`;
  dom.dashboardSchemaVersion.textContent = "대시보드 데이터를 확인하지 못했습니다.";
  dom.dashboardWeightsNote.textContent = "가중치 정보를 확인하지 못했습니다.";
}

function renderAutotradeUnavailable(message) {
  dom.autotradeState.textContent = "오프라인";
  dom.autotradeStateNote.textContent = message;
  dom.autotradePositionsOpen.textContent = "--";
  dom.autotradePositionsNote.textContent = "포지션 데이터를 확인하지 못했습니다.";
  dom.autotradeReadyCount.textContent = "--";
  dom.autotradeReadyNote.textContent = "자동매매 후보를 확인하지 못했습니다.";
  dom.autotradeRealizedPnl.textContent = "--";
  dom.autotradeUpdatedAt.textContent = "자동매매 갱신 시각을 확인하지 못했습니다.";
  setPillStatus(dom.autotradeModePill, "error", "확인 불가");
  dom.autotradeCandidatesBody.innerHTML = `<tr><td colspan="7" class="empty-cell">${escapeHtml(message)}</td></tr>`;
  dom.autotradePositionsList.innerHTML = `
    <article class="stack-item placeholder">
      <strong>보유 포지션을 불러오지 못했습니다</strong>
      <p>${escapeHtml(message)}</p>
    </article>
  `;
  dom.autotradeOrdersList.innerHTML = `
    <article class="stack-item placeholder">
      <strong>주문 내역을 불러오지 못했습니다</strong>
      <p>${escapeHtml(message)}</p>
    </article>
  `;
}

async function withButtonBusy(button, busyLabel, task) {
  const previous = button.textContent;
  button.disabled = true;
  button.textContent = busyLabel;
  try {
    return await task();
  } finally {
    button.disabled = false;
    button.textContent = previous;
  }
}

function renderRecommendations(rows) {
  if (!rows?.length) {
    dom.recommendationsBody.innerHTML = `
      <tr>
        <td colspan="6" class="empty-cell">추천 결과가 아직 없습니다.</td>
      </tr>
    `;
    return;
  }

  dom.recommendationsBody.innerHTML = rows.map((row) => `
    <tr>
      <td>${escapeHtml(row.code)}</td>
      <td>${escapeHtml(sanitizeName(row.name, row.code))}</td>
      <td>${escapeHtml(labelPattern(row.pattern_name))}</td>
      <td>${formatNumber(row.total_score, { maximumFractionDigits: 2 })}</td>
      <td><span class="signal-tag ${signalClass(row.signal_state)}">${escapeHtml(labelSignal(row.signal_state))}</span></td>
      <td><button class="ghost-button symbol-button" data-code="${escapeHtml(row.code)}" data-name="${escapeHtml(sanitizeName(row.name, row.code))}" type="button" ${symbolActionDisabledAttr(row.code)}>${symbolActionLabel(row.code)}</button></td>
    </tr>
  `).join("");
}

function renderWatchlist(items) {
  if (!items?.length) {
    dom.watchlistList.innerHTML = `
      <article class="stack-item placeholder">
        <strong>관심종목이 없습니다</strong>
        <p>이 사용자의 관심종목 목록이 비어 있습니다.</p>
      </article>
    `;
    return;
  }

  dom.watchlistList.innerHTML = items.map((item) => `
    <article class="stack-item">
      <div class="stack-item-header">
        <div>
          <strong>${escapeHtml(sanitizeName(item.name, item.code))}</strong>
          <div class="eyebrow">${escapeHtml(item.code)}</div>
        </div>
        <button class="ghost-button symbol-button" data-code="${escapeHtml(item.code)}" data-name="${escapeHtml(sanitizeName(item.name, item.code))}" type="button" ${symbolActionDisabledAttr(item.code)}>${symbolActionLabel(item.code)}</button>
      </div>
      <div class="stack-item-meta">
        <span>추가일 ${escapeHtml(formatDateTime(item.added_at))}</span>
      </div>
    </article>
  `).join("");
}

function renderDashboard(payload) {
  const snapshot = payload?.snapshot || {};
  const signalCounts = snapshot.signal_counts || {};
  const weightPresets = payload?.meta?.weight_presets || {};
  const watchlist = payload?.watchlist || {};

  dom.metricSnapshotItems.textContent = formatNumber(snapshot.total_scanned || 0);
  dom.metricSnapshotNote.textContent = snapshot.scanned_at
    ? `최근 스캔 ${formatDateTime(snapshot.scanned_at)}`
    : "스냅샷 정보가 없습니다.";
  dom.metricWatchlistTotal.textContent = formatNumber(watchlist.total || 0);
  dom.metricWatchlistNote.textContent = watchlist.total
    ? `관심종목 ${formatNumber(watchlist.total)}개를 불러왔습니다.`
    : "이 사용자의 관심종목이 없습니다.";

  const bullish = signalCounts.BULLISH_CANDIDATE || 0;
  const risk = (signalCounts.BEARISH_WATCH || 0) + (signalCounts.BREAKDOWN || 0);
  dom.metricSignalRatio.textContent = `${formatNumber(bullish)} / ${formatNumber(risk)}`;
  dom.metricSignalNote.textContent = "상승 후보 수와 경고 종목 수를 함께 보여줍니다.";

  dom.dashboardSignalBreakdown.innerHTML = Object.entries(signalCounts).length
    ? Object.entries(signalCounts).map(([name, count]) => `
        <span class="signal-tag ${signalClass(name)}">${escapeHtml(labelSignal(name))} ${formatNumber(count)}</span>
      `).join("")
    : `<span class="signal-tag neutral">스냅샷 대기 중</span>`;

  dom.dashboardWatchlistPreview.innerHTML = watchlist.items?.length
    ? watchlist.items.map((item) => `
        <div class="stack-mini-item">
          <strong>${escapeHtml(item.code)}</strong>
          <span>${escapeHtml(sanitizeName(item.name, item.code))}</span>
        </div>
      `).join("")
    : `<div class="stack-mini-item muted">관심종목 요약이 아직 없습니다.</div>`;

  dom.dashboardFilterPresets.innerHTML = Object.keys(weightPresets).length
    ? Object.keys(weightPresets).slice(0, 6).map((name) => `
        <span class="signal-tag neutral">${escapeHtml(name)}</span>
      `).join("")
    : `<span class="signal-tag neutral">메타데이터 없음</span>`;

  dom.dashboardSchemaVersion.textContent = `스키마 v${snapshot.schema_version || "--"} · 생성 ${formatDateTime(payload.generated_at)}`;

  if (snapshot.weights) {
    dom.dashboardWeightsNote.textContent = `현재 가중치: RS ${snapshot.weights.rs}, 패턴 ${snapshot.weights.pattern}, 품질 ${snapshot.weights.quality}`;
  } else {
    dom.dashboardWeightsNote.textContent = "가중치 정보가 아직 없습니다.";
  }
}

function renderChartPlaceholder(message) {
  dom.chartTitle.textContent = "선택 종목 미리보기";
  dom.chartCanvas.innerHTML = `<div class="chart-placeholder">${escapeHtml(message)}</div>`;
  dom.chartLastClose.textContent = "--";
  dom.chartRange.textContent = "--";
  dom.chartBias.textContent = "대기 중";
  setPillStatus(dom.chartSymbol, "neutral", state.selectedCode || "종목 없음");
}

function describeBias(candles) {
  if (!candles?.length) {
    return "대기 중";
  }
  const first = Number(candles[0]?.close || 0);
  const last = Number(candles[candles.length - 1]?.close || 0);
  if (last > first) return "상승";
  if (last < first) return "조정";
  return "보합";
}

function buildPath(candles) {
  const closes = candles.map((item) => Number(item.close || 0)).filter((value) => Number.isFinite(value));
  if (!closes.length) {
    return "";
  }

  const min = Math.min(...closes);
  const max = Math.max(...closes);
  const width = 1000;
  const height = 320;
  const padding = 28;
  const range = max - min || 1;

  return closes.map((value, index) => {
    const x = padding + ((width - padding * 2) * index) / Math.max(closes.length - 1, 1);
    const y = height - padding - ((value - min) / range) * (height - padding * 2);
    return `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
  }).join(" ");
}

function renderChart(chartData, label) {
  const candles = chartData?.candles || [];
  if (!candles.length) {
    renderChartPlaceholder("이 종목의 차트 캐시가 아직 준비되지 않았습니다.");
    return;
  }

  const last = candles[candles.length - 1];
  const high = Math.max(...candles.map((item) => Number(item.high || 0)));
  const low = Math.min(...candles.map((item) => Number(item.low || 0)));
  const path = buildPath(candles);

  dom.chartCanvas.innerHTML = `
    <svg viewBox="0 0 1000 320" class="chart-line-shadow" preserveAspectRatio="none" aria-hidden="true">
      <path d="${path}"></path>
    </svg>
    <svg viewBox="0 0 1000 320" class="chart-line" preserveAspectRatio="none" aria-hidden="true">
      <path d="${path}"></path>
    </svg>
  `;
  dom.chartTitle.textContent = `${label} 차트`;
  dom.chartLastClose.textContent = formatNumber(last.close, { maximumFractionDigits: 2 });
  dom.chartRange.textContent = `${formatNumber(low, { maximumFractionDigits: 2 })} ~ ${formatNumber(high, { maximumFractionDigits: 2 })}`;
  dom.chartBias.textContent = describeBias(candles);
  setPillStatus(dom.chartSymbol, "ok", chartData.code || label);
}

function renderAutotradeSummary(summary) {
  const stateData = summary?.state || {};
  const candidates = summary?.candidates || [];
  const positions = summary?.positions || [];
  const orders = summary?.orders || [];
  const readyCandidates = candidates.filter((item) => !item.block_reason);

  dom.autotradeState.textContent = labelStatus(stateData.engine_state || "STOPPED");
  dom.autotradeStateNote.textContent = `${labelMode(stateData.mode || "paper")} · ${stateData.generated_at ? formatDateTime(stateData.generated_at) : "상태 시각 없음"}`;
  dom.autotradePositionsOpen.textContent = formatNumber(stateData.positions_open || positions.length || 0);
  dom.autotradePositionsNote.textContent = positions.length
    ? "포지션 저장소 기준 보유 현황입니다."
    : "현재 보유 중인 포지션이 없습니다.";
  dom.autotradeReadyCount.textContent = formatNumber(readyCandidates.length);
  dom.autotradeReadyNote.textContent = candidates.length
    ? `총 ${formatNumber(candidates.length)}개 평가, 이 중 ${formatNumber(readyCandidates.length)}개 즉시 검토 가능`
    : "후보 점수를 계산하는 중입니다.";
  dom.autotradeRealizedPnl.textContent = formatNumber(stateData.orders_today_realized_pnl || 0, { maximumFractionDigits: 2 });
  dom.autotradeUpdatedAt.textContent = stateData.last_updated_at
    ? `최근 갱신 ${formatDateTime(stateData.last_updated_at)}`
    : "자동매매 갱신 시각이 아직 없습니다.";

  setPillStatus(
    dom.autotradeModePill,
    stateData.mode === "real" ? "warning" : "ok",
    labelMode(stateData.mode || "paper")
  );

  dom.autotradeCandidatesBody.innerHTML = candidates.length
    ? candidates.map((item) => `
        <tr>
          <td>${escapeHtml(item.code)}</td>
          <td>${escapeHtml(labelSetup(item.trade_setup))}</td>
          <td>${formatNumber(item.entry_min, { maximumFractionDigits: 2 })} ~ ${formatNumber(item.entry_max, { maximumFractionDigits: 2 })}</td>
          <td>${formatNumber(item.stop_loss, { maximumFractionDigits: 2 })}</td>
          <td>${formatNumber(item.risk_reward_1, { maximumFractionDigits: 2 })}</td>
          <td><span class="signal-tag ${item.block_reason ? "bearish" : "bullish"}">${escapeHtml(labelBlockReason(item.block_reason) || labelStatus(item.execution_status || "ready"))}</span></td>
          <td><button class="ghost-button symbol-button" data-code="${escapeHtml(item.code)}" data-name="${escapeHtml(sanitizeName(item.name, item.code))}" type="button" ${symbolActionDisabledAttr(item.code)}>${symbolActionLabel(item.code, "상세 보기")}</button></td>
        </tr>
      `).join("")
    : `<tr><td colspan="7" class="empty-cell">자동매매 후보가 아직 없습니다.</td></tr>`;

  dom.autotradePositionsList.innerHTML = positions.length
    ? positions.map((item) => `
        <article class="stack-item">
          <div class="stack-item-header">
            <div>
              <strong>${escapeHtml(item.code)}</strong>
              <div class="eyebrow">${escapeHtml(sanitizeName(item.name || item.group_key, item.code))}</div>
            </div>
            <span class="signal-tag neutral">${escapeHtml(labelStatus(item.status || "OPEN"))}</span>
          </div>
          <div class="stack-item-meta">
            <span>수량 ${formatNumber(item.qty)}</span>
            <span>평균가 ${formatNumber(item.avg_price, { maximumFractionDigits: 2 })}</span>
            <span>평가손익 ${formatNumber(item.unrealized_pct, { maximumFractionDigits: 2 })}%</span>
          </div>
        </article>
      `).join("")
    : `
      <article class="stack-item placeholder">
        <strong>보유 포지션이 없습니다</strong>
        <p>포지션 저장소 응답을 기다리는 중입니다.</p>
      </article>
    `;

  dom.autotradeOrdersList.innerHTML = orders.length
    ? orders.map((item) => `
        <article class="stack-item">
          <div class="stack-item-header">
            <div>
              <strong>${escapeHtml(item.code || "주문")}</strong>
              <div class="eyebrow">${escapeHtml(labelOrderAction(item.action))} · ${escapeHtml(formatDateTime(item.ts))}</div>
            </div>
            <span class="signal-tag neutral">${escapeHtml(labelBlockReason(item.reason) || item.reason || "브로커")}</span>
          </div>
          <div class="stack-item-meta">
            <span>체결가 ${formatNumber(item.price, { maximumFractionDigits: 2 })}</span>
            <span>수량 ${formatNumber(item.qty)}</span>
            <span>실현손익 ${formatNumber(item.realized_pnl, { maximumFractionDigits: 2 })}</span>
          </div>
        </article>
      `).join("")
    : `
      <article class="stack-item placeholder">
        <strong>주문 내역이 없습니다</strong>
        <p>최근 주문 활동이 이곳에 표시됩니다.</p>
      </article>
    `;
}

async function loadChart(code, label = code) {
  if (isUnsupportedChartCode(code)) {
    state.selectedCode = code;
    renderChartPlaceholder(`${code} 차트는 현재 웹에서 지원하지 않습니다.`);
    return;
  }
  state.selectedCode = code;
  try {
    const chartData = await api.loadChart(code, 120);
    state.unsupportedChartCodes.delete(code);
    syncSymbolButtonsForCode(code);
    renderChart(chartData, label);
  } catch (error) {
    if (isChartUnavailable(error)) {
      state.unsupportedChartCodes.add(code);
      syncSymbolButtonsForCode(code);
    }
    dom.chartTitle.textContent = `${label} 차트`;
    renderChartPlaceholder(`${code} 차트를 불러오지 못했습니다. ${humanizeError(error, "잠시 후 다시 시도해 주세요.")}`);
  }
}

async function loadAutotrade() {
  try {
    const summary = await api.loadAutotradeSummary(8);
    renderAutotradeSummary(summary);
  } catch (summaryError) {
    try {
      const [stateData, candidates, positions, orders] = await Promise.all([
        api.loadAutotradeState(),
        api.loadAutotradeCandidates(8),
        api.loadAutotradePositions(),
        api.loadAutotradeOrders(8),
      ]);
      renderAutotradeSummary({
        state: stateData,
        candidates,
        positions,
        orders,
      });
    } catch (fallbackError) {
      renderAutotradeUnavailable(humanizeError(fallbackError, humanizeError(summaryError)));
    }
  }
}

async function loadHealthAndDashboard() {
  const [healthResult, dashboardResult] = await Promise.allSettled([
    api.loadHealth(),
    api.loadDashboard(state.userId, 5),
  ]);

  if (healthResult.status === "rejected") {
    dom.sidebarApiStatus.textContent = "연결 안 됨";
    setPillStatus(dom.healthPill, "error", "API 연결 안 됨");
    renderDashboardUnavailable(humanizeError(healthResult.reason, "API 연결 상태를 확인해 주세요."));
    dom.sidebarSnapshotTime.textContent = "확인 불가";
    return;
  }

  const health = healthResult.value;
  dom.sidebarApiStatus.textContent = health.ok ? "연결됨" : "오류";
  setPillStatus(dom.healthPill, health.ok ? "ok" : "error", health.ok ? "API 연결됨" : "API 오류");
  dom.metricServerTime.textContent = formatDateTime(health.server_time);
  dom.metricServerNote.textContent = health.snapshot_loaded
    ? "서버 응답과 스냅샷 로딩을 확인했습니다."
    : "서버는 연결되었지만 스냅샷은 아직 없습니다.";

  if (dashboardResult.status === "fulfilled") {
    renderDashboard(dashboardResult.value);
    dom.sidebarSnapshotTime.textContent = dashboardResult.value?.snapshot?.scanned_at
      ? formatDateTime(dashboardResult.value.snapshot.scanned_at)
      : "대기 중";
  } else {
    dom.sidebarSnapshotTime.textContent = "확인 불가";
    renderDashboardUnavailable(humanizeError(dashboardResult.reason, "대시보드 데이터를 불러오지 못했습니다."));
    dom.metricServerTime.textContent = formatDateTime(health.server_time);
    dom.metricServerNote.textContent = health.snapshot_loaded
      ? "서버 응답은 확인되었지만 대시보드 데이터는 읽지 못했습니다."
      : "서버는 연결되었지만 스냅샷은 아직 없습니다.";
  }
}

async function loadRecommendations() {
  try {
    const recommendations = await api.loadRecommendations(8);
    renderRecommendations(recommendations);
  } catch (error) {
    dom.recommendationsBody.innerHTML = `
      <tr>
        <td colspan="6" class="empty-cell">추천 데이터를 불러오지 못했습니다. ${escapeHtml(humanizeError(error, "잠시 후 다시 시도해 주세요."))}</td>
      </tr>
    `;
  }
}

async function loadWatchlist() {
  try {
    const watchlist = await api.loadWatchlist(state.userId);
    const items = watchlist.items || [];
    renderWatchlist(items);
  } catch (error) {
    dom.watchlistList.innerHTML = `
      <article class="stack-item placeholder">
        <strong>관심종목을 불러오지 못했습니다</strong>
        <p>${escapeHtml(humanizeError(error, "잠시 후 다시 시도해 주세요."))}</p>
      </article>
    `;
  }
}

function bindDelegatedActions() {
  document.body.addEventListener("click", async (event) => {
    const target = event.target.closest("[data-code]");
    if (!target) {
      return;
    }
    const code = target.getAttribute("data-code");
    const name = target.getAttribute("data-name") || code;
    if (!code) {
      return;
    }
    await loadChart(code, name);
  });
}

function bindEvents() {
  dom.connectionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submitButton = dom.connectionForm.querySelector('button[type="submit"]');
    await withButtonBusy(submitButton, "적용 중...", async () => {
      state.apiBase = dom.apiBaseInput.value.trim() || getDefaultApiBase();
      state.userId = dom.userIdInput.value.trim() || "default";
      api.setBaseUrl(state.apiBase);
      dom.sidebarUser.textContent = state.userId;
      localStorage.setItem(STORAGE_KEYS.apiBase, state.apiBase);
      localStorage.setItem(STORAGE_KEYS.userId, state.userId);
      await refreshAll();
    });
  });

  dom.refreshRecommendations.addEventListener("click", () => withButtonBusy(dom.refreshRecommendations, "불러오는 중...", loadRecommendations));
  dom.refreshWatchlist.addEventListener("click", () => withButtonBusy(dom.refreshWatchlist, "불러오는 중...", loadWatchlist));
  dom.refreshAutotrade.addEventListener("click", () => withButtonBusy(dom.refreshAutotrade, "불러오는 중...", loadAutotrade));
  window.addEventListener("hashchange", syncNavigationFromHash);
  [...dom.navLinks, ...dom.workspaceChips].forEach((link) => {
    link.addEventListener("click", () => {
      const href = link.getAttribute("href") || "#dashboard";
      const sectionId = href.startsWith("#") ? href.slice(1) : "dashboard";
      setActiveNavigation(sectionId || "dashboard");
    });
  });
  bindDelegatedActions();
  bindSectionObserver();
}

async function refreshAll() {
  state.selectedCode = null;
  renderChartPlaceholder("추천 또는 관심종목에서 종목을 선택하면 차트를 미리 볼 수 있습니다.");
  await Promise.allSettled([
    loadHealthAndDashboard(),
    loadRecommendations(),
    loadWatchlist(),
    loadAutotrade(),
  ]);
}

bindEvents();
refreshAll();
