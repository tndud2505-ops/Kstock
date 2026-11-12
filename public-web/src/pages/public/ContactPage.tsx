import { PageMeta } from "../../app/PageMeta";
import { SignatureMascot } from "../../app/SignatureMascot";

export function ContactPage() {
  return (
    <article className="document-page">
      <PageMeta title="문의 | K Stock" description="기능 추가 요청은 언제든 환영합니다. 의견이나 불편한 점을 이메일로 보내주세요." />
      <h1>문의</h1>
      <p>
        기능 추가 요청은 언제든 환영합니다. 필요한 기능이나 사용 중 불편한 점이 있다면 편하게 보내주세요.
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
