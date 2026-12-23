import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = process.env.TM_API || "http://127.0.0.1:8000";
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { chunkSizeWarningLimit: 900 },
  server: { port: 5173, proxy: { "/api": api, "/ws": { target: api, ws: true } } },
});
