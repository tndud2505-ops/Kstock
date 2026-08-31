import React from "react";
import ReactDOM from "react-dom/client";
import App from "./app/App";
import { AppProviders } from "./providers/AppProviders";
import "./styles/global.css";
import "../../ui-shared/styles/stockDetailV2.css";
import "../../ui-shared/styles/rs-lead-lag.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <AppProviders>
      <App />
    </AppProviders>
  </React.StrictMode>
);
