import { resolve } from 'node:path';
import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'vite';

const here = import.meta.dirname;

export default defineConfig({
  root: here,
  plugins: [tailwindcss()],
  build: {
    outDir: process.env.PANEL_OUT || resolve(here, '../../../static/custom_admin'),
    emptyOutDir: false, // icons.svg and panel.js live there too
    rollupOptions: {
      input: resolve(here, 'panel.css'),
      output: { assetFileNames: 'panel.css' },
    },
  },
});
