import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./AppLayout";

const AutoTradePage = lazy(() => import("../pages/operator/AutoTradePage").then((module) => ({ default: module.AutoTradePage })));
const AnomalyPage = lazy(() => import("../pages/public-safe/AnomalyPage").then((module) => ({ default: module.AnomalyPage })));
const LongTermPage = lazy(() => import("../pages/public-safe/LongTermPage").then((module) => ({ default: module.LongTermPage })));
const RsLeaderboardPage = lazy(() => import("../pages/public-safe/RsLeaderboardPage").then((module) => ({ default: module.RsLeaderboardPage })));
const ScanPage = lazy(() => import("../pages/public-safe/ScanPage").then((module) => ({ default: module.ScanPage })));
const SimulationPage = lazy(() => import("../pages/public-safe/SimulationPage").then((module) => ({ default: module.SimulationPage })));
const StockDetailPage = lazy(() => import("../pages/public-safe/StockDetailPage").then((module) => ({ default: module.StockDetailPage })));

function RouteFallback() {
  return (
    <div className="page-grid">
      <div className="readonly-box">
        <strong>페이지를 불러오는 중입니다.</strong>
        <p>현재 화면에 필요한 데이터만 순서대로 준비하고 있습니다.</p>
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
            <Route path="/scanner" element={<ScanPage />} />
            <Route path="/anomaly" element={<AnomalyPage />} />
            <Route path="/simulation" element={<SimulationPage />} />
            <Route path="/rs" element={<RsLeaderboardPage />} />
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
