import { PageMeta } from "../../app/PageMeta";

export function NewsPage() {
  return (
    <article className="document-page">
      <PageMeta
        title="시장 메모 | K Stock"
        description="K Stock의 공개 시장 메모와 데이터 해석 기준을 안내합니다."
      />
      <h1>시장 메모</h1>
      <p>
        K Stock은 공개 시장 데이터, 종목 점수, 산업군 흐름을 함께 읽기 위한 기준을 제공합니다. 뉴스성 움직임은 가격 위치, 거래량, 변동성,
        산업군 흐름과 분리해 확인합니다.
      </p>
      <p>
        단기 이슈는 종목의 방향을 보장하지 않습니다. 급등락 후보는 상세 화면에서 차트 스냅샷과 점수 구성, 데이터 기준 시각을 함께 확인하는 것이
        원칙입니다.
      </p>
    </article>
  );
}
