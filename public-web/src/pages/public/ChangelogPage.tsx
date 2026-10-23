import { PageMeta } from "../../app/PageMeta";

// Newest release first; describe each visible change in one short sentence.
const releases = [
  {
    date: "2026-10-23",
    changes: [
      "이평선 가격과 종가 대비 비율을 묶어 차트 표시 개선",
      "검색에 선택한 지표의 실제 값·충족 날짜 표시와 값 정렬 추가",
      "이전 형식의 RSI 검색 링크 호환 개선",
    ],
  },
  {
    date: "2026-10-22",
    changes: ["차트 상단에서 선택한 모든 지표를 켜고 끄며 RSI·MACD·밴드 폭을 각각 아래에 표시"],
  },
  {
    date: "2026-10-21",
    changes: [
      "보조 지표 오른쪽 수치가 마우스와 클릭한 날짜를 따라 표시",
      "여러 산업군·세부 업종을 함께 선택해 검색",
      "검색 산업군을 장기 화면과 통일하고 세부 업종은 펼쳐 보기",
      "검색 조건 설명을 설정 옆 도움말로 간소화",
      "RSI(14) 조건으로 종목 검색",
      "상세 차트에 날짜별 RSI 수치 추가",
      "RSI 조건 충족일로 차트 이동",
      "차트 모양의 상태·기준 가격 표시",
      "차트 모양의 점수 반영 여부 표시",
    ],
  },
];

export function ChangelogPage() {
  return (
    <article className="document-page changelog-page">
      <PageMeta title="패치 내역 | K Stock" description="K Stock에 추가되거나 개선된 기능을 날짜별로 확인하세요." />
      <h1>패치 내역</h1>
      {releases.map((release) => (
        <section key={release.date} aria-labelledby={`release-${release.date}`}>
          <h2 id={`release-${release.date}`}>
            <time dateTime={release.date}>{release.date.replace(/-/g, ".")}</time>
          </h2>
          <ul>
            {release.changes.map((change) => <li key={change}>{change}</li>)}
          </ul>
        </section>
      ))}
    </article>
  );
}
