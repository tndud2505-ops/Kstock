import React from "react";
import { createRoot } from "react-dom/client";
import { ScoreStudioApp } from "./ScoreStudioApp";
import "./scoreStudio.css";

createRoot(document.getElementById("root")!).render(
  <React.StrictMode><ScoreStudioApp /></React.StrictMode>,
);
