import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./AppLayout";
import { ScannerPage } from "../pages/ScannerPage";
import { LongTermPage } from "../pages/LongTermPage";
import { StockDetailPage } from "../pages/StockDetailPage";
import { PricingPage } from "../pages/PricingPage";

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<Navigate to="/scanner" replace />} />
          <Route path="/scanner" element={<ScannerPage />} />
          <Route path="/longterm" element={<LongTermPage />} />
          <Route path="/stocks/:code" element={<StockDetailPage />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path="*" element={<Navigate to="/scanner" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
