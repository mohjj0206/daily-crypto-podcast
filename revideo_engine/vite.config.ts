import { defineConfig } from 'vite';

// Revideo starts its headless Chromium session immediately after the Vite
// project server is ready. Letting Vite discover dependencies on first browser
// request causes an optimization reload while the scene is running, which
// invalidates Revideo's scene context ("scene is not available").
// Pre-bundle the exact runtime entry points before the renderer opens Chromium.
export default defineConfig({
  optimizeDeps: {
    include: [
      '@revideo/2d',
      '@revideo/2d/lib/jsx-dev-runtime',
      '@revideo/renderer/lib/client/render',
    ],
  },
});
