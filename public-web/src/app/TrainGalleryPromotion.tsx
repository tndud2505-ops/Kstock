import { useEffect, useRef, useState } from "react";
import "../styles/trainGalleryPromotion.css";
import slimBanner from "../assets/promotions/train-gallery/slim.webp";
import moaMotion from "../assets/promotions/train-gallery/moa-lift.mp4";
import moaPoster from "../assets/promotions/train-gallery/moa-poster.png";
import calendar from "../assets/promotions/train-gallery/calendar.webp";
import vlog from "../assets/promotions/train-gallery/vlog.webp";
import exerciseMotion from "../assets/promotions/train-gallery/exercise.mp4";
import exercisePoster from "../assets/promotions/train-gallery/exercise-poster.jpg";

function pauseMotion(mascot: HTMLVideoElement, exercise: HTMLVideoElement | null) {
  mascot.pause();
  exercise?.pause();
}

function playMotion(mascot: HTMLVideoElement, exercise: HTMLVideoElement | null) {
  if (!mascot.getAttribute("src")) mascot.src = moaMotion;
  if (exercise && !exercise.getAttribute("src")) exercise.src = exerciseMotion;
  if (mascot.ended) {
    mascot.currentTime = 0;
    if (exercise) exercise.currentTime = 0;
  }
  void mascot.play().then(() => {
    if (!mascot.paused) void exercise?.play().catch(() => {});
  }).catch(() => exercise?.pause());
}

export function TrainGalleryPromotion() {
  const mascotRef = useRef<HTMLVideoElement>(null);
  const exerciseRef = useRef<HTMLVideoElement>(null);
  const manuallyPaused = useRef(false);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    const video = mascotRef.current;
    const exercise = exerciseRef.current;
    if (!video || typeof IntersectionObserver === "undefined") return;
    const motion = window.matchMedia("(min-width: 861px) and (prefers-reduced-motion: no-preference)");
    let visible = false;
    const update = () => {
      if (!visible || !motion.matches || document.hidden || manuallyPaused.current) {
        pauseMotion(video, exercise);
        return;
      }
      if (video.ended) return;
      playMotion(video, exercise);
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
      pauseMotion(video, exercise);
    };
  }, []);

  return (
    <aside className="train-gallery-promotion" aria-label="Train Gallery 앱 소개">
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
          <video ref={mascotRef} className="train-gallery-moa" muted playsInline preload="none" poster={moaPoster} tabIndex={-1}
            onPlay={() => setPlaying(true)} onPause={() => { setPlaying(false); exerciseRef.current?.pause(); }}
            onEnded={() => { setPlaying(false); exerciseRef.current?.pause(); }} />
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
              <video ref={exerciseRef} muted playsInline preload="none" poster={exercisePoster} tabIndex={-1} />
              <div className="train-gallery-timeline-window">
                <img src={vlog} alt="" width={1080} height={2400} loading="lazy" />
              </div>
            </div>
          </figure>
        </div>
      </a>
      <button type="button" className="train-gallery-motion-toggle" aria-label={playing ? "배너 동작 일시정지" : "배너 동작 재생"}
        onClick={() => {
          const video = mascotRef.current;
          if (!video) return;
          if (playing) { manuallyPaused.current = true; pauseMotion(video, exerciseRef.current); return; }
          manuallyPaused.current = false;
          playMotion(video, exerciseRef.current);
        }}>{playing ? "Ⅱ" : "▶"}</button>
    </aside>
  );
}
