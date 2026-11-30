import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const apiPort = Number(process.env.API_PORT || 5000);

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: `http://127.0.0.1:${apiPort}` },
      '/socket.io': { target: `http://127.0.0.1:${apiPort}`, ws: true },
    },
  },
  publicDir: false,
  build: {
    outDir: 'public',
    emptyOutDir: true,
  },
});
