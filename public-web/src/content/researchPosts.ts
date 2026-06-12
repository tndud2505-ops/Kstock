export type ResearchPost = {
  slug: string;
  label: string;
  title: string;
  summary: string;
  updatedAt: string;
  readTime: string;
  sections: string[];
};

export const RESEARCH_POSTS: ResearchPost[] = [
  {
    slug: "scanner-score-quality",
    label: "Recommendation search",
    title: "How the public scanner turns many symbols into a review queue",
    summary:
      "The scanner is designed to reduce a broad Korean market universe into a smaller list that a human can review. It ranks symbols by available momentum, signal state, freshness, and context flags, then shows the result as a read-only search surface.",
    updatedAt: "2026-06-12",
    readTime: "4 min",
    sections: [
      "The score is a research priority, not an instruction to buy or sell.",
      "Preview rows stay visible for free visitors so the data shape can be inspected before upgrading.",
      "The public site excludes account state, broker routing, and automatic trading controls.",
    ],
  },
  {
    slug: "longterm-theme-review",
    label: "Long-term analyzer",
    title: "Reading the long-term board without treating it as a prediction",
    summary:
      "The long-term analyzer groups candidates by industry, theme, evidence availability, and turnaround context. Its job is to help compare research queues, not to guarantee future performance.",
    updatedAt: "2026-06-12",
    readTime: "5 min",
    sections: [
      "Industry and theme coverage helps users compare candidates across a broad universe.",
      "Evidence counts are surfaced separately so thin research context is easier to spot.",
      "Locked Pro depth is positioned as research workflow expansion, not investment advice.",
    ],
  },
  {
    slug: "public-readonly-boundary",
    label: "Product boundary",
    title: "Why this site stays read-only even when the private system can trade",
    summary:
      "The public product intentionally separates research views from any private operator workflow. Visitors can inspect scores, charts, and research context, but they cannot connect accounts, place orders, or start automation.",
    updatedAt: "2026-06-12",
    readTime: "3 min",
    sections: [
      "Read-only boundaries reduce operational risk for public visitors.",
      "Trading features remain private operator tools and are not part of the public service.",
      "The product language avoids promising returns or implying personalized recommendations.",
    ],
  },
];
