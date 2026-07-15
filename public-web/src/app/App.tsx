import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppLayout } from "./AppLayout";
import { NewsPage } from "../pages/public/NewsPage";
import { ScannerPage } from "../pages/public/ScannerPage";
import { AnomalyPage } from "../pages/public/AnomalyPage";
import { SimulationPage } from "../pages/public/SimulationPage";
import { LongTermPage } from "../pages/public/LongTermPage";
import { RsLeaderboardPage } from "../pages/public/RsLeaderboardPage";
import { StockDetailPage } from "../pages/public/StockDetailPage";
import { ManualPage } from "../pages/public/ManualPage";
import { MethodologyPage } from "../pages/public/MethodologyPage";
import { NotFoundPage } from "../pages/public/NotFoundPage";
import { AboutPage } from "../pages/public/AboutPage";
import { ContactPage } from "../pages/public/ContactPage";
import { PrivacyPage } from "../pages/public/PrivacyPage";
import { TermsPage } from "../pages/public/TermsPage";
import { DisclaimerPage } from "../pages/public/DisclaimerPage";

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<ScannerPage />} />
          <Route path="/anomaly" element={<AnomalyPage />} />
          <Route path="/news" element={<NewsPage />} />
          <Route path="/scanner" element={<ScannerPage />} />
          <Route path="/rs" element={<RsLeaderboardPage />} />
          <Route path="/simulation" element={<SimulationPage />} />
          <Route path="/longterm" element={<LongTermPage />} />
          <Route path="/longterm/:industry" element={<LongTermPage />} />
          <Route path="/manual" element={<ManualPage />} />
          <Route path="/methodology" element={<MethodologyPage />} />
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
