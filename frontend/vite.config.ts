import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  // Importing from 'vitest' in a test fails on Windows when the drive letter of the working
  // directory is lower case, as in VS Code's terminal.
  test: { globals: true, include: ['src/**/*.test.ts'] },
  server: {
    // The API serves the built app itself in production, so both always share one origin.
    proxy: { '/api': process.env.API_URL ?? 'http://127.0.0.1:8000' },
  },
})
