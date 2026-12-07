import {defineConfig} from 'vite';
import revideo from '@revideo/vite-plugin';

export default defineConfig({
  plugins: [revideo()],
  server: {host: '127.0.0.1', port: 9000, strictPort: false},
});
