import { useEffect, useRef, useState } from "react";
import "../styles/trainGalleryPromotion.css";
import slimBanner from "../assets/promotions/train-gallery/slim.webp";
import moaLift from "../assets/promotions/train-gallery/moa-lift.svg?raw";
import calendar from "../assets/promotions/train-gallery/calendar.webp";
import vlog from "../assets/promotions/train-gallery/vlog.webp";
import exerciseMotion from "../assets/promotions/train-gallery/exercise.mp4";
import exercisePoster from "../assets/promotions/train-gallery/exercise-poster.jpg";

export function TrainGalleryPromotion() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const manuallyPaused = useRef(false);
  const [playing, setPlaying] = useState(false);
  const [motionRun, setMotionRun] = useState(0);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || typeof IntersectionObserver === "undefined") return;
    const motion = window.matchMedia("(min-width: 861px) and (prefers-reduced-motion: no-preference)");
    let visible = false;
    const update = () => {
      if (!visible || !motion.matches || document.hidden || manuallyPaused.current) {
        video.pause();
        return;
      }
      if (video.ended) return;
      if (!video.getAttribute("src")) video.src = exerciseMotion;
      void video.play().catch(() => { /* The poster remains when playback is unavailable. */ });
    };
    const observer = new IntersectionObserver(entries => {
      visible = entries.some(entry => entry.isIntersecting && entry.intersectionRatio >= 0.5);
      update();
    }, { threshold: [0, 0.5] });
    observer.observe(video);
    motion.addEventListener("change", update);
    document.addEventListener("visibilitychange", update);
    return () => {
      observer.disconnect();
      motion.removeEventListener("change", update);
      document.removeEventListener("visibilitychange", update);
      video.pause();
    };
  }, []);

  return (
    <aside className={`train-gallery-promotion${playing ? " is-playing" : ""}`} aria-label="Train Gallery 앱 소개">
      <a
        href="https://play.google.com/store/apps/details?id=com.trainingapp.traingallery"
        target="_blank"
        rel="noopener noreferrer"
        aria-label="Train Gallery Android 앱을 Google Play에서 보기 (새 창)"
        className="train-gallery-link"
      >
        <img
          className="train-gallery-mobile-art"
          src={slimBanner}
          width={2172}
          height={724}
          alt="트레인갤러리 · 운동 달력 · 브이로그 편집"
          loading="lazy"
          decoding="async"
        />
        <div className="train-gallery-desktop-art" aria-hidden="true">
          <span key={motionRun} className="train-gallery-moa" dangerouslySetInnerHTML={{ __html: moaLift }} />
          <div className="train-gallery-copy">
            <strong>트레인갤러리</strong>
            <span>운동을 기록하고 영상으로 남겨요.</span>
            <span className="train-gallery-store">Google Play에서 보기 <span>→</span></span>
          </div>
          <figure className="train-gallery-calendar">
            <figcaption>운동 달력</figcaption>
            <div className="train-gallery-calendar-window">
              <img src={calendar} alt="" width={1080} height={2400} loading="lazy" />
            </div>
          </figure>
          <figure className="train-gallery-editor">
            <figcaption>브이로그 편집</figcaption>
            <div className="train-gallery-editor-window">
              <video ref={videoRef} muted playsInline preload="none" poster={exercisePoster} tabIndex={-1}
                onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} />
              <div className="train-gallery-timeline-window">
                <img src={vlog} alt="" width={1080} height={2400} loading="lazy" />
              </div>
            </div>
          </figure>
        </div>
      </a>
      <button type="button" className="train-gallery-motion-toggle" aria-label={playing ? "배너 동작 일시정지" : "배너 동작 재생"}
        onClick={() => {
          const video = videoRef.current;
          if (!video) return;
          if (playing) { manuallyPaused.current = true; video.pause(); return; }
          manuallyPaused.current = false;
          if (!video.getAttribute("src")) video.src = exerciseMotion;
          if (video.ended) { video.currentTime = 0; setMotionRun(run => run + 1); }
          void video.play().catch(() => {});
        }}>{playing ? "Ⅱ" : "▶"}</button>
    </aside>
  );
}
