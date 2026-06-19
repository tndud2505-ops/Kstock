import { PageMeta } from "../../app/PageMeta";

export function PrivacyPage() {
  return (
    <article className="document-page">
      <PageMeta
        title="개인정보처리방침 | K Stock"
        description="K Stock의 개인정보 처리, 쿠키, 광고 쿠키 기준을 안내합니다."
      />
      <h1>개인정보처리방침</h1>
      <p>
        K Stock은 서비스 운영에 필요한 접속 기록, 브라우저 정보, 문의 내용 등 최소한의 정보만 처리할 수 있으며, 계좌 정보, 주문 내역,
        결제 정보, 주민등록번호, 비밀번호와 같은 민감한 금융 정보는 수집하지 않습니다. 쿠키는 보안, 통계, 서비스 운영, 광고 제공을 위해
        사용될 수 있습니다.
      </p>
    </article>
  );
}
