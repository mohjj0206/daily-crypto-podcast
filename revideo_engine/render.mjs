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
  // pipe: true：Puppeteer 預設用 --remote-debugging-port 連瀏覽器；Hatch
  // 沙箱 Chromium 沒有對外網路，必須改走 pipe（Playwright 本來就用 pipe）。
  // 標準 Chromium 也支援 pipe，CI 不受影響。
  const puppeteer = {args: ['--no-sandbox', '--disable-dev-shm-usage'], pipe: true};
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
      // renderVideo owns the Vite server lifecycle. Pass the optimizer settings
      // through its supported inline config instead of relying on Vite to find
      // a config file from a package-relative cwd. The ?scene virtual module is
      // transformed by Revideo after startup; automatic discovery at that point
      // triggers a late optimize/reload and invalidates the active scene context.
      viteConfig: {
        optimizeDeps: {
          noDiscovery: true,
          include: [
            '@revideo/core',
            '@revideo/2d',
            '@revideo/2d/lib/jsx-dev-runtime',
            '@revideo/renderer',
          ],
        },
      },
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
  // 失敗時立刻退出：Vite server 會讓 event loop 繼續活著，否則呼叫端
  // 要等到自己的 timeout（240s）才會發現渲染早就失敗了。
  process.exit(1);
});
