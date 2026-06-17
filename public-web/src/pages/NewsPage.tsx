import { Link } from "react-router-dom";
import { PageMeta } from "../app/PageMeta";
import { EmptyState } from "@shared/components/EmptyState";
import { Panel } from "@shared/components/Panel";

export function NewsPage() {
  return (
    <div className="page-grid">
      <PageMeta
        title="뉴스 | K Stock"
        description="K Stock의 뉴스 화면은 공개 시장 맥락과 종목 리서치 연결을 위한 준비 페이지입니다."
      />
      <EmptyState title="시장 뉴스 화면은 준비 중입니다" description="지금은 종목검색과 산업군 자료를 먼저 볼 수 있습니다." />
      <Panel title="지금 볼 수 있는 자료" subtitle="뉴스 연결 전에는 공개 스냅샷과 산업군 자료를 먼저 확인할 수 있습니다.">
        <div className="trust-list">
          <div>
            <strong>종목검색</strong>
            <span>종목명, 코드, 산업군, 차트 유형, 변동성 필터로 후보를 좁힙니다.</span>
          </div>
          <div>
            <strong>산업군</strong>
            <span>장기 흐름과 대표 종목을 비교합니다.</span>
          </div>
          <div>
            <strong>향후 연결 예정</strong>
            <span>공개 출처 기반 시장 맥락을 붙이되, 투자 조언 형태로 제공하지는 않습니다.</span>
          </div>
        </div>
      </Panel>
      <div className="home-actions">
        <Link className="primary-link-button" to="/">
          종목검색으로 이동
        </Link>
        <Link className="text-link-button" to="/longterm">
          산업군 보기
        </Link>
      </div>
    </div>
  );
}
