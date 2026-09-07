import { AutoTradePage } from "../pages/operator/AutoTradePage";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

function OperatorScreen() {
  return (
    <div className="operator-shell">
      <a className="skip-link" href="#main-content">
        본문으로 이동
      </a>
      <main id="main-content" className="operator-content">
        <AutoTradePage />
      </main>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route path="/autotrade" element={<OperatorScreen />} />
        <Route path="*" element={<Navigate to="/autotrade" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
