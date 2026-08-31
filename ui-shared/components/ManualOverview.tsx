import type { ReactNode } from "react";
import { Panel } from "./Panel";

type ManualLink = {
  label: string;
  to: string;
};

type ManualLegacyGuide = {
  id?: string;
  label: string;
  to: string;
  summary: string;
  points: [string, string, string];
};

type ManualLinkRenderProps = {
  children: ReactNode;
  className?: string;
  to: string;
};

type ManualScreenGuide = {
  id: string;
  label: string;
  to: string;
  badge: string;
  summary: string;
  previewSrc: string;
  previewAlt: string;
  read: {
    when: string;
    first: string;
    action: string;
    next: string;
  };
  example: [string, string, string];
  questions: [string, string, string];
  nextLink: ManualLink;
};

export type { ManualLinkRenderProps, ManualScreenGuide };

export const SCREEN_GUIDES: ManualScreenGuide[] = [
  {
    id: "scan",
    label: "종목검색",
    to: "/scanner",
    badge: "1",
    summary: "후보를 먼저 줄이는 화면입니다.",
    previewSrc: "/manual-previews/scanner.png",
    previewAlt: "종목검색 화면 예시",
    read: {
      when: "오늘 볼 종목을 고를 때.",
      first: "검색어, 스캔 시각, 정렬 기준, 같은 산업군 흐름.",
      action: "상위 후보를 고르고 RS·산업군·차트 근거를 이어서 봅니다.",
      next: "기준이 궁금하면 종목검색 기준, 후보 비교는 시뮬레이션이나 RS로 갑니다.",
    },
    example: ["삼성전자 검색", "종합 정렬 확인", "차트/RS로 이동"],
    questions: ["왜 위에 있나", "기준 시각은 언제인가", "같은 산업군도 강한가"],
    nextLink: { label: "종목검색 기준", to: "/methodology" },
  },
  {
    id: "simulation",
    label: "시뮬레이션",
    to: "/simulation",
    badge: "2",
    summary: "기준을 바꾸기 전 과거 결과를 비교하는 화면입니다.",
    previewSrc: "/manual-previews/simulation.png",
    previewAlt: "시뮬레이션 화면 예시",
    read: {
      when: "점수 기준, TOP N, 기간, 손절 기준을 바꾸기 전.",
      first: "누적 수익, 최대 낙폭, 최근 구간, 거래 목록.",
      action: "기본형과 목표손절형을 바꿔 상대 차이만 봅니다.",
      next: "결과가 좋아도 RS와 종목검색에서 현재 근거를 다시 확인합니다.",
    },
    example: ["TOP N 변경", "낙폭 확인", "거래 목록 확인"],
    questions: ["낙폭을 견딜 수 있나", "최근에도 유지되나", "몇 종목까지 볼까"],
    nextLink: { label: "RS 보기", to: "/rs" },
  },
  {
    id: "rs",
    label: "선후행주",
    to: "/rs",
    badge: "3",
    summary: "업종 안에서 먼저 움직인 종목과 뒤따른 관계를 비교하는 화면입니다.",
    previewSrc: "/manual-previews/rs.png",
    previewAlt: "선후행주 화면 예시",
    read: {
      when: "같은 업종에서 반복된 선행·후행 관계를 확인할 때.",
      first: "선행 점수, 현재 강도 점수, 최대 상관 시차, 후행 관계 점수, 관계 상태.",
      action: "상단에서 선행 종목을 고르고 하단에서 시차상관, 선행 방향 차이, 3일 누적초과수익률(CAR)과 분석 이벤트 수를 봅니다.",
      next: "후행 후보 이름을 열면 종목 상세에서 같은 시차상관·CAR·상대거래량·Z점수를 차트와 함께 확인합니다.",
    },
    example: ["업종 선택", "선행 종목 확인", "후행 상태 비교"],
    questions: ["1~5일 시차가 반복됐나", "3일 누적초과수익률(CAR)이 양수였나", "관계 확인·미반응 또는 최근 반응 확인 상태인가"],
    nextLink: { label: "산업군 보기", to: "/longterm" },
  },
  {
    id: "longterm",
    label: "산업군",
    to: "/longterm",
    badge: "4",
    summary: "산업 흐름과 종목 차이를 같이 보는 화면입니다.",
    previewSrc: "/manual-previews/longterm.png",
    previewAlt: "산업군 화면 예시",
    read: {
      when: "강한 산업군, 회복 초입, 최근 둔화를 구분할 때.",
      first: "상태 필터, 12M·6M·3M, 1M·5D, 선두 비율.",
      action: "상태를 고르고 산업군을 선택한 뒤 종목 비교로 내려갑니다.",
      next: "판독 기준은 산업군 기준, 후보 압축은 종목검색으로 이어갑니다.",
    },
    example: ["상승 추세 선택", "최근 둔화 확인", "종목 비교"],
    questions: ["중장기와 단기가 같은가", "약한 종목은 무엇인가", "최근만 오른 건 아닌가"],
    nextLink: { label: "산업군 기준", to: "/methodology?view=industry" },
  },
  {
    id: "anomaly",
    label: "공매도",
    to: "/anomaly",
    badge: "5",
    summary: "대차잔고와 공매도 거래 흐름을 비교하는 화면입니다.",
    previewSrc: "/manual-previews/anomaly.png",
    previewAlt: "공매도 화면 예시",
    read: {
      when: "대차잔고 증가와 공매도 거래비중을 비교할 때.",
      first: "기준일, 수집 상태, 대차잔고 5일 변화, 공매도 거래량·비중.",
      action: "대차와 공매도 지표를 주가 5일 변화와 함께 비교합니다.",
      next: "종목검색에서 차트와 RS를 다시 봅니다.",
    },
    example: ["대차잔고 5일 증가", "공매도 거래비중 상승", "주가 5일 변화 비교"],
    questions: ["대차잔고가 빠르게 늘었나", "공매도 거래비중도 높은가", "가격 흐름과 같은 방향인가"],
    nextLink: { label: "종목검색으로", to: "/scanner" },
  },
];

export function ManualOverview({
  actions = [],
  legacyGuides = [],
  detailLinksByKey = {},
  renderLink,
}: {
  actions?: ManualLink[];
  legacyGuides?: ManualLegacyGuide[];
  detailLinksByKey?: Record<string, string>;
  renderLink: (props: ManualLinkRenderProps) => ReactNode;
}) {
  void actions;
  void legacyGuides;
  void detailLinksByKey;

  return (
    <div className="manual-overview">
      <Panel title="페이지별 사용법">
        <nav className="manual-page-index" aria-label="페이지별 사용법 목차">
          {SCREEN_GUIDES.map((guide) => (
            <a key={guide.id} href={`#${guide.id}-guide`}>
              <span>{guide.badge}</span>
              <strong>{guide.label}</strong>
            </a>
          ))}
        </nav>

        <div className="manual-guide-grid">
          {SCREEN_GUIDES.map((guide) => (
            <section key={guide.id} id={`${guide.id}-guide`} className="manual-guide-section manual-page-section">
              <figure className="manual-page-preview">
                <img src={guide.previewSrc} alt={guide.previewAlt} loading="lazy" />
                <figcaption>{guide.label} 예시 화면</figcaption>
              </figure>

              <div className="manual-guide-copy">
                <div className="filter-detail-head manual-page-head">
                  <span>{`${guide.badge}. ${guide.label}`}</span>
                  <h3>{guide.label}</h3>
                  <p>{guide.summary}</p>
                </div>

                <div className="manual-page-read">
                  <div className="filter-detail-block">
                    <strong>언제 보는지</strong>
                    <p>{guide.read.when}</p>
                  </div>
                  <div className="filter-detail-block">
                    <strong>먼저 볼 것</strong>
                    <p>{guide.read.first}</p>
                  </div>
                  <div className="filter-detail-block">
                    <strong>바로 할 일</strong>
                    <p>{guide.read.action}</p>
                  </div>
                  <div className="filter-detail-block">
                    <strong>다음 화면</strong>
                    <p>{guide.read.next}</p>
                  </div>
                </div>

                <div className="filter-detail-pairs manual-page-pairs">
                  <div>
                    <strong>예시</strong>
                    <span>{guide.example.join(" · ")}</span>
                  </div>
                  <div>
                    <strong>사용자가 궁금한 것</strong>
                    <ul>
                      {guide.questions.map((question) => (
                        <li key={question}>{question}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="manual-page-links">
                  {renderLink({
                    to: guide.to,
                    className: "manual-page-link",
                    children: `${guide.label} 열기`,
                  })}
                  {renderLink({
                    to: guide.nextLink.to,
                    className: "manual-page-link is-secondary",
                    children: guide.nextLink.label,
                  })}
                </div>
              </div>
            </section>
          ))}
        </div>
      </Panel>
    </div>
  );
}
