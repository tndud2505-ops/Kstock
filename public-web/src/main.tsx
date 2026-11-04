import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "./app/App";
import "./styles/global.css";
import "./styles/rankingTables.css";
import "../../ui-shared/styles/stockDetailV2.css";
import "./styles/scannerFilters.css";
import "./styles/chartPanels.css";
import "./styles/mobileResearch.css";
import "./styles/stockInfoPanel.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: false,
      retry: 0,
    },
  },
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </React.StrictMode>,
);
