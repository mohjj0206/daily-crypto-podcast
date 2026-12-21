#!/usr/bin/env node
/**
 * Opt-in Cycle 6 (v2.6) evolution-template renderer (loads scenes_evolution_v6.html). Copy of render_html_v2.mjs; production renderer untouched.
 * Works identically on local Linux boxes and GitHub Actions Ubuntu runners.
 *
 * Usage:
 *   node render_html_v2.mjs <manifest.json> <timeline.json> [sprite_dir]
 */
import fs from "node:fs";
import path from "node:path";
import { spawn, execSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const manifestPath = process.argv[2];
const timelinePath = process.argv[3];
const spriteDir = process.argv[4] || path.resolve(__dirname, "../assets/vtuber_v2");

if (!manifestPath || !timelinePath) {
  console.error("Usage: node render_html_v2.mjs <manifest.json> <timeline.json> [sprite_dir]");
  process.exit(1);
}

const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf-8"));
const timeline = JSON.parse(fs.readFileSync(timelinePath, "utf-8"));
const FPS = timeline.fps || 30;
const PORT = 9420 + Math.floor(Math.random() * 400);
const htmlPath = path.resolve(__dirname, "scenes_evolution_v6.html");

function findChrome() {
  if (process.env.CHROME_BIN && fs.existsSync(process.env.CHROME_BIN)) return process.env.CHROME_BIN;
  for (const bin of ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"]) {
    try {
      const p = execSync("which " + bin, { stdio: ["ignore", "pipe", "ignore"] }).toString().trim();
      if (p) return p;
    } catch {}
  }
  throw new Error("No Chrome/Chromium binary found. Set CHROME_BIN or install google-chrome/chromium.");
}

const chromeBin = findChrome();
const chrome = spawn(chromeBin, [
  "--headless=new",
  "--disable-gpu",
  "--no-sandbox",
  "--disable-dev-shm-usage",
  "--window-size=1920,1080",
  "--allow-file-access-from-files",
  "--remote-debugging-port=" + PORT,
  "file://" + htmlPath,
], { stdio: "ignore" });

async function waitForChrome() {
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch("http://127.0.0.1:" + PORT + "/json/list");
      const tabs = await r.json();
      const page = tabs.find(t => t.type === "page" && t.webSocketDebuggerUrl);
      if (page) return page.webSocketDebuggerUrl;
    } catch {}
    await new Promise(r => setTimeout(r, 150));
  }
  throw new Error("Chrome CDP timeout on port " + PORT);
}

class CDP {
  constructor(url) {
    this.id = 0;
    this.pending = new Map();
    this.ws = new WebSocket(url);
    this.ready = new Promise((res, rej) => {
      this.ws.addEventListener("open", res);
      this.ws.addEventListener("error", rej);
    });
    this.ws.addEventListener("message", ev => {
      const msg = JSON.parse(ev.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { res, rej } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) rej(new Error(JSON.stringify(msg.error)));
        else res(msg.result);
      }
    });
  }
  send(method, params = {}) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((res, rej) => this.pending.set(id, { res, rej }));
  }
  close() { try { this.ws.close(); } catch {} }
}

async function run() {
  const wsUrl = await waitForChrome();
  const cdp = new CDP(wsUrl);
  await cdp.ready;

  const spriteUrl = "file://" + path.resolve(spriteDir);
  await cdp.send("Runtime.evaluate", {
    expression:
      "window.SPRITE_BASE_URL = " + JSON.stringify(spriteUrl) + ";" +
      "window.TIMELINE = " + JSON.stringify(timeline) + ";" +
      "window.initEngine ? window.initEngine() : Promise.resolve();",
    awaitPromise: true,
  });

  for (const job of manifest) {
    if (job.params && job.params.photo_url) {
      await cdp.send("Runtime.evaluate", {
        expression: "window.preloadImage ? window.preloadImage(" + JSON.stringify(job.params.photo_url) + ") : Promise.resolve()",
        awaitPromise: true,
      });
    }
    const totalFrames = Math.max(1, Math.round(job.dur * FPS));
    const ff = spawn("ffmpeg", [
      "-y", "-v", "error", "-f", "image2pipe", "-vcodec", "mjpeg", "-r", String(FPS), "-i", "-",
      "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
      job.out,
    ], { stdio: ["pipe", "ignore", "inherit"] });

    for (let f = 0; f < totalFrames; f++) {
      const localT = f / FPS;
      const globalT = (job.start || 0) + localT;
      const expr = "window.renderFrameJpeg(" +
        JSON.stringify(job.scene) + "," +
        localT.toFixed(4) + "," +
        globalT.toFixed(4) + "," +
        JSON.stringify(job.params || {}) + ")";
      const res = await cdp.send("Runtime.evaluate", { expression: expr, returnByValue: true });
      const b64 = res.result && res.result.value;
      if (!b64) throw new Error("Empty frame on " + job.scene + " f=" + f);
      const buf = Buffer.from(b64, "base64");
      if (!ff.stdin.write(buf)) {
        await new Promise(r => ff.stdin.once("drain", r));
      }
    }
    ff.stdin.end();
    await new Promise((res, rej) => ff.on("close", code => code === 0 ? res() : rej(new Error("ffmpeg exit " + code))));
    console.log("Rendered 30fps:", job.scene, "->", path.basename(job.out), totalFrames + "f");
  }
  cdp.close();
  chrome.kill("SIGKILL");
}

run().catch(err => {
  console.error(err);
  chrome.kill("SIGKILL");
  process.exit(1);
});
