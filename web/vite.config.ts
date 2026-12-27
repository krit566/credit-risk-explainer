import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import vercel from "./vercel.json" with { type: "json" };

export default defineConfig({
  plugins: [react()],
  // `npm run preview` sends the same security headers as the live site, so problems show up before a deploy
  preview: { headers: Object.fromEntries(vercel.headers[0].headers.map((h) => [h.key, h.value])) },
});
