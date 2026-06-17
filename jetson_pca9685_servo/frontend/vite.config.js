import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/health': 'http://127.0.0.1:8000',
      '/joints': 'http://127.0.0.1:8000',
      '/profiles': 'http://127.0.0.1:8000',
      '/poses': 'http://127.0.0.1:8000',
      '/emergency': 'http://127.0.0.1:8000',
      '/layouts': 'http://127.0.0.1:8000',
      '/settings': 'http://127.0.0.1:8000',
      '/trace': 'http://127.0.0.1:8000',
      '/pwm': 'http://127.0.0.1:8000',
    },
  },
  build: {
    outDir: '../web-dist',
    emptyOutDir: true,
  },
})
