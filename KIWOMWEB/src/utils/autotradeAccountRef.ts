export function compactAccountRef(accountNo?: string | null, accountHint?: string | null) {
  const hint = accountHint?.trim();
  if (hint) return hint;

  const raw = accountNo?.trim();
  if (!raw) return null;

  const digits = raw.replace(/\D/g, "");
  if (digits.length >= 4) return digits.slice(-4);
  return raw;
}
