import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Listen on all interfaces so Docker can reach it
    host: "0.0.0.0",
    port: 5173,
    // Proxy /api requests to the FastAPI backend.
    // In Docker Compose, "backend" is the service name (acts as hostname).
    // This means React code just calls fetch('/api/v1/health') —
    // it never needs to know the backend URL.
    proxy: {
      "/api": {
        target: "http://backend:8000",
        changeOrigin: true,
      },
    },
  },
});
