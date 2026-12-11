import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const API_TARGET = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/scans": API_TARGET,
      "/checks": API_TARGET,
      "/history": API_TARGET,
      "/metrics": API_TARGET,
      "/events": API_TARGET,
      "/health": API_TARGET
    }
  }
});
