/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// In dev, the API runs on the FastAPI app (uv run traqfreq, :4492; or scripts/dev.py run --vite on dev data).
// tailwindcss() and the @/ alias are jimbo-ui's (PU, docs/specs/t31b-jimbo-ui.md); globals.css is imported from T31c.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': decodeURIComponent(new URL('./src', import.meta.url).pathname) } },
  server: { proxy: { '/api': 'http://127.0.0.1:4492' } },
  build: { outDir: 'dist', emptyOutDir: true },
  test: { environment: 'jsdom', include: ['src/**/*.test.tsx'], css: false },
});
