import { PageMeta } from "../../app/PageMeta";

export function AboutPage() {
  return (
    <article className="document-page">
      <PageMeta
        title="소개 | K Stock"
        description="K Stock은 한국 주식 공개 데이터를 검색하고 비교하는 읽기 전용 서비스입니다."
      />
      <h1>소개</h1>
      <p>
        K Stock은 한국 주식 공개 데이터를 읽기 쉽게 정리해 보여주는 서비스입니다. 종목 검색, 차트 스냅샷, 산업군 비교 같은 정보를 제공하며,
        계좌 연결이나 주문 기능 없이 참고용 정보 열람에 집중합니다.
      </p>
    </article>
  );
}
