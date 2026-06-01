import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "../frontend_dist",
    emptyOutDir: true,
  },
  server: {
    proxy: {
      '/upload': 'http://localhost:8080',
      '/status': 'http://localhost:8080',
      '/ask': 'http://localhost:8080',
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.js',
  },
})
