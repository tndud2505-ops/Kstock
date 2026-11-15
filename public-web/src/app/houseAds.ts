import trainMascot from "../assets/promotions/train-gallery/moa-poster.png";
import trainCalendar from "../assets/promotions/train-gallery/calendar.webp";
import trainExercise from "../assets/promotions/train-gallery/exercise-poster.jpg";
import trainTimeline from "../assets/promotions/train-gallery/vlog.webp";
import wooriDiary from "../assets/promotions/woori-journey/diary-ui-v3.png";
import wooriMap from "../assets/promotions/woori-journey/map-ui-v3.png";
import usedMascot from "../assets/promotions/used-pick/picky.webp";
import usedWeb from "../assets/promotions/used-pick/web.png";
import usedAndroid from "../assets/promotions/used-pick/android.webp";
import jiraSpace from "../assets/promotions/jira-obsidian/issue-space-v3.svg";
import jiraSpaceRail from "../assets/promotions/jira-obsidian/issue-space-rail-v3.svg";
import jiraMap from "../assets/promotions/jira-obsidian/map.png";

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
    app: {
      url: "https://play.google.com/store/apps/details?id=com.usedpick.app",
      cta: "Google Play에서 보기", shortCta: "앱 보기", label: PLAY_LABEL,
    },
    web: {
      url: "https://used-pick.com/",
      cta: "웹에서 비교하기", shortCta: "비교하기", label: "웹에서 비교하기",
    },
    shots: [
      { label: "PC 부품 검색", src: usedWeb, width: 1265, height: 712, crop: { x: 245, y: 195, width: 1010 } },
      { label: "모바일 매물 비교", src: usedAndroid, width: 1080, height: 1920, crop: { x: 58, y: 898, width: 968 } },
    ],
  },
  {
    id: "jira-obsidian",
    name: "Jira Obsidian",
    accent: "#334c60",
    message: "이슈의 계층과 연결을 한눈에 살펴봐요.",
    shortMessage: "Jira 업무의 계층과 연결을 한눈에.",
    sceneMode: true,
    web: {
      url: "https://marketplace.atlassian.com/apps/1923219004/obsidian-context-map-for-jira",
      cta: "Marketplace에서 보기", shortCta: "앱 보기", label: "Atlassian Marketplace 페이지 열기",
    },
    shots: [
      { label: "이슈 연결 예시", src: jiraSpace, width: 840, height: 280, railSrc: jiraSpaceRail, fit: "contain", example: true },
      { label: "관계 맵", src: jiraMap, width: 1536, height: 711, crop: { x: 371, y: 62, width: 1165 } },
    ],
  },
];

// Train Gallery and Woori Journey always use Google Play. USED PICK's variant is
// selected when it enters a slot; Jira Obsidian keeps its Marketplace destination.
export function destinationFor(product: HouseProduct, usedPickApp: boolean): HouseLink | null {
  if (product.id === "used-pick") return (usedPickApp ? product.app : product.web) ?? null;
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
