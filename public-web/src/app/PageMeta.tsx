import { useEffect } from "react";
import { useLocation } from "react-router-dom";

const SITE_ORIGIN = "https://kstockclock.com";

export type RobotsDirective = "index,follow" | "noindex,follow" | "noindex,nofollow";

type PageMetaProps = {
  title: string;
  description: string;
  canonicalPath?: string;
  robots?: RobotsDirective;
};

export function PageMeta({ title, description, canonicalPath, robots = "index,follow" }: PageMetaProps) {
  const location = useLocation();

  useEffect(() => {
    document.title = title;

    let meta = document.querySelector<HTMLMetaElement>('meta[name="description"]');
    if (!meta) {
      meta = document.createElement("meta");
      meta.name = "description";
      document.head.appendChild(meta);
    }
    meta.content = description;

    document.head.querySelectorAll<HTMLLinkElement>('link[rel="canonical"]').forEach((node) => node.remove());
    const canonicalUrl = new URL(canonicalPath || location.pathname, SITE_ORIGIN);
    const canonical = document.createElement("link");
    canonical.rel = "canonical";
    canonical.href = new URL(canonicalUrl.pathname, SITE_ORIGIN).href;
    document.head.appendChild(canonical);

    document.head.querySelectorAll<HTMLMetaElement>('meta[name="robots"]').forEach((node) => node.remove());
    const robotsMeta = document.createElement("meta");
    robotsMeta.name = "robots";
    robotsMeta.content = robots;
    document.head.appendChild(robotsMeta);
  }, [canonicalPath, description, location.pathname, robots, title]);

  return null;
}
