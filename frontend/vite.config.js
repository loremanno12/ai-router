import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// "npm run dev" mostra le modifiche subito e usa le API del programma avviato a parte
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": process.env.VITE_BACKEND_URL || "http://127.0.0.1:7860" },
  },
});
