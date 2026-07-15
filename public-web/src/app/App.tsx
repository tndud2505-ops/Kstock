import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppLayout } from "./AppLayout";
import { ScannerPage } from "../pages/public/ScannerPage";
import { SimulationPage } from "../pages/public/SimulationPage";
import { LongTermPage } from "../pages/public/LongTermPage";
import { RsLeaderboardPage } from "../pages/public/RsLeaderboardPage";
import { StockDetailPage } from "../pages/public/StockDetailPage";
import { MethodologyPage } from "../pages/public/MethodologyPage";
import { NotFoundPage } from "../pages/public/NotFoundPage";
import { AboutPage } from "../pages/public/AboutPage";
import { ContactPage } from "../pages/public/ContactPage";
import { PrivacyPage } from "../pages/public/PrivacyPage";
import { TermsPage } from "../pages/public/TermsPage";
import { DisclaimerPage } from "../pages/public/DisclaimerPage";

function MethodologyRoute() {
  const location = useLocation();
  const searchParams = new URLSearchParams(location.search);

  if (searchParams.get("view") === "anomaly") {
    return <Navigate to="/methodology" replace />;
  }

  return <MethodologyPage />;
}

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<ScannerPage />} />
          <Route path="/rs" element={<RsLeaderboardPage />} />
          <Route path="/simulation" element={<SimulationPage />} />
          <Route path="/longterm" element={<LongTermPage />} />
          <Route path="/longterm/:industry" element={<LongTermPage />} />
          <Route path="/methodology" element={<MethodologyRoute />} />
          <Route path="/about" element={<AboutPage />} />
          <Route path="/contact" element={<ContactPage />} />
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
