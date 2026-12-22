import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [tailwindcss(), react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: { proxy: { "/api": "http://localhost:7071" } },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (
            id.includes("node_modules/react/") ||
            id.includes("node_modules/react-dom/") ||
            id.includes("node_modules/scheduler/") ||
            id.includes("node_modules/clsx/") ||
            id.includes("node_modules/tailwind-merge/") ||
            id.includes("node_modules/class-variance-authority/")
          ) {
            return "react";
          }
          if (
            id.includes("node_modules/@base-ui/") ||
            id.includes("node_modules/motion/") ||
            id.includes("node_modules/framer-motion/") ||
            id.includes("node_modules/lucide-react/")
          ) {
            return "ui-vendor";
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
