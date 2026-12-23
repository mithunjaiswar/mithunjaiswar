import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { getUI, qc } from "./api";
import "./index.css";
import { Toasts } from "./ui";

document.documentElement.dataset.theme = getUI().theme;
if ("serviceWorker" in navigator && import.meta.env.PROD) addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
// After an upgrade, an open tab may ask for a chunk that no longer exists: load the new version once.
addEventListener("vite:preloadError", () => { if (!sessionStorage.getItem("tm-reload")) { sessionStorage.setItem("tm-reload", "1"); location.reload(); } });
createRoot(document.getElementById("root")!).render(<StrictMode><QueryClientProvider client={qc}><BrowserRouter><Toasts><App /></Toasts></BrowserRouter></QueryClientProvider></StrictMode>);
