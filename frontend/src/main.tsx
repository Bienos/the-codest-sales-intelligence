import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "@fontsource/iosevka/800.css";
import "@fontsource/iosevka/900.css";
import "@fontsource/fira-sans/400.css";
import "@fontsource/fira-sans/600.css";
import "@fontsource/manrope/700.css";
import "@fontsource/manrope/800.css";
import "@fontsource/instrument-serif/400.css";
import "@fontsource/instrument-serif/400-italic.css";
import "@fontsource/inter-tight/300.css";
import "@fontsource/inter-tight/400.css";
import "@fontsource/inter-tight/500.css";
import "@fontsource/inter-tight/600.css";
import "@fontsource/inter-tight/700.css";
import "@fontsource/inter-tight/800.css";
import "@fontsource/jetbrains-mono/500.css";
import App from "./App";
import { loadMessages } from "./locale";
import "./styles.css";
import "./styles/pages-v3.css";
import "./styles/phone-fixes.css";
import "./styles/signals-calendar-v4.css";
import "./styles/revenue-v4.css";

// wait for the Polish strings before the first paint, so nobody sees English flash first
void loadMessages().finally(() => createRoot(document.getElementById("root")!).render(<React.StrictMode><BrowserRouter><App /></BrowserRouter></React.StrictMode>));

// a long page intro is cut to three lines on a phone; a tap on it shows the rest
document.addEventListener("click", (e) => {
  const p = (e.target as HTMLElement | null)?.closest?.(".page-head .sub, .page-head + p.measure");
  if (p && !(e.target as HTMLElement).closest("a, button")) p.classList.add("is-open");
});
