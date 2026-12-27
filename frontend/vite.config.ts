import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api/v1/': {
        target: process.env.MONA_DEV_API || 'http://127.0.0.1:30080',
        proxyTimeout: 45000,
      },
    },
  },
})
