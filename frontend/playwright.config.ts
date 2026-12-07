/** End-to-end tests: the built UI against the real backend with the scripted mock provider
 * (no API keys). Build first: `npm run build && npm run e2e`. */
import { defineConfig } from '@playwright/test'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const PORT = 8010
// a fresh design workspace per test session, outside the repo
const workspace = mkdtempSync(join(tmpdir(), 'cadfactory-e2e-'))

export default defineConfig({
  testDir: 'e2e',
  timeout: 10 * 60_000, // the scripted demo builds real CAD parts
  expect: { timeout: 30_000 },
  retries: 0,
  workers: 1, // specs would share one backend
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 1600, height: 950 },
    // WebGL without a GPU
    launchOptions: { args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: `uv run uvicorn app.main:app --port ${PORT}`,
    cwd: '../backend',
    url: `http://127.0.0.1:${PORT}/api/health`,
    timeout: 180_000,
    reuseExistingServer: false,
    env: {
      LLM_PROVIDER: 'mock',
      MOCK_SPEED: '2', // the scripted agents' pacing (thinking, typing), not the CAD builds
      WORKSPACE_DIR: workspace,
      OPENAI_API_KEY: '',
      ANTHROPIC_API_KEY: '',
    },
  },
})
