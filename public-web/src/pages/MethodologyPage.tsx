import { Link } from "react-router-dom";

const METHOD_STEPS = [
  {
    title: "뉴스에서 시작",
    copy: "메인 화면에서 오늘 많이 보이는 이슈와 테마를 먼저 훑습니다. 관심 있는 단어가 생기면 바로 종목검색으로 이어갑니다.",
  },
  {
    title: "종목을 찾기",
    copy: "종목명, 코드, 분류, 패턴을 검색하면 관련 종목과 점수, 상대강도, 현재 상태가 함께 나옵니다.",
  },
  {
    title: "상세에서 비교",
    copy: "종목 상세에서는 차트, 같은 분류 종목, 평균 대비 위치를 봅니다. 한 종목만 보지 않고 주변 종목과 같이 비교합니다.",
  },
  {
    title: "산업군으로 확장",
    copy: "개별 종목이 마음에 들면 산업군 흐름에서 1년 기준의 큰 흐름과 연결된 테마를 확인합니다.",
  },
];

const FIELD_GUIDE = [
  {
    label: "점수",
    copy: "검색 결과를 빠르게 정렬하기 위한 종합 숫자입니다. 높을수록 먼저 살펴볼 만한 행으로 올라옵니다.",
  },
  {
    label: "상대강도",
    copy: "같은 기간 시장 안에서 얼마나 버티거나 강하게 움직였는지를 보는 보조 지표입니다.",
  },
  {
    label: "패턴",
    copy: "돌파 대기, 눌림, 약세 혼합처럼 현재 가격 구조를 짧은 이름으로 묶은 값입니다.",
  },
  {
    label: "20일선",
    copy: "최근 가격이 단기 추세선과 얼마나 가까운지 보는 값입니다. 너무 멀면 과열 또는 이탈 가능성을 같이 봅니다.",
  },
  {
    label: "분류",
    copy: "반도체, 유틸리티, 유통처럼 비슷한 종목끼리 묶은 기준입니다. 상세 화면의 같은 분류 비교에 쓰입니다.",
  },
  {
    label: "산업군 흐름",
    copy: "장기 화면에서 1년 기준으로 어떤 산업군과 테마가 자주 잡히는지 보는 영역입니다.",
  },
];

export function MethodologyPage() {
  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">사용법</p>
          <h2>뉴스에서 종목, 종목에서 산업군으로 이어서 봅니다.</h2>
          <p className="page-copy">KIWOM 시장탐색은 많은 종목을 한 번에 보려는 사람을 위해 검색, 점수, 비교, 산업군 흐름을 한 화면 흐름으로 정리합니다.</p>
        </div>
        <div className="trust-note">
          <strong>처음 오면 이렇게 보세요</strong>
          <span>메인 뉴스 → 종목검색 → 종목 상세 → 산업군 흐름 순서가 가장 쉽습니다.</span>
        </div>
      </section>

      <section className="process-strip" aria-label="사용 순서">
        {METHOD_STEPS.map((step, index) => (
          <article key={step.title} className="process-step">
            <span>{String(index + 1).padStart(2, "0")}</span>
            <h3>{step.title}</h3>
            <p>{step.copy}</p>
          </article>
        ))}
      </section>

      <section className="page-split-grid">
        <section className="info-band">
          <p className="eyebrow">종목검색</p>
          <h3>검색창에 종목명, 코드, 분류를 넣습니다.</h3>
          <p>예를 들어 `073110`, `엘엠에스`, `반도체 장비`처럼 입력하면 관련 행이 좁혀지고, 바로 상세 화면으로 들어갈 수 있습니다.</p>
          <Link className="secondary-link-button inline-action" to="/scanner">
            종목검색 열기
          </Link>
        </section>
        <section className="info-band">
          <p className="eyebrow">산업군</p>
          <h3>한 종목이 아니라 묶음의 흐름을 봅니다.</h3>
          <p>개별 종목만 강한지, 같은 산업군 안에서 여러 종목이 같이 움직이는지 확인하면 화면을 더 쉽게 해석할 수 있습니다.</p>
          <Link className="secondary-link-button inline-action" to="/longterm">
            산업군 보기
          </Link>
        </section>
      </section>

      <section className="info-band guide-field-section">
        <p className="eyebrow">용어 정리</p>
        <h3>화면에서 자주 보이는 말</h3>
        <div className="guide-field-grid">
          {FIELD_GUIDE.map((item) => (
            <article key={item.label} className="guide-field-item">
              <strong>{item.label}</strong>
              <p>{item.copy}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="info-band guide-flow-end">
        <div>
          <p className="eyebrow">다음 행동</p>
          <h3>관심 종목 하나를 열고 같은 분류와 차트를 같이 보세요.</h3>
          <p>검색 결과의 첫 행만 보는 것보다 상세 화면의 분류 비교와 산업군 흐름까지 보는 쪽이 훨씬 이해하기 쉽습니다.</p>
        </div>
        <div className="guide-action-row">
          <Link className="primary-link-button" to="/scanner">
            검색 시작
          </Link>
          <Link className="secondary-link-button" to="/insights">
            리서치 노트
          </Link>
        </div>
      </section>
    </div>
  );
}
