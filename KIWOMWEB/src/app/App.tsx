import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./AppLayout";
import { AutoTradePage } from "../pages/AutoTradePage";
import { LongTermPage } from "../pages/LongTermPage";
import { ResearchLabPage } from "../pages/ResearchLabPage";
import { ScanPage } from "../pages/ScanPage";
import { StockDetailPage } from "../pages/StockDetailPage";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<Navigate to="/scan" replace />} />
          <Route path="/scan" element={<ScanPage />} />
          <Route path="/stocks" element={<StockDetailPage />} />
          <Route path="/stocks/:code" element={<StockDetailPage />} />
          <Route path="/longterm" element={<LongTermPage />} />
          <Route path="/research-lab" element={<ResearchLabPage />} />
          <Route path="/autotrade" element={<AutoTradePage />} />
          <Route path="*" element={<Navigate to="/scan" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
