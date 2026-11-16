import { useEffect, useRef } from "react";
import "../styles/trainGalleryPromotion.css";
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

// Wide (960x140) Train Gallery slide of the own-product rotation: the original banner with its
// short muted motion, kept as the reference design. HouseAdBanner owns placement and rotation.
export function TrainGalleryWide({ href, label, running, paused }: {
  href: string; label: string; running: boolean; paused: boolean;
}) {
  const mascotRef = useRef<HTMLVideoElement>(null);
  const exerciseRef = useRef<HTMLVideoElement>(null);
  const wasPausedRef = useRef(paused);

  useEffect(() => {
    const video = mascotRef.current;
    const exercise = exerciseRef.current;
    if (!video) return;
    const resumed = wasPausedRef.current && !paused;
    wasPausedRef.current = paused;
    if (resumed && video.ended) {
      video.currentTime = 0;
      if (exercise) exercise.currentTime = 0;
    }
    if (!running || video.ended) {
      pauseMotion(video, exercise);
      return;
    }
    if (!video.getAttribute("src")) video.src = moaMotion;
    if (exercise && !exercise.getAttribute("src")) exercise.src = exerciseMotion;
    let active = true;
    void video.play().then(() => {
      // A pending play promise may settle after hover, blur or unmount. Only the current
      // running effect may start the second video; stale promises cannot restart it.
      if (active && !video.paused) void exercise?.play().catch(() => {});
    }).catch(() => { if (active) exercise?.pause(); });
    return () => {
      active = false;
      pauseMotion(video, exercise);
    };
  }, [running, paused]);

  return (
    <>
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        aria-label={label}
        className="train-gallery-link"
      >
        <div className="train-gallery-desktop-art" aria-hidden="true">
          <video ref={mascotRef} className="train-gallery-moa" muted playsInline preload="none" poster={moaPoster} tabIndex={-1}
            onPause={() => { if (mascotRef.current?.paused) exerciseRef.current?.pause(); }}
            onEnded={() => exerciseRef.current?.pause()} />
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
    </>
  );
}
