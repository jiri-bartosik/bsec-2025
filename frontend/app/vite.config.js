import { defineConfig } from "vite";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig({
  plugins: [tailwindcss(), vue()],
  build: {
    // maplibre-gl alone is ~800 kB
    chunkSizeWarningLimit: 1500,
  },
});
