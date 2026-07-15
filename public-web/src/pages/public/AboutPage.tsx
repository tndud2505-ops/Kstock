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
      <h2>데이터 기준</h2>
      <ul>
        <li><strong>범위</strong> 공개 스냅샷에 포함된 한국 주식 종목과 산업군 자료를 표시합니다.</li>
        <li><strong>갱신</strong> 종목검색은 72시간, 장기 리서치는 7일을 넘으면 지연 데이터로 표시합니다.</li>
        <li><strong>결측</strong> 없는 값은 추정하거나 0으로 바꾸지 않고 해당 항목을 숨깁니다.</li>
        <li><strong>점수</strong> 현재 스냅샷 안의 비교·정렬값이며 매수·매도 판단이나 수익 확률이 아닙니다.</li>
      </ul>
    </article>
  );
}
