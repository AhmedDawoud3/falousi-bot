import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:7071" } },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules/@clerk/")) {
            return "clerk";
          }
          if (id.includes("node_modules/@xyflow/")) {
            return "xyflow";
          }
          if (
            id.includes("node_modules/motion") ||
            id.includes("node_modules/framer-motion") ||
            id.includes("node_modules/@number-flow") ||
            id.includes("node_modules/number-flow")
          ) {
            return "ui-motion";
          }
        },
      },
    },
  },
});
