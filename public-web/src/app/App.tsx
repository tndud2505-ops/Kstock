import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./AppLayout";
import { HomePage } from "../pages/HomePage";
import { ScannerPage } from "../pages/ScannerPage";
import { LongTermPage } from "../pages/LongTermPage";
import { StockDetailPage } from "../pages/StockDetailPage";
import { PricingPage } from "../pages/PricingPage";
import { InsightsPage } from "../pages/InsightsPage";
import { InsightPostPage } from "../pages/InsightPostPage";
import { MethodologyPage } from "../pages/MethodologyPage";
import { AboutPage } from "../pages/AboutPage";
import { ContactPage } from "../pages/ContactPage";
import { PrivacyPage } from "../pages/PrivacyPage";
import { TermsPage } from "../pages/TermsPage";
import { DisclaimerPage } from "../pages/DisclaimerPage";

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<HomePage />} />
          <Route path="/scanner" element={<ScannerPage />} />
          <Route path="/longterm" element={<LongTermPage />} />
          <Route path="/stocks/:code" element={<StockDetailPage />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path="/insights" element={<InsightsPage />} />
          <Route path="/insights/:slug" element={<InsightPostPage />} />
          <Route path="/methodology" element={<MethodologyPage />} />
          <Route path="/about" element={<AboutPage />} />
          <Route path="/contact" element={<ContactPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="/terms" element={<TermsPage />} />
          <Route path="/disclaimer" element={<DisclaimerPage />} />
          <Route path="*" element={<Navigate to="/scanner" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
