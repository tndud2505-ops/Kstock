import mascotContactUrl from "../assets/mascot/kstock-mascot-contact.webp";
import mascotFooterUrl from "../assets/mascot/kstock-mascot-footer.webp";
import mascotLostUrl from "../assets/mascot/kstock-mascot-lost.webp";
import "../styles/signatureMascot.css";

const poses = {
  contact: mascotContactUrl,
  footer: mascotFooterUrl,
  lost: mascotLostUrl,
} as const;

type SignatureMascotProps = {
  pose: keyof typeof poses;
  size: number;
  className?: string;
};

/** K Stock signature character. Decorative only, so it stays out of the accessibility tree. */
export function SignatureMascot({ pose, size, className }: SignatureMascotProps) {
  return (
    <img
      className={["signature-mascot", className].filter(Boolean).join(" ")}
      src={poses[pose]}
      width={size}
      height={size}
      alt=""
      aria-hidden="true"
      loading="lazy"
      decoding="async"
      draggable={false}
    />
  );
}
