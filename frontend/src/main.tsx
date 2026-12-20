// The typeface (self-hosted, served from this origin: the CSP's font-src 'self' covers it), then the base styles:
// the component styles imported by the components come after them and can override them
import "@fontsource-variable/manrope/wght.css";
import "./styles/global.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App.tsx";

const root = document.getElementById("root");
if (!root) throw new Error("#root is missing in index.html");

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
