import {defineConfig} from "vite";

export default defineConfig({
  base: "/v2/",
  build: {
    outDir: "../src/sim2/web/v2",
    emptyOutDir: true,
    rollupOptions: {input: {player: "index.html", console: "admin.html"}},
  },
});
