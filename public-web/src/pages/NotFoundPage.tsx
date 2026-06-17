import { Link } from "react-router-dom";
import { EmptyState } from "@shared/components/EmptyState";

export function NotFoundPage() {
  return (
    <div className="page-grid">
      <EmptyState title="페이지를 찾을 수 없습니다" description="주소를 다시 확인하거나 주요 화면으로 이동해 주세요." />
      <div className="home-actions">
        <Link className="primary-link-button" to="/">
          종목검색
        </Link>
        <Link className="text-link-button" to="/longterm">
          산업군
        </Link>
        <Link className="text-link-button" to="/news">
          뉴스
        </Link>
      </div>
    </div>
  );
}
