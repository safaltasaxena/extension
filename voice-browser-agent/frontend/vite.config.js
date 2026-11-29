/**
 * Vite configuration for the Voice Browser Agent side panel.
 *
 * Builds the React side panel into extension/sidepanel/ so Chrome can load
 * it as the extension's side panel page.
 *
 * Note: __dirname is not available in ESM modules; derive it from import.meta.url.
 */
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'url';
import { dirname, resolve } from 'path';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

export default defineConfig({
  plugins: [react()],
  root: '.',
  // base must be './' so Vite emits relative asset paths (./assets/…).
  // Without this Vite defaults to '/' and generates absolute paths that
  // resolve to the filesystem root inside a chrome-extension:// origin,
  // causing ERR_FILE_NOT_FOUND for every JS and CSS asset.
  base: './',
  build: {
    outDir: resolve(__dirname, '../extension/sidepanel'),
    emptyOutDir: true,
    rollupOptions: {
      input: resolve(__dirname, 'index.html'),
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test-setup.js'],
  },
});
