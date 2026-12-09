/** Records the demo video: the built UI against the real backend with the scripted mock
 * provider (no API keys), at 1920×1080 and a human pace. Not part of CI.
 * Run: `npm run video` (builds, records, converts to MP4 in video/out/). */
import { defineConfig } from '@playwright/test'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const PORT = 8011
const SIZE = { width: 1920, height: 1080 }
const workspace = mkdtempSync(join(tmpdir(), 'cadfactory-video-'))

export default defineConfig({
  testDir: 'video',
  testMatch: '*.video.ts',
  outputDir: 'video/test-results',
  timeout: 30 * 60_000,
  expect: { timeout: 60_000 },
  retries: 0,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: SIZE,
    deviceScaleFactor: 1,
    video: { mode: 'on', size: SIZE },
    launchOptions: { args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] },
  },
  webServer: {
    command: `uv run uvicorn app.main:app --port ${PORT}`,
    cwd: '../backend',
    url: `http://127.0.0.1:${PORT}/api/health`,
    timeout: 180_000,
    reuseExistingServer: false,
    env: {
      LLM_PROVIDER: 'mock',
      MOCK_SPEED: process.env.MOCK_SPEED ?? '1.5', // agents think and type at a watchable pace
      WORKSPACE_DIR: workspace,
      OPENAI_API_KEY: '',
      ANTHROPIC_API_KEY: '',
    },
  },
})
