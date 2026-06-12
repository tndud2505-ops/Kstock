export type ResearchPost = {
  slug: string;
  label: string;
  title: string;
  summary: string;
  updatedAt: string;
  readTime: string;
  sections: string[];
  body: string[];
  reviewChecklist: string[];
  relatedRoutes: Array<{
    label: string;
    path: string;
  }>;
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
    body: [
      "A broad stock universe can be noisy when every row looks equally urgent. The public scanner tries to solve that by turning many symbols into a smaller, readable review queue. The point is not to make a final trading decision for the user. The point is to show which names deserve manual attention first.",
      "The score should be read beside signal state, reason text, chart movement, and freshness. If the score is high but the context is thin, the user should slow down. If the score is medium but the reason stack is clear, the row may still be worth comparing with sector and theme peers.",
      "Free preview limits are intentional. They let visitors understand the product shape while keeping deeper filters and full-board review for paid access. That paid depth is still informational research access, not an execution feature.",
    ],
    reviewChecklist: [
      "Check whether the score is supported by visible reason text.",
      "Compare the row with nearby ranks instead of reading it in isolation.",
      "Open the stock detail page before treating a scanner row as meaningful.",
      "Ignore any row whose context does not match your own research process.",
    ],
    relatedRoutes: [
      { label: "Open scanner", path: "/scanner" },
      { label: "Read methodology", path: "/methodology" },
      { label: "View disclaimer", path: "/disclaimer" },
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
    body: [
      "The long-term analyzer is built for slower comparison work. Instead of presenting a single symbol as an answer, it groups candidates by industry, theme, evidence coverage, and turnaround context. This makes it easier to ask whether a candidate is strong by itself or only looks strong because the surrounding group is also moving.",
      "A long-term board can become misleading if it hides weak evidence. That is why the public surface keeps evidence and taxonomy context visible. The user should be able to see when a name has enough context for further review and when it is only a placeholder in a broader theme.",
      "Paid depth should expand the research workspace: more rows, richer filters, and more complete theme comparisons. It should not imply a guarantee of future performance.",
    ],
    reviewChecklist: [
      "Compare candidates inside the same industry before comparing across themes.",
      "Look for evidence coverage and missing context before focusing on the rank.",
      "Treat theme labels as research organization, not a forecast.",
      "Use the board to build questions, then verify with independent sources.",
    ],
    relatedRoutes: [
      { label: "Open long-term analyzer", path: "/longterm" },
      { label: "Read methodology", path: "/methodology" },
      { label: "Compare pricing", path: "/pricing" },
    ],
  },
  {
    slug: "public-readonly-boundary",
    label: "Product boundary",
    title: "Why this site stays read-only even when the private system can trade",
    summary:
      "The public product intentionally separates research views from any private operator workflow. Visitors can inspect scores, charts, and research context, but they cannot connect accounts or submit brokerage instructions.",
    updatedAt: "2026-06-12",
    readTime: "3 min",
    sections: [
      "Read-only boundaries reduce operational risk for public visitors.",
      "Trading features remain private operator tools and are not part of the public service.",
      "The product language avoids promising returns or implying personalized recommendations.",
    ],
    body: [
      "A private trading system and a public research website should not share the same user surface. The public site is designed to be safe for visitors who only want to inspect scores, charts, and research context. It does not ask for brokerage login, account state, or order intent.",
      "This separation also protects the product language. A scanner can rank symbols. A long-term analyzer can organize candidates. Neither should be framed as a command to buy or sell. The public service should keep enough disclaimers and methodology notes visible that users understand the boundary.",
      "If the public product grows, it should grow through better research pages, deeper filters, alerts, saved views, and clearer evidence. It should not grow by exposing private operator controls.",
    ],
    reviewChecklist: [
      "Confirm public navigation does not include account, order, broker-session, or private automation routes.",
      "Keep upgrade prompts focused on data depth and workflow, not profits.",
      "Avoid user-generated posting until moderation and policy ownership are ready.",
      "Review new copy for words that imply guaranteed outcomes.",
    ],
    relatedRoutes: [
      { label: "View public privacy policy", path: "/privacy" },
      { label: "View terms", path: "/terms" },
      { label: "View disclaimer", path: "/disclaimer" },
    ],
  },
];
