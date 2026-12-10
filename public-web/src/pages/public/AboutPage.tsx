import { PageMeta } from "../../app/PageMeta";
import { PageTitleWithMascot } from "../../app/SignatureMascot";

export function AboutPage() {
  return (
    <article className="document-page">
      <PageMeta
        title="소개 | K Stock"
        description="K Stock은 한국 주식 공개 데이터를 검색하고 비교하는 읽기 전용 서비스입니다."
      />
      <PageTitleWithMascot title="소개" pose="about" />
      <p>
        K Stock은 한국 주식 공개 데이터를 읽기 쉽게 정리해 보여주는 서비스입니다. 종목 검색, 차트 스냅샷, 산업군 비교 같은 정보를 제공하며,
        계좌 연결이나 주문 기능 없이 참고용 정보 열람에 집중합니다.
      </p>
      <h2>데이터 기준</h2>
      <ul>
        <li><strong>범위</strong> 현재 공개 스냅샷의 한국 주식·산업군 자료만 표시합니다.</li>
        <li><strong>갱신</strong> 종목검색은 72시간, 장기 리서치는 7일 초과 시 지연 데이터로 표시합니다.</li>
        <li><strong>결측</strong> 결측값은 추정하거나 0으로 대체하지 않고 해당 항목을 숨깁니다.</li>
        <li><strong>점수</strong> 현재 스냅샷의 비교·정렬값이며 매수·매도 판단이나 수익 확률이 아닙니다.</li>
      </ul>
    </article>
  );
}
