import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { TanStackRouterVite } from '@tanstack/router-plugin/vite'
import { VitePWA } from 'vite-plugin-pwa'
import path from 'path'

export default defineConfig({
  define: {
    // Changes with every build; invalidates data cached on devices by an older one
    __BUILD_ID__: JSON.stringify(String(Date.now())),
  },
  plugins: [
    TanStackRouterVite({
      target: 'react',
      autoCodeSplitting: true,
    }),
    tailwindcss(),
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      injectRegister: 'script-defer',
      strategies: 'injectManifest',
      srcDir: 'src',
      filename: 'sw.ts',
      // Everything the app needs to start offline, the fonts and mascots included.
      // Scenery (large, decorative, one season at a time) is left to the network.
      injectManifest: {
        globPatterns: ['**/*.{js,css,html,woff2,png,svg,webp}'],
        globIgnores: ['**/{terrace,market,park,library}-*.webp'],
      },
      manifest: {
        name: 'Nesto',
        short_name: 'Nesto',
        description: 'Your home, organized.',
        theme_color: '#516641',
        background_color: '#FDFDFB',
        display: 'standalone',
        icons: [
          { src: '/icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: '/icon-512.png', sizes: '512x512', type: 'image/png' },
        ],
      },
    }),
  ],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    allowedHosts: ['localhost', 'nestodev.intrareto.com'],
    proxy: {
      // Docker service name by default; set API_PROXY_TARGET to run outside Docker
      '/api': process.env.API_PROXY_TARGET || 'http://backend:8000',
      '/mcp': process.env.API_PROXY_TARGET || 'http://backend:8000',
    },
  },
})
