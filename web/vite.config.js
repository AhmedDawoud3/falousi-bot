import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:7071" } },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (
            id.includes("node_modules/react/") ||
            id.includes("node_modules/react-dom/") ||
            id.includes("node_modules/scheduler/") ||
            id.includes("node_modules/clsx/")
          ) {
            return "react";
          }
          if (id.includes("node_modules/@clerk/")) {
            return "clerk";
          }
          if (id.includes("node_modules/@xyflow/")) {
            return "xyflow";
          }
          if (
            id.includes("node_modules/recharts/") ||
            id.includes("node_modules/d3-") ||
            id.includes("node_modules/victory-vendor/")
          ) {
            return "charts-vendor";
          }
        },
      },
    },
  },
});
