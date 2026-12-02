import react from '@vitejs/plugin-react';
import {defineConfig} from 'vitest/config';

const INTERFACE_SERVED_BY_PYTHON = 'http://127.0.0.1:8765';
const BUILT_INTO_THE_PACKAGE = '../src/virtual_uav_camera/page';

export default defineConfig({
  plugins: [react()],
  build: {outDir: BUILT_INTO_THE_PACKAGE, emptyOutDir: true},
  server: {proxy: {'/api': INTERFACE_SERVED_BY_PYTHON}},
  test: {
    environment: 'jsdom',
    setupFiles: ['src/__tests__/a-pretend-browser.ts'],
    restoreMocks: true,
    unstubGlobals: true,
  },
});
