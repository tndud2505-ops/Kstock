import { PageMeta } from "../../app/PageMeta";
import { SignatureMascot } from "../../app/SignatureMascot";

export function ContactPage() {
  return (
    <article className="document-page">
      <PageMeta title="문의 | K Stock" description="K Stock 문의 대상과 접수 범위를 안내합니다." />
      <h1>문의</h1>
      <p>
        K Stock 문의는 사이트 접속 문제, 화면 또는 데이터 표시 오류, 개인정보 관련 요청을 대상으로 접수합니다. 종목 추천, 투자 판단,
        매수·매도 의견, 계좌 상담, 주문 지원은 제공하지 않습니다.
      </p>
      <div className="signature-mascot-contact">
        <SignatureMascot pose="contact" size={84} />
        <p>
          문의 이메일: <a href="mailto:support@allrightsoftware.com">support@allrightsoftware.com</a>
        </p>
      </div>
    </article>
  );
}
