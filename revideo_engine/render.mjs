import fs from 'node:fs';
import path from 'node:path';
import {renderVideo} from '@revideo/renderer';

process.env.DISABLE_TELEMETRY = 'true';

async function main() {
  const inputPath = process.argv[2];
  if (!inputPath) throw new Error('Usage: node render.mjs <scene-payload.json>');
  const payload = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
  const duration = Math.max(1 / 30, Number(payload.duration || 12));
  const output = path.resolve(payload.output);
  // renderVideo resolves outDir relative to its project cwd; keep it relative
  // so its own cleanup and final mux target the same directory.
  const outputDir = path.relative(process.cwd(), path.dirname(output)) || '.';
  const outputFile = path.basename(output);
  const puppeteer = {args: ['--no-sandbox', '--disable-dev-shm-usage']};
  if (payload.chromium) puppeteer.executablePath = payload.chromium;
  const result = await renderVideo({
    projectFile: './src/project.ts',
    variables: {scene: payload.scene || {}, duration},
    settings: {
      outFile: outputFile,
      outDir: outputDir,
      workers: 1,
      logProgress: true,
      projectSettings: {
        range: [0, duration],
        size: {x: 1920, y: 1080},
        background: '#080b12',
      },
      puppeteer,
      ffmpeg: {ffmpegPath: 'ffmpeg', ffprobePath: 'ffprobe', ffmpegLogLevel: 'error'},
    },
  });
  if (!fs.existsSync(output) || fs.statSync(output).size < 1024) {
    throw new Error('Revideo returned without a valid MP4: ' + String(result));
  }
  process.stdout.write('[REVIDEO_RENDER_OK] ' + output + '\n');
}

main().catch(error => {
  process.stderr.write('[REVIDEO_RENDER_FAILED] ' + (error?.stack || error) + '\n');
  process.exitCode = 1;
});
