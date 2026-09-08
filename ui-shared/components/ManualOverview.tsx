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
      action: "상위 후보를 고르고 선행·후행·산업군·차트 근거를 이어서 봅니다.",
      next: "기준이 궁금하면 종목검색 기준을 보고, 관계 비교는 선행·후행으로 갑니다.",
    },
    example: ["삼성전자 검색", "종합 정렬 확인", "차트/선행·후행으로 이동"],
    questions: ["왜 위에 있나", "기준 시각은 언제인가", "같은 산업군도 강한가"],
    nextLink: { label: "종목검색 기준", to: "/methodology" },
  },
  {
    id: "rs",
    label: "선행·후행",
    to: "/rs",
    badge: "2",
    summary: "업종 안에서 선행 기준주와 후행 비교주를 비교합니다.",
    previewSrc: "/manual-previews/rs.png",
    previewAlt: "선행·후행 화면 예시",
    read: {
      when: "같은 업종에서 누가 앞서고 누가 따라붙는지 볼 때.",
      first: "종목, 업종, 선행주, 시차, 현재 단계, 관계점수.",
      action: "관계점수와 반응 단계를 확인하고 현재 차트는 종목검색에서 따로 봅니다.",
      next: "업종 배경은 산업군, 개별 종목은 종목검색으로 이어갑니다.",
    },
    example: ["업종 선택", "선행 기준주 확인", "후행 비교주 확인"],
    questions: ["리더만 강한가", "격차가 줄고 있나", "같은 방향인가"],
    nextLink: { label: "산업군 보기", to: "/longterm" },
  },
  {
    id: "longterm",
    label: "산업군",
    to: "/longterm",
    badge: "3",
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
      next: "종목검색에서 차트와 선행·후행을 다시 봅니다.",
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
