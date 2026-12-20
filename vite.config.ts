import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
export default defineConfig({
  plugins: [vue(), tailwindcss()],
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
    fs: {
      deny: [
        '.env',
        '.env.*',
        '*.{crt,pem,key}',
        '**/.git/**',
        '**/.runtime/**',
        '**/.venv/**',
        '**/backend/**',
      ],
    },
  },
  preview: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  build: { target: 'es2022' },
})
