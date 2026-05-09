const DEFAULT_API_BASE = (() => {
  if (window.location.protocol === "http:" || window.location.protocol === "https:") {
    return window.location.origin;
  }
  return "http://127.0.0.1:8000";
})();

function joinUrl(baseUrl, path) {
  const root = baseUrl.replace(/\/+$/, "");
  const suffix = path.startsWith("/") ? path : `/${path}`;
  return `${root}${suffix}`;
}

async function parseResponse(response) {
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const message = typeof payload === "string"
      ? payload
      : payload?.message || payload?.error || `HTTP ${response.status}`;
    throw new Error(message);
  }

  return payload;
}

export class ApiClient {
  constructor(baseUrl = DEFAULT_API_BASE) {
    this.baseUrl = baseUrl;
  }

  setBaseUrl(nextBaseUrl) {
    this.baseUrl = nextBaseUrl || DEFAULT_API_BASE;
  }

  async request(path) {
    const response = await fetch(joinUrl(this.baseUrl, path), {
      headers: {
        Accept: "application/json",
      },
    });
    return parseResponse(response);
  }

  async loadHealth() {
    return this.request("/health");
  }

  async loadSnapshot() {
    const payload = await this.request("/api/meta/snapshot");
    return payload.data || payload;
  }

  async loadDashboard(userId = "default", preview = 5) {
    const payload = await this.request(`/api/dashboard?user_id=${encodeURIComponent(userId)}&preview=${encodeURIComponent(preview)}`);
    return payload.data || payload;
  }

  async loadWatchlist(userId = "default") {
    const payload = await this.request(`/api/watchlist/${encodeURIComponent(userId)}`);
    return payload.data || payload;
  }

  async loadRecommendations(limit = 6) {
    const payload = await this.request(`/api/signals/bullish?n=${encodeURIComponent(limit)}`);
    return payload.data || payload;
  }

  async loadChart(code, period = 120) {
    const payload = await this.request(`/api/stocks/${encodeURIComponent(code)}/chart?period=${encodeURIComponent(period)}`);
    return payload.data || payload;
  }

  async loadAutotradeState() {
    const payload = await this.request("/api/autotrade/state");
    return payload.data || payload;
  }

  async loadAutotradeCandidates(limit = 8) {
    const payload = await this.request(`/api/autotrade/candidates?limit=${encodeURIComponent(limit)}`);
    return payload.data || payload;
  }

  async loadAutotradePositions() {
    const payload = await this.request("/api/autotrade/positions");
    return payload.data || payload;
  }

  async loadAutotradeOrders(limit = 8) {
    const payload = await this.request(`/api/autotrade/orders?limit=${encodeURIComponent(limit)}`);
    return payload.data || payload;
  }

  async loadAutotradeSummary(limit = 8) {
    const payload = await this.request(`/api/autotrade/summary?limit=${encodeURIComponent(limit)}`);
    return payload.data || payload;
  }
}

export function getDefaultApiBase() {
  return DEFAULT_API_BASE;
}
