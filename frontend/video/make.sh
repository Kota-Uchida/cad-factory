#!/usr/bin/env bash
# Record the demo video and convert it to MP4: video/out/cadfactory-demo.mp4 (+ the raw .webm).
# Needs ffmpeg. MOCK_SPEED (default 1.5) sets how fast the scripted agents think and type.
set -euo pipefail
cd "$(dirname "$0")/.."
npm run build
rm -rf video/test-results
npx playwright test -c playwright.video.config.ts
webm=$(find video/test-results -name '*.webm' | head -n 1)
mkdir -p video/out
cp "$webm" video/out/cadfactory-demo.webm
ffmpeg -y -loglevel error -i "$webm" -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p \
  -movflags +faststart video/out/cadfactory-demo.mp4
echo "video/out/cadfactory-demo.mp4"
