import { lazy, Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppLayout } from "./AppLayout";
import { NotFoundPage } from "../pages/public/NotFoundPage";

const ScannerPage = lazy(() => import("../pages/public/ScannerPage").then((m) => ({ default: m.ScannerPage })));
const WatchlistPage = lazy(() => import("../pages/public/WatchlistPage").then((m) => ({ default: m.WatchlistPage })));
const LongTermPage = lazy(() => import("../pages/public/LongTermPage").then((m) => ({ default: m.LongTermPage })));
const RsLeaderboardPage = lazy(() => import("../pages/public/RsLeaderboardPage").then((m) => ({ default: m.RsLeaderboardPage })));
const StockDetailPage = lazy(() => import("../pages/public/StockDetailPage").then((m) => ({ default: m.StockDetailPage })));
const AnomalyPage = lazy(() => import("../pages/public/AnomalyPage").then((m) => ({ default: m.AnomalyPage })));
const AboutPage = lazy(() => import("../pages/public/AboutPage").then((m) => ({ default: m.AboutPage })));
const ContactPage = lazy(() => import("../pages/public/ContactPage").then((m) => ({ default: m.ContactPage })));
const SupportPage = lazy(() => import("../pages/public/SupportPage").then((m) => ({ default: m.SupportPage })));
const ChangelogPage = lazy(() => import("../pages/public/ChangelogPage").then((m) => ({ default: m.ChangelogPage })));
const PrivacyPage = lazy(() => import("../pages/public/PrivacyPage").then((m) => ({ default: m.PrivacyPage })));
const TermsPage = lazy(() => import("../pages/public/TermsPage").then((m) => ({ default: m.TermsPage })));
const DisclaimerPage = lazy(() => import("../pages/public/DisclaimerPage").then((m) => ({ default: m.DisclaimerPage })));

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route path="/watchlist" element={<Suspense fallback={<p role="status">관심종목 불러오는 중…</p>}><WatchlistPage /></Suspense>} />
        <Route element={<AppLayout />}>
          <Route index element={<ScannerPage />} />
          <Route path="/rs" element={<RsLeaderboardPage />} />
          <Route path="/anomaly" element={<AnomalyPage />} />
          <Route path="/longterm" element={<LongTermPage />} />
          <Route path="/longterm/:industry" element={<LongTermPage />} />
          <Route path="/about" element={<AboutPage />} />
          <Route path="/contact" element={<ContactPage />} />
          <Route path="/support" element={<SupportPage />} />
          <Route path="/changelog" element={<ChangelogPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="/terms" element={<TermsPage />} />
          <Route path="/disclaimer" element={<DisclaimerPage />} />
          <Route path="/stocks/:code" element={<StockDetailPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
