export const FREE_PREVIEW_LIMITS = {
  scannerRows: 12,
  longTermCandidates: 6,
  longTermThemes: 6,
  industryRows: 8,
  themeRows: 8,
  stockReasons: 3,
} as const;

export const PRICING_PLANS = [
  {
    name: "Free",
    price: "0",
    cadence: "browse the public preview",
    description: "See the daily scanner snapshot, open stock detail, and review the long-term board preview.",
    features: [
      "Scanner preview rows",
      "Basic search and signal state filter",
      "Stock detail summary and chart",
      "Long-term candidate and theme preview",
    ],
  },
  {
    name: "Pro",
    price: "Contact",
    cadence: "unlock deeper research access",
    description: "Use the full board depth, broader filters, and richer research context across the public product.",
    features: [
      "Full scanner board visibility",
      "Advanced filters and saved review views",
      "Expanded long-term taxonomy and theme coverage",
      "Deeper symbol-level reason stacks and context",
    ],
  },
] as const;
