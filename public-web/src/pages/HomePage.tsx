import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { fetchLongTermBoard } from "../api/longtermApi";
import { fetchScannerSnapshot } from "../api/signalsApi";
import { formatPublicCategoryLabel, normalizePublicLongTermBoard, normalizePublicSignalRows } from "@shared/adapters/publicReadModels";
import type { PublicLongTermCandidate } from "@shared/types/publicLongterm";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatDateTime, formatInteger, formatNumber } from "@shared/utils/formatters";

type NewsItem = {
  category: string;
  company: string;
  ticker: string;
  title: string;
  summary: string;
  source: string;
  score: string;
  time: string;
};

type IndustryPulse = {
  industry: string;
  count: number;
  avgScore: number | null;
  leader: PublicLongTermCandidate | null;
};

const NEWS_ITEMS: NewsItem[] = [
  {
    category: "글로벌 뉴스",
    company: "NASDAQ Watch",
    ticker: "N",
    title: "AI 인프라, 반도체, 클라우드 뉴스가 오늘 시장 관심을 다시 끌고 있습니다",
    summary: "시장에서 자주 언급되는 테마를 빠르게 모아 관련 흐름을 이어서 보여줍니다.",
    source: "Market digest",
    score: "뉴스 언급 많음",
    time: "KST 08:10",
  },
  {
    category: "한국 시장",
    company: "종목 검색",
    ticker: "K",
    title: "국내 종목은 검색과 비교 흐름으로 확인합니다",
    summary: "종목명이나 코드로 찾고, 점수와 상대강도, 차트, 사유를 직접 확인하는 흐름으로 정리합니다.",
    source: "검색 미리보기",
    score: "바로 검색",
    time: "KST 08:00",
  },
  {
    category: "산업군 흐름",
    company: "산업군 보드",
    ticker: "L",
    title: "산업군은 1년 흐름과 종목 분포를 같이 볼 수 있습니다",
    summary: "산업군별 종목 분포와 리서치 강도를 같이 보여줍니다.",
    source: "산업군 리서치",
    score: "흐름 확인",
    time: "KST 07:45",
  },
];

function searchableText(row: PublicSignalRow) {
  return `${row.code} ${row.name} ${row.group_key ?? ""} ${row.pattern_name ?? ""}`.toLowerCase();
}

function sortSearchRows(rows: PublicSignalRow[]) {
  return [...rows].sort((left, right) => {
    const scoreDelta = (right.total_score ?? Number.NEGATIVE_INFINITY) - (left.total_score ?? Number.NEGATIVE_INFINITY);
    if (scoreDelta !== 0) return scoreDelta;
    const rsDelta = (right.rs_score ?? Number.NEGATIVE_INFINITY) - (left.rs_score ?? Number.NEGATIVE_INFINITY);
    if (rsDelta !== 0) return rsDelta;
    return left.code.localeCompare(right.code);
  });
}

function buildIndustryPulse(candidates: PublicLongTermCandidate[] = []): IndustryPulse[] {
  const groups = new Map<string, PublicLongTermCandidate[]>();
  for (const candidate of candidates) {
    const industry = candidate.industry?.trim() || "미분류";
    groups.set(industry, [...(groups.get(industry) ?? []), candidate]);
  }
  return [...groups.entries()]
    .map(([industry, groupCandidates]) => {
      const scores = groupCandidates
        .map((candidate) => candidate.longterm_score)
        .filter((score): score is number => score !== null && score !== undefined && !Number.isNaN(score));
      const avgScore = scores.length ? scores.reduce((sum, score) => sum + score, 0) / scores.length : null;
      const leader = [...groupCandidates].sort((left, right) => (right.longterm_score ?? -1) - (left.longterm_score ?? -1))[0] ?? null;
      return { industry, count: groupCandidates.length, avgScore, leader };
    })
    .sort((left, right) => {
      const scoreDelta = (right.avgScore ?? -1) - (left.avgScore ?? -1);
      if (scoreDelta !== 0) return scoreDelta;
      return right.count - left.count;
    })
    .slice(0, 5);
}

export function HomePage() {
  const [query, setQuery] = useState("");
  const scannerQuery = useQuery({
    queryKey: ["public", "home", "scanner-search"],
    queryFn: fetchScannerSnapshot,
  });
  const longTermQuery = useQuery({
    queryKey: ["public", "home", "industry-pulse"],
    queryFn: fetchLongTermBoard,
  });

  const rows = useMemo(() => normalizePublicSignalRows(scannerQuery.data?.rows ?? []), [scannerQuery.data?.rows]);
  const snapshot = scannerQuery.data?.snapshot ?? null;
  const normalizedQuery = query.trim().toLowerCase();
  const searchRows = useMemo(() => {
    const sortedRows = sortSearchRows(rows);
    if (!normalizedQuery) return sortedRows.slice(0, 5);
    return sortedRows.filter((row) => searchableText(row).includes(normalizedQuery)).slice(0, 5);
  }, [normalizedQuery, rows]);
  const industryPulse = useMemo(() => buildIndustryPulse(normalizePublicLongTermBoard(longTermQuery.data).candidates ?? []), [longTermQuery.data]);
  const updatedAt = snapshot?.snapshot_updated_at ?? snapshot?.scanned_at ?? null;

  return (
    <div className="home-page home-main-page">
      <section className="home-main-hero" aria-label="Main community preview">
        <div>
          <p className="eyebrow">메인</p>
          <h2>오늘 시장 뉴스에서 출발해 종목과 산업군을 확인합니다.</h2>
          <p className="page-copy">뉴스에서 출발해 관심 종목과 산업군 흐름까지 한 번에 이어 보는 메인 화면입니다.</p>
        </div>
        <div className="home-main-summary" aria-label="Public data summary">
          <div>
            <span>종목 데이터</span>
            <strong>{formatInteger(snapshot?.total_scanned ?? rows.length)}</strong>
          </div>
          <div>
            <span>업데이트</span>
            <strong>{formatDateTime(updatedAt)}</strong>
          </div>
          <div>
            <span>탐색 시작</span>
            <strong>뉴스</strong>
          </div>
        </div>
      </section>

      <section className="home-rabbit-layout" aria-label="Public main workspace">
        <aside className="home-left-windows" aria-label="Main windows">
          <a className="home-window-link is-active" href="#news-feed">
            <span>N</span>
            <strong>뉴스피드</strong>
            <small>시장 이슈 모음</small>
          </a>
          <a className="home-window-link" href="#stock-search">
            <span>S</span>
            <strong>종목검색</strong>
            <small>코드/종목명 검색</small>
          </a>
          <a className="home-window-link" href="#industry-growth">
            <span>I</span>
            <strong>산업군 흐름</strong>
            <small>1년 흐름 기준</small>
          </a>
        </aside>

        <div className="home-feed-stack">
          <section className="home-news-feed" id="news-feed" aria-label="News feed">
            <div className="home-section-title">
              <div>
                <p className="eyebrow">뉴스 모음</p>
                <h3>오늘 볼 시장 뉴스</h3>
              </div>
              <Link to="/insights">리서치 노트</Link>
            </div>
            {NEWS_ITEMS.map((item) => (
              <article className="home-news-card" key={item.title}>
                <div className="home-news-avatar" aria-hidden="true">
                  {item.ticker}
                </div>
                <div className="home-news-body">
                  <div className="home-news-meta">
                    <strong>{item.company}</strong>
                    <span>{item.time}</span>
                  </div>
                  <h4>
                    <span>{item.category}</span>
                    {item.title}
                  </h4>
                  <p>{item.summary}</p>
                  <div className="home-news-footer">
                    <span>{item.source}</span>
                    <strong>{item.score}</strong>
                  </div>
                </div>
              </article>
            ))}
          </section>

          <section className="home-search-panel" id="stock-search" aria-label="Stock search preview">
            <div className="home-section-title">
              <div>
                <p className="eyebrow">종목 검색</p>
                <h3>종목명 또는 코드로 찾기</h3>
              </div>
              <Link to="/scanner">전체 검색</Link>
            </div>
            <label className="home-search-box">
              <span>검색어</span>
              <input
                onChange={(event) => setQuery(event.target.value)}
                placeholder="예: 삼성전자, 005930, 반도체"
                type="search"
                value={query}
              />
            </label>
            <div className="home-search-results">
              {searchRows.length ? (
                searchRows.map((row) => (
                  <Link className="home-search-row" key={row.code} to={`/stocks/${row.code}`}>
                    <strong>{row.name || row.code}</strong>
                    <span>{row.code}</span>
                    <small>{`관심도 ${formatNumber(row.total_score, 1)} · 상대강도 ${formatNumber(row.rs_score, 1)}`}</small>
                  </Link>
                ))
              ) : (
                <div className="home-empty-row">검색 결과가 없습니다. 전체 검색 화면에서 더 넓게 확인하세요.</div>
              )}
            </div>
          </section>

          <section className="home-industry-panel" id="industry-growth" aria-label="Industry one year flow">
            <div className="home-section-title">
              <div>
                <p className="eyebrow">산업군 1년 흐름</p>
                <h3>1년 산업군 흐름</h3>
              </div>
              <Link to="/longterm">산업군 보기</Link>
            </div>
            <div className="home-industry-list">
              {industryPulse.length ? (
                industryPulse.map((industry) => (
                  <Link
                    className="home-industry-row"
                    key={industry.industry}
                    to={`/longterm?industry=${encodeURIComponent(industry.industry)}`}
                  >
                    <div>
                      <strong>{formatPublicCategoryLabel(industry.industry)}</strong>
                      <span>{industry.leader ? `${industry.leader.name} 포함` : "종목 정보 없음"}</span>
                    </div>
                    <div>
                      <small>{`${formatInteger(industry.count)}개 종목`}</small>
                      <strong>{formatNumber(industry.avgScore, 1)}</strong>
                    </div>
                  </Link>
                ))
              ) : (
                <div className="home-empty-row">산업군 데이터를 불러오는 중입니다.</div>
              )}
            </div>
          </section>
        </div>
      </section>

      <section className="home-boundary-strip" aria-label="탐색 흐름">
        <div>
          <span>탐색 흐름</span>
          <strong>뉴스에서 검색으로 이어지는 흐름</strong>
        </div>
        <p>뉴스 피드에서 관심 테마를 확인하고, 종목 검색과 산업군 흐름으로 바로 이어서 살펴보세요.</p>
        <Link to="/disclaimer">유의사항</Link>
      </section>
    </div>
  );
}
