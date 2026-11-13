import { PageMeta } from "../../app/PageMeta";
import { PageTitleWithMascot } from "../../app/SignatureMascot";

export function SupportPage() {
  return (
    <article className="document-page">
      <PageMeta title="후원 | K Stock" description="K Stock 운영을 후원해 주세요." />
      <PageTitleWithMascot title="후원" pose="support" />
      <p>늘 적자로 운영하고 있습니다. 계속 운영할 수 있도록 후원 부탁드립니다.</p>
      <p><strong>IBK기업은행</strong><br />98000 563 001 011</p>
      <p>보내주신 후원은 서버비와 사이트 운영에 보태겠습니다. 감사합니다.</p>
    </article>
  );
}
