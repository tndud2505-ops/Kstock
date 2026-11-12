import { PageMeta } from "../../app/PageMeta";
import { PageTitleWithMascot } from "../../app/SignatureMascot";

export function TermsPage() {
  return (
    <article className="document-page">
      <PageMeta title="이용약관 | K Stock" description="K Stock의 이용 범위와 제한 사항을 안내합니다." />
      <PageTitleWithMascot title="이용약관" pose="terms" />
      <p>
        K Stock은 한국 주식 공개 데이터를 검색하고 비교하는 읽기 전용 서비스이며, 제공 정보는 투자 판단을 위한 참고 자료입니다. 서비스
        내용은 예고 없이 변경될 수 있고 데이터 지연, 누락, 오류가 발생할 수 있으므로 최종 판단과 이용 책임은 사용자에게 있습니다.
      </p>
    </article>
  );
}
