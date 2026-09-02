export const DART_DISCLOSURE_SEARCH_URL = "https://dart.fss.or.kr/dsab007/main.do";

export function disclosureDateKey(value: string | null | undefined) {
  const digits = String(value || "").replace(/\D/g, "");
  return digits.length >= 8 ? digits.slice(0, 8) : "";
}

export function formatDisclosureDate(value: string | null | undefined) {
  const key = disclosureDateKey(value);
  return key ? `${key.slice(0, 4)}.${key.slice(4, 6)}.${key.slice(6, 8)}` : "—";
}

export function officialDisclosureUrl(value: string | null | undefined) {
  try {
    const url = new URL(String(value || ""));
    if (url.protocol !== "https:" || url.hostname.toLowerCase() !== "dart.fss.or.kr" || url.pathname !== "/dsaf001/main.do") {
      return null;
    }
    const receiptNo = url.searchParams.get("rcpNo");
    if (!/^\d{14}$/.test(receiptNo || "") || [...url.searchParams.keys()].length !== 1) return null;
    return url.toString();
  } catch {
    return null;
  }
}
