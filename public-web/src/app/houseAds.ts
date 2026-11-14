import trainMascot from "../assets/promotions/train-gallery/moa-poster.png";
import trainCalendar from "../assets/promotions/train-gallery/calendar.webp";
import trainExercise from "../assets/promotions/train-gallery/exercise-poster.jpg";
import trainTimeline from "../assets/promotions/train-gallery/vlog.webp";
import wooriIcon from "../assets/promotions/woori-journey/icon.svg";
import wooriFeature from "../assets/promotions/woori-journey/feature.webp";
import usedMascot from "../assets/promotions/used-pick/picky.webp";
import usedWeb from "../assets/promotions/used-pick/web.png";
import usedAndroid from "../assets/promotions/used-pick/android.webp";
import vmcuIcon from "../assets/promotions/virtual-mcu/icon.svg";
import vmcuCircuit from "../assets/promotions/virtual-mcu/circuit.png";
import jiraIcon from "../assets/promotions/jira-obsidian/icon.png";
import jiraMap from "../assets/promotions/jira-obsidian/map.png";

export type HouseShot = {
  label: string;
  src: string;
  width: number;
  height: number;
  // Left/top/width of the visible part, in source pixels. No crop shows the whole frame.
  crop?: { x: number; y: number; width: number };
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
  art: string;
  icon?: boolean;
  app?: HouseLink;
  web?: HouseLink;
  shots: readonly HouseShot[];
};

const PLAY_LABEL = "Android 앱을 Google Play에서 보기";
const SITE_LABEL = "웹사이트 열기";

// Launched products promoted on K Stock, in rotation order. K Stock itself is not listed.
// Copy, destinations and crops follow promotion-assets/2026-11-14/manifest.json; a product with
// both an app and a web service uses the destination that fits the visitor's device.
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
    art: wooriIcon,
    icon: true,
    app: {
      url: "https://play.google.com/store/apps/details?id=app.dulharu.couple",
      cta: "Google Play에서 보기", shortCta: "앱 보기", label: PLAY_LABEL,
    },
    web: {
      url: "https://dulharu-dev.tndud2503.workers.dev/about?lang=ko-KR",
      cta: "웹에서 만나보기", shortCta: "시작하기", label: SITE_LABEL,
    },
    shots: [
      { label: "사진 일기", src: wooriFeature, width: 1024, height: 500, crop: { x: 583, y: 145, width: 164 } },
      { label: "추억 지도", src: wooriFeature, width: 1024, height: 500, crop: { x: 791, y: 200, width: 164 } },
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
      cta: "웹에서 비교하기", shortCta: "비교하기", label: SITE_LABEL,
    },
    shots: [
      { label: "PC 부품 검색", src: usedWeb, width: 1265, height: 712, crop: { x: 245, y: 195, width: 1010 } },
      { label: "모바일 매물 비교", src: usedAndroid, width: 1080, height: 1920, crop: { x: 58, y: 898, width: 968 } },
    ],
  },
  {
    id: "virtual-mcu",
    name: "Virtual MCU",
    accent: "#346457",
    message: "코드와 회로로 모터 제어를 실습해요.",
    shortMessage: "브라우저에서 모터 제어 실습.",
    art: vmcuIcon,
    icon: true,
    web: {
      url: "https://virtual-mcu-training-env.pages.dev/",
      cta: "실습 시작하기", shortCta: "실습하기", label: SITE_LABEL,
    },
    shots: [
      { label: "MCU·모터 제어", src: vmcuCircuit, width: 1265, height: 712, crop: { x: 47, y: 120, width: 824 } },
      { label: "핀·입출력 관찰", src: vmcuCircuit, width: 1265, height: 712, crop: { x: 888, y: 93, width: 321 } },
    ],
  },
  {
    id: "jira-obsidian",
    name: "Jira Obsidian",
    accent: "#334c60",
    message: "이슈의 계층과 연결을 한눈에 살펴봐요.",
    shortMessage: "Jira 업무의 계층과 연결을 한눈에.",
    art: jiraIcon,
    icon: true,
    web: {
      url: "https://marketplace.atlassian.com/apps/1923219004/obsidian-context-map-for-jira",
      cta: "Marketplace에서 보기", shortCta: "앱 보기", label: "Atlassian Marketplace 페이지 열기",
    },
    shots: [
      { label: "이슈 계층", src: jiraMap, width: 1536, height: 711, crop: { x: 0, y: 62, width: 371 } },
      { label: "관계 맵", src: jiraMap, width: 1536, height: 711, crop: { x: 371, y: 62, width: 1165 } },
    ],
  },
];

// Android opens the official Play listing; everything else opens the product's web service,
// and an app-only product (Train Gallery) always opens its Play listing.
export function destinationFor(product: HouseProduct, android: boolean): HouseLink | null {
  const link = product.app && (android || !product.web) ? product.app : product.web ?? product.app;
  return link ?? null;
}

export function isAndroidDevice(): boolean {
  return typeof navigator !== "undefined" && /Android/i.test(navigator.userAgent);
}

// Phones and tablets keep the compact banners; desktops with room get the side rail.
export function isPhoneOrTablet(): boolean {
  if (typeof navigator === "undefined") return false;
  const browser = navigator as Navigator & { userAgentData?: { mobile: boolean } };
  return /Android|iPhone|iPad|iPod|Mobile|Tablet|Silk/i.test(browser.userAgent)
    || (browser.platform === "MacIntel" && browser.maxTouchPoints > 1)
    || browser.userAgentData?.mobile === true;
}
