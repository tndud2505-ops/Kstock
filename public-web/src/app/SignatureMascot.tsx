import mascotAboutUrl from "../assets/mascot/kstock-mascot-about.webp";
import mascotChangelogUrl from "../assets/mascot/kstock-mascot-changelog.webp";
import mascotSupportUrl from "../assets/mascot/kstock-mascot-support.webp";
import mascotPrivacyUrl from "../assets/mascot/kstock-mascot-privacy.webp";
import mascotTermsUrl from "../assets/mascot/kstock-mascot-terms.webp";
import mascotDisclaimerUrl from "../assets/mascot/kstock-mascot-disclaimer.webp";
import mascotContactUrl from "../assets/mascot/kstock-mascot-contact.webp";
import mascotFooterUrl from "../assets/mascot/kstock-mascot-footer.webp";
import mascotLostUrl from "../assets/mascot/kstock-mascot-lost.webp";
import "../styles/signatureMascot.css";

const poses = {
  about: mascotAboutUrl,
  changelog: mascotChangelogUrl,
  support: mascotSupportUrl,
  privacy: mascotPrivacyUrl,
  terms: mascotTermsUrl,
  disclaimer: mascotDisclaimerUrl,
  contact: mascotContactUrl,
  footer: mascotFooterUrl,
  lost: mascotLostUrl,
} as const;

/** Mascot name: 봉봉이 ("봉" is the Korean word for a chart candle). */
export const SIGNATURE_MASCOT_NAME = "봉봉이";

type SignatureMascotProps = {
  pose: keyof typeof poses;
  size: number;
  className?: string;
};

/** K Stock signature character 봉봉이. Decorative, so it stays out of the accessibility tree; the name shows as a hover tooltip. */
export function SignatureMascot({ pose, size, className }: SignatureMascotProps) {
  return (
    <img
      className={["signature-mascot", className].filter(Boolean).join(" ")}
      src={poses[pose]}
      width={size}
      height={size}
      alt=""
      title={SIGNATURE_MASCOT_NAME}
      aria-hidden="true"
      loading="lazy"
      decoding="async"
      draggable={false}
    />
  );
}

/** Page title with a pose of 봉봉이 beside it. Keeps the h1 as the only text in the accessibility tree. */
export function PageTitleWithMascot({ title, pose }: { title: string; pose: keyof typeof poses }) {
  return (
    <div className="document-title-row">
      <h1>{title}</h1>
      <SignatureMascot pose={pose} size={72} className="signature-mascot-title" />
    </div>
  );
}
