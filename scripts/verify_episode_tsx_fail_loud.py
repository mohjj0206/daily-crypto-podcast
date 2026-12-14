#!/usr/bin/env python3
"""無瀏覽器執行真實 episode.tsx 場景設定，證明 fail-loud 仍在。

背景：本機沙盒 Chromium 無法連上 Revideo 的 Vite server（localhost:9000），
且政策禁止下載 Playwright Chromium，因此本地無法跑完整 Revideo render。
本腳本改用 tsc 把 revideo_engine/src/scenes/episode.tsx 轉譯成 CommonJS，
以最小 stub 取代 @revideo/2d 與 @revideo/core，驅動真實的場景 generator：
- 場景設定階段（addCard／addEvidenceCard／各版型分支）是同步執行的純計算，
  超長文案在 wrapForBox（rejectOverflow）／assertCardLinesFit 拋錯，
  不需要瀏覽器也能執行、也能驗證拋錯；
- 動畫（waitFor／all／reveal）以空 generator 代替，不影響設定階段的判定。

用法：
    python3 scripts/verify_episode_tsx_fail_loud.py [payload.json ...]
    python3 scripts/verify_episode_tsx_fail_loud.py --self-test
--self-test 跑內建案例：每種原生版型各一份符合預算（應完成設定）與一份
超長（應拋錯），並印出 JSON 報告；結束碼 0 = 全部符合預期。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EPISODE_TSX = REPO_ROOT / "revideo_engine" / "src" / "scenes" / "episode.tsx"


def _resolve_tsc():
    """找 tsc 的 JS 入口（本腳本以 `node <tsc>` 執行它）。

    舊版寫死 /usr/lib/node_modules/typescript/bin/tsc——該全域安裝不一定
    存在，測試會以 MODULE_NOT_FOUND 誤判 fail-loud 失效。依序找：
    REVIDEO_TSC 環境變數 → revideo_engine 本地安裝 →
    PATH 上的 tsc → 舊全域路徑；都沒有就明說怎麼裝，不讓測試背鍋。
    """
    candidates = []
    env_tsc = os.environ.get("REVIDEO_TSC", "").strip()
    if env_tsc:
        candidates.append(Path(env_tsc))
    candidates.append(
        REPO_ROOT / "revideo_engine" / "node_modules" / "typescript" / "bin" / "tsc"
    )
    which_tsc = shutil.which("tsc")
    if which_tsc:
        candidates.append(Path(which_tsc).resolve())
    candidates.append(Path("/usr/lib/node_modules/typescript/bin/tsc"))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError(
        "找不到 tsc（TypeScript 編譯器）：請先安裝，例如 "
        "`npm install -g typescript`，或設定 REVIDEO_TSC 指向 tsc 入口"
    )


TSC = _resolve_tsc()

STUB_2D_INDEX = """\
// Test stub: enough of @revideo/2d to execute episode.tsx scene setup headlessly.
function makeNode() {
  return new Proxy(function () {}, {
    get: (_t, prop) => {
      if (prop === Symbol.toPrimitive) return undefined;
      return (..._args) => ({});
    },
    apply: () => ({}),
  });
}
function createRef() {
  const node = makeNode();
  return () => node;
}
function makeScene2D(name, fn) {
  globalThis.__capturedSceneFn = fn;
  return {name, fn};
}
class Fake { constructor(_props) { return {}; } }
module.exports = {
  Circle: Fake, Img: Fake, Rect: Fake, Txt: Fake, Video: Fake,
  makeScene2D, createRef,
};
"""

STUB_JSX_RUNTIME = """\
function jsx(type, props, _key) { return {type, props: props || {}}; }
function jsxs(type, props, _key) { return {type, props: props || {}}; }
const Fragment = Symbol('Fragment');
module.exports = {jsx, jsxs, Fragment};
"""

STUB_CORE_INDEX = """\
// Test stub: enough of @revideo/core to drive episode.tsx scene setup headlessly.
function createRef() {
  const node = new Proxy(function () {}, {
    get: (_t, prop) => {
      if (prop === Symbol.toPrimitive) return undefined;
      return (..._args) => ({});
    },
    apply: () => ({}),
  });
  return () => node;
}
function useScene() {
  return {variables: {get: (key, def) => () => (globalThis.__sceneVariables || {})[key] ?? def}};
}
function waitFor(_s) { return (function* () {})(); }
function all(..._jobs) { return (function* () {})(); }
module.exports = {all, createRef, waitFor, useScene};
"""

DRIVER_CJS = """\
// Drive the real transpiled episode.tsx scene setup headlessly (no browser).
// Usage: node driver.cjs <transpiled-episode.js> <payload.json>
// Exit 0 + {"ok": true} when setup completes; exit 2 + {"ok": false, "error": ...}
// when the scene throws (e.g. over-budget copy).
const fs = require('fs');
const [episodePath, payloadPath] = process.argv.slice(2);
const payload = JSON.parse(fs.readFileSync(payloadPath, 'utf8'));
globalThis.__sceneVariables = {
  scene: payload.scene || {},
  duration: Number(payload.duration || 2),
};
require(episodePath);
const fn = globalThis.__capturedSceneFn;
if (typeof fn !== 'function') {
  console.log(JSON.stringify({ok: false, error: 'scene function was not captured'}));
  process.exit(2);
}
const view = {fill() {}, add() {}};
const gen = fn(view);
try {
  let step = gen.next();
  let guard = 0;
  while (!step.done && guard < 10000) {
    step = gen.next();
    guard++;
  }
  console.log(JSON.stringify({ok: true, steps: guard}));
  process.exit(0);
} catch (error) {
  console.log(JSON.stringify({ok: false, error: String((error && error.message) || error)}));
  process.exit(2);
}
"""


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def build_harness(workdir):
    """轉譯 episode.tsx 並備好 stub＋driver；回傳 (transpiled_js, driver_js, node_modules)。"""
    workdir = Path(workdir)
    modules = workdir / "node_modules"
    _write(modules / "@revideo" / "2d" / "package.json",
           '{"name": "@revideo/2d", "version": "0.0.0-stub", "main": "lib/index.js"}')
    _write(modules / "@revideo" / "2d" / "lib" / "index.js", STUB_2D_INDEX)
    _write(modules / "@revideo" / "2d" / "lib" / "jsx-runtime.js", STUB_JSX_RUNTIME)
    _write(modules / "@revideo" / "2d" / "lib" / "jsx-dev-runtime.js",
           "module.exports = require('./jsx-runtime.js');\n")
    _write(modules / "@revideo" / "core" / "package.json",
           '{"name": "@revideo/core", "version": "0.0.0-stub", "main": "index.js"}')
    _write(modules / "@revideo" / "core" / "index.js", STUB_CORE_INDEX)
    _write(workdir / "driver.cjs", DRIVER_CJS)
    outdir = workdir / "out"
    outdir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["node", TSC, str(EPISODE_TSX), "--outDir", str(outdir),
         "--module", "commonjs", "--target", "es2022",
         "--jsx", "react-jsx", "--jsxImportSource", "@revideo/2d/lib",
         "--moduleResolution", "node", "--skipLibCheck", "--noResolve"],
        capture_output=True, text=True, timeout=120,
    )
    transpiled = outdir / "episode.js"
    if not transpiled.is_file():
        raise RuntimeError("tsc 未產出 episode.js：" + (result.stderr or result.stdout))
    return transpiled, workdir / "driver.cjs", modules


def run_payload(transpiled, driver, modules, payload):
    """驅動一份 payload；回傳 (ok, info_dict)。"""
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", suffix=".json", delete=False
    ) as handle:
        json.dump(payload, handle, ensure_ascii=False)
        payload_path = handle.name
    try:
        env = dict(os.environ)
        env["NODE_PATH"] = str(modules)
        result = subprocess.run(
            ["node", str(driver), str(transpiled), payload_path],
            capture_output=True, text=True, timeout=60, env=env,
        )
        try:
            info = json.loads(result.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            info = {"ok": False, "error": result.stdout + result.stderr}
        return bool(info.get("ok")), info
    finally:
        os.unlink(payload_path)


def _scene(**overrides):
    base = {
        "title": "測試標題", "layout": "evidence", "mediaRole": "native",
        "body": "測試內文。",
    }
    base.update(overrides)
    return {"scene": base, "duration": 2}


def self_test_cases():
    """(名稱, payload, 預期 ok)：每種原生版型各一份符合預算＋一份超長。"""
    long_quote = "這是一段用來驗證 Evidence 引文自動換行與文字區域配置的內容。" * 3
    fit_quote = "比特幣ETF終結六週流出，資金重新回流市場。"
    cases = [
        ("evidence_fit", _scene(
            quote=fit_quote, source="公開資料",
            supporting=[{"detail": "單週淨流入約5.71億美元"}, {"detail": "資金連續六週流出後轉正"}],
        ), True),
        ("evidence_quote_overflow", _scene(
            quote=long_quote, source="公開資料",
            supporting=[{"detail": "單週淨流入約5.71億美元"}],
        ), False),
        ("evidence_support_overflow", _scene(
            quote=fit_quote, source="公開資料",
            supporting=[{"detail": "第一項非常長的佐證資料內容需要很多字"},
                        {"detail": "第二項非常長的佐證資料內容需要很多字"},
                        {"detail": "第三項非常長的佐證資料內容需要很多字"},
                        {"detail": "第四項非常長的佐證資料內容需要很多字"}],
        ), False),
        ("comparison_fit", _scene(
            layout="comparison", leftTitle="支持因素", left=["資金回流市場", "ETF淨流入轉正"],
            rightTitle="限制與風險", right=["短線量能未跟上", "波動仍大"],
        ), True),
        ("comparison_overflow", _scene(
            layout="comparison", leftTitle="支持因素",
            left=["這是一項非常長的支持因素說明需要很多字才能講完",
                  "這是第二項非常長的支持因素說明也需要很多字",
                  "這是第三項非常長的支持因素說明也需要很多字"],
            rightTitle="限制與風險", right=["短線量能未跟上"],
        ), False),
        ("process_fit", _scene(
            layout="process_flow",
            steps=[{"label": "研究", "detail": "來源與證據"},
                   {"label": "分析", "detail": "機制與數據"},
                   {"label": "結論", "detail": "可驗證的影響"}],
        ), True),
        ("process_overflow", _scene(
            layout="process_flow",
            steps=[{"label": "研究", "detail": "這是一段非常長的步驟說明需要很多字才能講完"},
                   {"label": "分析", "detail": "機制與數據"},
                   {"label": "結論", "detail": "可驗證的影響"},
                   {"label": "追蹤", "detail": "持續觀察"}],
        ), False),
        ("metric_fit", _scene(
            layout="metric_spotlight",
            cards=[{"label": "恐懼貪婪指數", "value": "7", "detail": "滿分 100"}],
        ), True),
        ("metric_sub_overflow", _scene(
            layout="metric_spotlight",
            cards=[{"label": "這是一個非常長的指標標籤需要很多字",
                    "value": "7",
                    "detail": "這是一段非常長的指標補充說明需要很多字才能講完"}],
        ), False),
        ("timeline_fit", _scene(
            layout="timeline",
            events=[{"time": "7月", "label": "資金回流", "detail": "ETF轉正"},
                    {"time": "8月", "label": "量能跟上", "detail": "現貨跟進"}],
        ), True),
        ("timeline_overflow", _scene(
            layout="timeline",
            events=[{"time": "7月", "label": "這是一個非常長的時間軸標籤",
                     "detail": "這是一段非常長的時間軸說明需要很多字"},
                    {"time": "8月", "label": "量能跟上", "detail": "現貨跟進"}],
        ), False),
        ("bar_fit", _scene(
            layout="bar_comparison",
            chart={"unit": "US$B", "points": [
                {"label": "Ethereum", "value": 120, "display": "120B"},
                {"label": "Tron", "value": 75, "display": "75B"},
            ]},
        ), True),
        ("bar_overflow", _scene(
            layout="bar_comparison",
            chart={"unit": "US$B", "points": [
                {"label": "這是一個非常長的區塊鏈名稱", "value": 120, "display": "120B"},
                {"label": "Tron", "value": 75, "display": "75B"},
            ]},
        ), False),
        ("quote_fit", _scene(
            layout="quote", quote="比特幣ETF終結六週流出，資金重新回流市場。",
            source="公開資料",
        ), True),
        ("quote_overflow", _scene(
            layout="quote",
            quote="這是一段非常長的引言內容需要很多字才能講完而且還要更長一點才會超過兩行上限再加幾個字而且還要更長一點才會超過兩行上限再加幾個字",
            source="公開資料",
        ), False),
    ]
    return cases


def main(argv):
    if "--self-test" in argv:
        cases = self_test_cases()
        results = []
        with tempfile.TemporaryDirectory(prefix="revideo-fail-loud-") as tmp:
            transpiled, driver, modules = build_harness(tmp)
            for name, payload, expected_ok in cases:
                ok, info = run_payload(transpiled, driver, modules, payload)
                passed = ok == expected_ok
                results.append({"case": name, "expected_ok": expected_ok,
                                "actual_ok": ok, "passed": passed, "info": info})
                print(("PASS " if passed else "FAIL ") + name
                      + " (expected_ok=" + str(expected_ok)
                      + ", actual_ok=" + str(ok) + ") " + json.dumps(info, ensure_ascii=False))
        failed = [row for row in results if not row["passed"]]
        print(f"{len(results) - len(failed)}/{len(results)} cases passed")
        return 1 if failed else 0
    payloads = [arg for arg in argv[1:] if not arg.startswith("-")]
    if not payloads:
        print("用法：verify_episode_tsx_fail_loud.py [--self-test] [payload.json ...]")
        return 2
    with tempfile.TemporaryDirectory(prefix="revideo-fail-loud-") as tmp:
        transpiled, driver, modules = build_harness(tmp)
        failed = 0
        for path in payloads:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            ok, info = run_payload(transpiled, driver, modules, payload)
            print(path + ": " + json.dumps({"ok": ok, **info}, ensure_ascii=False))
            failed += 0 if ok else 1
        return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
