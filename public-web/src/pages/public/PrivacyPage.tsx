import { PageMeta } from "../../app/PageMeta";
import { PageTitleWithMascot } from "../../app/SignatureMascot";

export function PrivacyPage() {
  return (
    <article className="document-page">
      <PageMeta
        title="개인정보처리방침 | K Stock"
        description="K Stock에서 처리하는 개인정보를 안내합니다."
      />
      <PageTitleWithMascot title="개인정보처리방침" pose="privacy" />
      <h2>처리 정보</h2>
      <p>
        K Stock은 서비스 운영 과정에서 접속 기록, IP 주소, 브라우저·기기 정보, 쿠키와 유사 식별자, 문의 내용을 처리할 수 있습니다. 계좌 정보,
        주문 내역, 결제 정보, 주민등록번호, 비밀번호와 같은 민감한 금융 정보는 수집하지 않습니다.
      </p>
    </article>
  );
}
