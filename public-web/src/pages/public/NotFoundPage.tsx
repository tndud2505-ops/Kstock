import { Link } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { SignatureMascot } from "../../app/SignatureMascot";

export function NotFoundPage() {
  return (
    <div className="page-grid">
      <PageMeta
        title="페이지를 찾을 수 없습니다 | K Stock"
        description="K Stock에서 요청한 페이지를 찾을 수 없습니다."
        robots="noindex,nofollow"
      />
      <article className="document-page">
        <SignatureMascot pose="lost" size={104} className="signature-mascot-lost" />
        <h1>페이지를 찾을 수 없습니다</h1>
        <p>주소를 다시 확인하거나 주요 화면으로 이동해 주세요.</p>
      </article>
      <div className="home-actions">
        <Link className="primary-link-button" to="/">
          종목검색
        </Link>
        <Link className="text-link-button" to="/longterm">
          산업군
        </Link>
      </div>
    </div>
  );
}
