import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./AppLayout";

const AutoTradePage = lazy(() => import("../pages/operator/AutoTradePage").then((module) => ({ default: module.AutoTradePage })));
const LongTermPage = lazy(() => import("../pages/public-safe/LongTermPage").then((module) => ({ default: module.LongTermPage })));
const ScanPage = lazy(() => import("../pages/public-safe/ScanPage").then((module) => ({ default: module.ScanPage })));
const StockDetailPage = lazy(() => import("../pages/public-safe/StockDetailPage").then((module) => ({ default: module.StockDetailPage })));

function RouteFallback() {
  return (
    <div className="page-grid">
      <div className="readonly-box">
        <strong>페이지를 불러오는 중입니다.</strong>
        <p>필요한 화면 코드만 나눠서 불러오고 있습니다.</p>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<Navigate to="/scanner" replace />} />
            <Route path="/scan" element={<Navigate to="/scanner" replace />} />
            <Route path="/scanner" element={<ScanPage />} />
            <Route path="/stocks" element={<StockDetailPage />} />
            <Route path="/stocks/:code" element={<StockDetailPage />} />
            <Route path="/longterm" element={<LongTermPage />} />
            <Route path="/longterm/:industry" element={<LongTermPage />} />
            <Route path="/autotrade" element={<AutoTradePage />} />
            <Route path="*" element={<Navigate to="/scanner" replace />} />
          </Route>
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
