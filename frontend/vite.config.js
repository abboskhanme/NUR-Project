import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';
export default defineConfig({
    plugins: [react()],
    resolve: {
        alias: {
            '@': path.resolve(__dirname, './src'),
        },
    },
    server: {
        port: 5173,
        host: true,
        // Windows + Docker'da fayl o'zgarishlarini sezish uchun polling
        watch: {
            usePolling: true,
            interval: 1000,
            binaryInterval: 3000,
            ignored: ['**/node_modules/**', '**/dist/**', '**/.git/**'],
        },
        proxy: {
            '/api': {
                // Docker: VITE_PROXY_TARGET=http://backend:8000 — the browser then calls
                // the same origin (/api/v1), so a phone/tablet on the Wi-Fi works too.
                target: process.env.VITE_PROXY_TARGET || 'http://localhost:8000',
                changeOrigin: true,
            },
        },
    },
});
