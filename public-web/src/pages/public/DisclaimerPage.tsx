import { PageMeta } from "../../app/PageMeta";
import { PageTitleWithMascot } from "../../app/SignatureMascot";

export function DisclaimerPage() {
  return (
    <article className="document-page">
      <PageMeta
        title="투자 유의사항 | K Stock"
        description="K Stock의 투자 유의사항, 정보 한계, 주문 기능 부재를 안내합니다."
      />
      <PageTitleWithMascot title="투자 유의사항" pose="disclaimer" />
      <p>
        K Stock의 화면과 데이터는 공개 시장 정보를 정리한 참고 자료이며 투자 권유가 아닙니다. 표시되는 점수, 순위, 차트 상태, 산업군 흐름은
        매수·매도·수익을 보장하지 않습니다.
      </p>
      <p>
        K Stock은 계좌 연결과 주문 기능을 제공하지 않습니다. 자동매매 실행, 종목 상담도 제공하지 않습니다. 데이터 지연, 누락, 오류가 있을 수
        있으므로 최종 판단과 거래 책임은 사용자에게 있습니다.
      </p>
    </article>
  );
}
