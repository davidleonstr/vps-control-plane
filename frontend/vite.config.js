import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import path from 'path';

const backend = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  build: { assetsInlineLimit: 0 }, // inlined data: fonts would violate the Content-Security-Policy
  server: { proxy: { "/api": backend, "/socket.io": { target: backend, ws: true } } },
});
