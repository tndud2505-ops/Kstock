import "../styles/trainGalleryPromotion.css";
import wideBanner from "../assets/promotions/train-gallery/wide.webp";
import compactBanner from "../assets/promotions/train-gallery/compact.webp";

export function TrainGalleryPromotion() {
  return (
    <aside className="train-gallery-promotion" aria-label="Train Gallery 앱 소개">
      <a
        href="https://play.google.com/store/apps/details?id=com.trainingapp.traingallery"
        target="_blank"
        rel="noopener noreferrer"
        aria-label="Train Gallery Android 앱을 Google Play에서 보기 (새 창)"
      >
        <picture>
          <source media="(max-width: 640px)" srcSet={compactBanner} width={960} height={800} />
          <img
            src={wideBanner}
            width={1440}
            height={420}
            alt="운동 영상을 브이로그로 남기는 Train Gallery와 실제 앱 화면"
            loading="lazy"
            decoding="async"
          />
        </picture>
      </a>
    </aside>
  );
}
