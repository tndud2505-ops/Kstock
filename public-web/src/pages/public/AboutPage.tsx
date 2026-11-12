import { PageMeta } from "../../app/PageMeta";
import { PageTitleWithMascot } from "../../app/SignatureMascot";

export function AboutPage() {
  return (
    <article className="document-page">
      <PageMeta
        title="소개 | K Stock"
        description="한국 주식의 종목, 차트, 산업군을 한곳에서 살펴보세요."
      />
      <PageTitleWithMascot title="소개" pose="about" />
      <p>
        K Stock은 한국 주식의 종목과 차트를 살펴보고, 산업군별 흐름을 비교할 수 있는 사이트입니다.
      </p>
    </article>
  );
}
