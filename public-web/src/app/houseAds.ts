import trainMascot from "../assets/promotions/train-gallery/moa-poster.png";
import trainCalendar from "../assets/promotions/train-gallery/calendar.webp";
import trainExercise from "../assets/promotions/train-gallery/exercise-poster.jpg";
import trainTimeline from "../assets/promotions/train-gallery/vlog.webp";
import wooriDiary from "../assets/promotions/woori-journey/diary-ui-v3.png";
import wooriMap from "../assets/promotions/woori-journey/map-ui-v3.png";
import usedMascot from "../assets/promotions/used-pick/picky.webp";
import usedWeb from "../assets/promotions/used-pick/web.png";
import moriIcon from "../assets/promotions/mori-cam/icon.webp";
import moriCamera from "../assets/promotions/mori-cam/film-camera.webp";
import moriFourCuts from "../assets/promotions/mori-cam/four-cuts.webp";
import mirrorIcon from "../assets/promotions/mirror/mirror-icon.png";
import mirrorWeb from "../assets/promotions/mirror/mirror-web.webp";
import mirrorBrows from "../assets/promotions/mirror/mirror-brows-screen.webp";
import mirrorEyes from "../assets/promotions/mirror/mirror-eyes-screen.webp";

type HouseCrop = { x: number; y: number; width: number };

export type HouseShot = {
  label: string;
  src: string;
  width: number;
  height: number;
  // Left/top/width of the visible part, in source pixels. No crop shows the whole frame.
  crop?: HouseCrop | null;
  fit?: "contain";
  railSrc?: string;
  rail?: { crop?: HouseCrop | null; fit?: "contain" };
  credit?: string;
  example?: boolean;
  // Train Gallery shows its editor timeline strip under the video frame.
  timeline?: string;
};

export type HouseLink = { url: string; cta: string; shortCta: string; label: string };

export type HouseProduct = {
  id: string;
  name: string;
  accent: string;
  message: string;
  shortMessage: string;
  art?: string;
  icon?: boolean;
  sceneMode?: boolean;
  app?: HouseLink;
  web?: HouseLink;
  shots: readonly HouseShot[];
};

const PLAY_LABEL = "Android 앱을 Google Play에서 보기";

// Launched products promoted on K Stock, in rotation order. K Stock itself is not listed.
// The approved launch catalog excludes products still under review. Creative sources follow
// promotion-assets/2026-11-14; destinations follow the approved product-specific link rules.
export const HOUSE_PRODUCTS: readonly HouseProduct[] = [
  {
    id: "train-gallery",
    name: "트레인갤러리",
    accent: "#285e4c",
    message: "운동을 기록하고 영상으로 남겨요.",
    shortMessage: "운동 기록을 영상으로 남겨요.",
    art: trainMascot,
    app: {
      url: "https://play.google.com/store/apps/details?id=com.trainingapp.traingallery",
      cta: "Google Play에서 보기", shortCta: "앱 보기", label: PLAY_LABEL,
    },
    shots: [
      { label: "운동 달력", src: trainCalendar, width: 1080, height: 2400, crop: { x: 0, y: 384, width: 1080 } },
      { label: "브이로그 편집", src: trainExercise, width: 1280, height: 720, timeline: trainTimeline },
    ],
  },
  {
    id: "woori-journey",
    name: "우리여정",
    accent: "#214f46",
    message: "사진과 글로 우리의 하루를 남겨요.",
    shortMessage: "함께한 하루를 사진과 글로.",
    sceneMode: true,
    app: {
      url: "https://play.google.com/store/apps/details?id=app.dulharu.couple",
      cta: "Google Play에서 보기", shortCta: "앱 보기", label: PLAY_LABEL,
    },
    shots: [
      { label: "사진 일기", src: wooriDiary, width: 390, height: 844, crop: { x: 0, y: 115, width: 390 }, rail: { crop: null, fit: "contain" } },
      { label: "추억 지도", src: wooriMap, width: 1080, height: 2340, crop: { x: 0, y: 700, width: 1080 }, credit: "Photon · © OpenStreetMap" },
    ],
  },
  {
    id: "used-pick",
    name: "USED PICK",
    accent: "#bd4a25",
    message: "중고 PC 부품 매물과 시세를 비교해요.",
    shortMessage: "중고 PC 부품, 한곳에서 비교.",
    art: usedMascot,
    web: {
      url: "https://www.used-pick.com/?source=web",
      cta: "웹에서 비교하기", shortCta: "비교하기", label: "웹에서 비교하기",
    },
    shots: [
      { label: "PC 부품 검색", src: usedWeb, width: 1265, height: 712, crop: { x: 245, y: 195, width: 1010 } },
    ],
  },
  {
    id: "mori-cam",
    name: "모리캠",
    accent: "#35503f",
    message: "컬러 필름으로 찍는 네컷 사진.",
    shortMessage: "컬러 필름 네컷 사진.",
    art: moriIcon,
    icon: true,
    app: {
      url: "https://play.google.com/store/apps/details?id=com.moricam.app",
      cta: "Google Play에서 보기", shortCta: "앱 보기", label: PLAY_LABEL,
    },
    shots: [
      { label: "아날로그 필름", src: moriCamera, width: 1080, height: 1800, crop: { x: 42, y: 60, width: 996 } },
      { label: "인생네컷", src: moriFourCuts, width: 1080, height: 1800, fit: "contain" },
    ],
  },
  {
    id: "mirror-focus",
    name: "화장거울",
    accent: "#70538b",
    message: "눈썹 모양을 비교하고 양쪽 눈을 자세히 봐요.",
    shortMessage: "눈썹 비교 · 양쪽 눈 자세히",
    art: mirrorIcon,
    icon: true,
    app: {
      url: "https://play.google.com/store/apps/details?id=kr.suyong.mirrorfocus&hl=ko&gl=KR",
      cta: "Google Play에서 보기", shortCta: "앱 보기", label: PLAY_LABEL,
    },
    shots: [
      { label: "눈썹 모양 비교", src: mirrorBrows, width: 540, height: 1080, fit: "contain", railSrc: mirrorWeb },
      { label: "양쪽 눈 자세히 보기", src: mirrorEyes, width: 540, height: 1080, fit: "contain" },
    ],
  },
];

export function destinationFor(product: HouseProduct): HouseLink | null {
  return product.app ?? product.web ?? null;
}

// Phones and tablets keep the compact banners; desktops with room get the side rail.
export function isPhoneOrTablet(): boolean {
  if (typeof navigator === "undefined") return false;
  const browser = navigator as Navigator & { userAgentData?: { mobile: boolean } };
  return /Android|iPhone|iPad|iPod|Mobile|Tablet|Silk/i.test(browser.userAgent)
    || (browser.platform === "MacIntel" && browser.maxTouchPoints > 1)
    || browser.userAgentData?.mobile === true;
}
