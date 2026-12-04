import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const api = process.env.API_URL ?? "http://localhost:8000";
const corridor = process.env.CORRIDOR_URL ?? "http://127.0.0.1:8765";
const proxy = {
  "/api": { target: api, changeOrigin: true },
  "^/corridor/(api|data)/": { target: corridor, changeOrigin: true },
};

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy },
  preview: { port: 4173, proxy },
  build: {
    target: "es2022",
    chunkSizeWarningLimit: 1200,
    rollupOptions: { output: { manualChunks: { maplibre: ["maplibre-gl"], draw: ["terra-draw", "terra-draw-maplibre-gl-adapter"] } } },
  },
});
