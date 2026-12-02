import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    // Two pages: the landing page and /privacy
    rolldownOptions: { input: { main: 'index.html', privacy: 'privacy.html' } },
  },
})
