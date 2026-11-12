import "../styles/trainGalleryPromotion.css";
import slimBanner from "../assets/promotions/train-gallery/slim.webp";

export function TrainGalleryPromotion() {
  return (
    <aside className="train-gallery-promotion" aria-label="Train Gallery 앱 소개">
      <a
        href="https://play.google.com/store/apps/details?id=com.trainingapp.traingallery"
        target="_blank"
        rel="noopener noreferrer"
        aria-label="Train Gallery Android 앱을 Google Play에서 보기 (새 창)"
      >
        <img
          src={slimBanner}
          width={2172}
          height={724}
          alt="트레인갤러리 · 운동 달력 · 브이로그 편집"
          loading="lazy"
          decoding="async"
        />
      </a>
    </aside>
  );
}
