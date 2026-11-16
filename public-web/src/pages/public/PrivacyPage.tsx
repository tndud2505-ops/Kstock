import { PageMeta } from "../../app/PageMeta";
import { PageTitleWithMascot } from "../../app/SignatureMascot";

export function PrivacyPage() {
  return (
    <article className="document-page">
      <PageMeta
        title="개인정보처리방침 | K Stock"
        description="K Stock의 개인정보 처리, 쿠키, 광고 쿠키 기준을 안내합니다."
      />
      <PageTitleWithMascot title="개인정보처리방침" pose="privacy" />
      <h2>처리 정보</h2>
      <p>
        K Stock은 서비스 운영 과정에서 접속 기록, IP 주소, 브라우저·기기 정보, 쿠키와 유사 식별자, 문의 내용을 처리할 수 있습니다. 계좌 정보,
        주문 내역, 결제 정보, 주민등록번호, 비밀번호와 같은 민감한 금융 정보는 수집하지 않습니다.
      </p>
      <h2>광고와 쿠키</h2>
      <p>
        제3자 광고 사업자인 카카오 AdFit은 광고 제공, 노출 빈도 관리, 성과 측정, 부정 사용 방지, 개인 맞춤 광고를 위해 쿠키, IP 주소,
        브라우저·기기 식별자를 사용할 수 있습니다. 개인 맞춤 여부는 이용자의 설정과 적용되는 동의 기준에 따라 달라집니다.
      </p>
      <p>
        <a href="https://info.ds.kakao.com/optout.do?lang=ko" target="_blank" rel="noreferrer">카카오 맞춤형 광고 안내</a>에서 개인 맞춤 광고를 관리하거나 해제할 수
        있습니다. 해제 후에도 현재 페이지 내용이나 대략적인 위치 같은 문맥을 기준으로 광고가 표시될 수 있습니다.
      </p>
    </article>
  );
}
