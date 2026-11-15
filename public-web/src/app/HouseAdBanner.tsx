import {
  Component, useCallback, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore,
  type CSSProperties, type ImgHTMLAttributes, type ReactNode,
} from "react";
import {
  HOUSE_PRODUCTS, destinationFor, isPhoneOrTablet,
  type HouseLink, type HouseProduct, type HouseShot,
} from "./houseAds";
import { TrainGalleryWide } from "./TrainGalleryPromotion";
import "../styles/houseAds.css";

export type HouseAdSlot = "rail" | "wide" | "top" | "detail";
type HouseAdFormat = "rail" | "wide" | "strip" | "leaderboard" | "mini";

const ROTATION_MS = 10_000;

function useMedia(query: string): boolean {
  const subscribe = useCallback((notify: () => void) => {
    const list = window.matchMedia(query);
    list.addEventListener("change", notify);
    return () => list.removeEventListener("change", notify);
  }, [query]);
  return useSyncExternalStore(subscribe, () => window.matchMedia(query).matches, () => false);
}

// Side rail only on desktops with room; phones and tablets keep the compact banners.
export function useDesktopHouseRail(): boolean {
  const roomy = useMedia("(min-width: 1024px)");
  const [desktop] = useState(() => !isPhoneOrTablet());
  return roomy && desktop;
}

type RotationAssignment = Readonly<{ index: number | null; usedPickApp: boolean }>;
const EMPTY_ASSIGNMENT: RotationAssignment = { index: null, usedPickApp: false };
type RotationSlot = { assignment: RotationAssignment; running: boolean; notify: () => void };
const rotationSlots: RotationSlot[] = [];
const firstProduct = Math.floor(Math.random() * HOUSE_PRODUCTS.length);
const productOrder = HOUSE_PRODUCTS.map((_, index) => (firstProduct + index) % HOUSE_PRODUCTS.length);
let rotationTimer: number | undefined;

function assignProduct(slot: RotationSlot, index: number | null) {
  const previous = slot.assignment;
  if (previous.index === index) return;
  slot.assignment = {
    index,
    // Keep the variant through other products and pauses; flip only on USED PICK re-entry.
    usedPickApp: index !== null && HOUSE_PRODUCTS[index].id === "used-pick"
      ? !previous.usedPickApp : previous.usedPickApp,
  };
}

function publishAssignments() {
  // All assignments are written before notifying React. Subscribers read the same completed
  // rotation, including during concurrent rendering; no slot chooses against stale neighbors.
  rotationSlots.forEach((slot) => slot.notify());
}

function reserveVacancies() {
  const taken = new Set(rotationSlots.map((slot) => slot.assignment.index));
  for (const slot of rotationSlots) {
    if (slot.assignment.index !== null) continue;
    const index = productOrder.find((index) => !taken.has(index)) ?? null;
    assignProduct(slot, index);
    if (index !== null) taken.add(index);
  }
}

function rotateAssignments() {
  const fixed = new Set(rotationSlots.filter((slot) => !slot.running).map((slot) => slot.assignment.index));
  const cycle = productOrder.filter((index) => !fixed.has(index));
  if (cycle.length < 2) return;
  // Advancing every running slot by one in the SAME cycle is a permutation: paused products
  // stay reserved and each running slot visits every remaining product once per cycle.
  for (const slot of rotationSlots) {
    const { index } = slot.assignment;
    if (slot.running && index !== null) {
      assignProduct(slot, cycle[(cycle.indexOf(index) + 1) % cycle.length]);
    }
  }
  publishAssignments();
}

function syncRotationTimer() {
  const running = rotationSlots.some((slot) => slot.running && slot.assignment.index !== null);
  if (running && rotationTimer === undefined) rotationTimer = window.setInterval(rotateAssignments, ROTATION_MS);
  if (!running && rotationTimer !== undefined) {
    window.clearInterval(rotationTimer);
    rotationTimer = undefined;
  }
}

function useRotationAssignment(enabled: boolean, running: boolean): RotationAssignment {
  const [slot] = useState<RotationSlot>(() => ({ assignment: EMPTY_ASSIGNMENT, running: false, notify: () => {} }));
  const subscribe = useCallback((notify: () => void) => {
    slot.notify = notify;
    return () => { slot.notify = () => {}; };
  }, [slot]);
  const assignment = useSyncExternalStore(subscribe, () => slot.assignment, () => EMPTY_ASSIGNMENT);

  useLayoutEffect(() => {
    if (!enabled) return;
    // Reserve only after commit. The initial render is empty, never an unreserved product.
    rotationSlots.push(slot);
    reserveVacancies();
    publishAssignments();
    return () => {
      rotationSlots.splice(rotationSlots.indexOf(slot), 1);
      assignProduct(slot, null);
      slot.running = false;
      reserveVacancies();
      publishAssignments();
      syncRotationTimer();
    };
  }, [enabled, slot]);

  useLayoutEffect(() => {
    slot.running = enabled && running;
    syncRotationTimer();
  }, [enabled, running, assignment.index, slot]);
  return assignment;
}

// A missing image leaves its space blank; the copy and the link keep working.
function HouseImage({ style, ...rest }: ImgHTMLAttributes<HTMLImageElement>) {
  const [failed, setFailed] = useState(false);
  return <img decoding="async" {...rest} style={failed ? { ...style, visibility: "hidden" } : style} onError={() => setFailed(true)} />;
}

function Shot({ shot, format, eager }: { shot: HouseShot; format: HouseAdFormat; eager: boolean }) {
  const displayShot = format === "rail" ? { ...shot, ...shot.rail } : shot;
  const railSrc = format === "rail" || format === "mini" ? displayShot.railSrc : undefined;
  const src = railSrc ?? displayShot.src;
  const productUi = displayShot.fit === "contain" || !!railSrc || format === "mini";
  const { crop } = displayShot;
  const style: CSSProperties | undefined = !productUi && crop ? {
    width: `${(displayShot.width / crop.width) * 100}%`,
    transform: `translate(${(-crop.x / displayShot.width) * 100}%, ${(-crop.y / displayShot.height) * 100}%)`,
  } : undefined;
  const example = displayShot.example || /\.svg(?:[?#]|$)/i.test(src);
  const loading = eager ? undefined : "lazy";
  return (
    <figure className="creative-figure">
      <figcaption>{displayShot.label}</figcaption>
      <div className={`shot-window${productUi ? " is-product-ui" : crop ? "" : " is-video"}${displayShot.timeline ? " has-timeline" : ""}`}>
        <HouseImage src={src} alt={example ? displayShot.label : `${displayShot.label} 실제 화면`} style={style} loading={loading} />
        {displayShot.credit ? <small className="scene-credit">{displayShot.credit}</small> : null}
        {displayShot.timeline ? <div className="train-timeline"><HouseImage src={displayShot.timeline} alt="" loading={loading} /></div> : null}
      </div>
    </figure>
  );
}

function Creative({ product, format, link, eager }: {
  product: HouseProduct; format: HouseAdFormat; link: HouseLink; eager: boolean;
}) {
  const compact = format === "strip" || format === "mini";
  const shots = format === "mini" && !product.sceneMode ? [] : compact ? product.shots.slice(0, 1) : product.shots;
  return (
    <a
      className={`house-creative format-${format}${product.sceneMode ? " is-product-scene" : ""}`}
      data-product={product.id}
      style={{ "--accent": product.accent } as CSSProperties}
      href={link.url}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`${product.name} ${link.label} (새 창)`}
    >
      {!product.sceneMode && product.art ? <HouseImage className={`brand-art${product.icon ? " is-icon" : ""}`} src={product.art} alt="" loading={eager ? undefined : "lazy"} /> : null}
      <div className="creative-copy">
        <strong className="creative-name">{product.name}</strong>
        <span className="creative-message">{compact ? product.shortMessage : product.message}</span>
        <span className="creative-cta">{compact ? link.shortCta : link.cta}<span>→</span></span>
      </div>
      {shots.map((shot) => <Shot key={shot.label} shot={shot} format={format} eager={eager} />)}
    </a>
  );
}

function Banner({ slot, className = "" }: { slot: HouseAdSlot; className?: string }) {
  const wideScreen = useMedia("(min-width: 861px)");
  const leaderboardScreen = useMedia("(min-width: 728px)");
  const miniScreen = useMedia("(min-width: 320px)");
  const reducedMotion = useMedia("(prefers-reduced-motion: reduce)");
  // Placement keeps the former sizes: 160x600 rail, 960x140 / 320x100 bottom banner,
  // 728x90 / 320x50 top and chart rows. Phone/tablet detail stays 320x50 in either
  // orientation; top/detail rows remain hidden below 320px.
  const format: HouseAdFormat | null = slot === "rail" ? "rail"
    : slot === "wide" ? (wideScreen ? "wide" : "strip")
    : slot === "detail" && isPhoneOrTablet() ? (miniScreen ? "mini" : null)
    : leaderboardScreen ? "leaderboard" : miniScreen ? "mini" : null;

  const [inView, setInView] = useState(() => typeof IntersectionObserver === "undefined");
  const [tabVisible, setTabVisible] = useState(() => !document.hidden);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [paused, setPaused] = useState(false);
  const rootRef = useRef<HTMLElement>(null);

  const rotates = format !== null && HOUSE_PRODUCTS.length > 1 && !reducedMotion;
  const running = rotates && inView && tabVisible && !hovered && !focused && !paused;
  const { index, usedPickApp } = useRotationAssignment(format !== null, running);
  const togglePause = () => setPaused((value) => !value);

  useEffect(() => {
    const update = () => setTabVisible(!document.hidden);
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  useEffect(() => {
    const root = rootRef.current;
    if (!root || typeof IntersectionObserver === "undefined") return;
    setInView(false);
    const observer = new IntersectionObserver(([entry]) => setInView(entry.isIntersecting && entry.intersectionRatio >= 0.25), { threshold: 0.25 });
    observer.observe(root);
    return () => observer.disconnect();
  }, [format]);

  if (!format) return null;
  const product = index === null ? undefined : HOUSE_PRODUCTS[index];
  const link = product ? destinationFor(product, usedPickApp) : null;

  const classes = [
    "house-ad", `is-${format}`,
    slot === "rail" ? "house-ad-rail" : "",
    slot === "top" ? "public-chart-ad-container public-list-ad-container" : "",
    slot === "detail" ? `chart-rail-ad ${className}` : "",
  ].filter(Boolean).join(" ");

  return (
    <aside
      ref={rootRef}
      className={classes}
      aria-label="광고"
      data-house-product={product?.id}
      data-ad-device={slot === "detail" ? (format === "leaderboard" ? "desktop" : "mobile-tablet") : undefined}
      onPointerEnter={(event) => { if (event.pointerType === "mouse") setHovered(true); }}
      onPointerLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setFocused(false); }}
    >
      <div className="house-ad-slide" key={product?.id ?? "pending"}>
        {product && link ? <>
          {product.id === "train-gallery" && format === "wide"
            ? <TrainGalleryWide href={link.url} label={`${product.name} ${link.label} (새 창)`}
                running={running} paused={paused} />
            : <Creative product={product} format={format} link={link} eager={format !== "wide" && format !== "strip"} />}
          {rotates ? (
            <button type="button" className="house-ad-toggle" aria-label={paused ? "배너 전환·동작 재생" : "배너 전환·동작 일시정지"}
              aria-pressed={paused} onClick={togglePause}>{paused ? "▶" : "Ⅱ"}</button>
          ) : null}
        </> : null}
      </div>
    </aside>
  );
}

// An ad problem must never take the page down with it.
class HouseAdBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? null : this.props.children; }
}

export function HouseAdBanner(props: { slot: HouseAdSlot; className?: string }) {
  return <HouseAdBoundary><Banner {...props} /></HouseAdBoundary>;
}
