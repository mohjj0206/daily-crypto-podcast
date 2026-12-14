import fs from 'node:fs';
import crypto from 'node:crypto';
import path from 'node:path';
import {renderVideo} from '@revideo/renderer';

process.env.DISABLE_TELEMETRY = 'true';

// Hatch 映像 Chromium（Muse Browser）啟動時需要 WebGL 網域政策旗標
// （--hatch-webgl-allowed-domains-file＋sha256），否則瀏覽器在啟動時直接
// 退出（Target closed）；沙盒 wrapper 會自行注入，映像 Chromium 直接啟動時
// 要由呼叫端補上。政策檔不存在時（例如 CI 的 Playwright Chromium）回傳空陣列。
function webglPolicyArgs() {
  const policyFile = '/var/lib/hatch-browser/rootfs-base/usr/share/hatch/chromium/webgl-allowed-domains.txt';
  try {
    const content = fs.readFileSync(policyFile);
    const sha256 = crypto.createHash('sha256').update(content).digest('hex');
    return [
      `--hatch-webgl-allowed-domains-file=${policyFile}`,
      `--hatch-webgl-allowed-domains-sha256=${sha256}`,
    ];
  } catch {
    return [];
  }
}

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
  // Hatch 沙盒 Chromium 沒有對外網路，Puppeteer 預設的 --remote-debugging-port
  // 連不上，必須走 pipe（Playwright 預設就是 pipe，Puppeteer 不是）。
  // （註：映像 Chromium 的 Local Network Access 導覽檢查曾試圖以
  // --disable-features 關掉，實測無效——此版將檢查寫死，about:blank →
  // localhost 導覽仍被擋；本機渲染因此仍受環境限制，見 drill 測試註解。
  // 這裡不留無效旗標。）
  const puppeteer = {
    args: ['--no-sandbox', '--disable-dev-shm-usage', ...webglPolicyArgs()],
    pipe: true,
  };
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
        // 降級演練環境修復（第六輪）：Vite 預設把 localhost 綁到 ::1，
        // Chromium 的 http://localhost:9000 卻連 127.0.0.1、拿不到回退，
        // 雙堆疊錯開導致 net::ERR_CONNECTION_REFUSED、渲染在 goto 就失敗。
        // host 綁 '::'（雙堆疊：同時接受 ::1 與 127.0.0.1 的連線），兩端
        // 走哪個位址都通；CI 上同樣雙堆疊，行為不變。
        server: {host: '::'},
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
  process.exitCode = 1;
});
