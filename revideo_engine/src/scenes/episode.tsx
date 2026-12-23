import {
  Circle,
  Img,
  Rect,
  Txt,
  Video,
  makeScene2D,
} from '@revideo/2d';
import {
  all,
  createRef,
  waitFor,
  useScene,
} from '@revideo/core';

type VisualItem = {label?: string; value?: string; detail?: string; title?: string; time?: string; date?: string};
type ChartPoint = {label?: string; value?: number; display?: string};
// 文字疊層計畫由 Python（media/slide_overlay_plan.py）產生：文字已依字寬換行、
// 已決定字級與位置，並附上每個區塊的出現／變暗時間。這裡只負責照計畫繪製，
// 版面遙測驗證的也是同一份計畫，因此「畫出來的」與「檢查的」不會不一致。
type OverlayKey = [number, number];
type OverlayRect = {
  id?: string; x: number; y: number; width: number; height: number;
  radius?: number; fill: string; stroke?: string; lineWidth?: number; keys?: OverlayKey[];
  sweep?: boolean; progressSweep?: boolean;
};
type OverlayText = {
  id?: string; kind?: string; text: string; x: number; y: number; width: number; height: number;
  fontSize: number; fontWeight?: number; lineHeight?: number; fill?: string;
  align?: 'left' | 'center' | 'right'; slide?: number; keys?: OverlayKey[];
};
type OverlayTheme = {
  role?: string; accent?: string; accentSoft?: string; glow?: string; badge?: string;
};
type OverlayHeroMetric = {
  value: string; label?: string;
};
type OverlayAmbientFocal = {
  badge?: string; headline?: string; metricValue?: string; metricLabel?: string;
  accent?: string; accentSoft?: string;
};
type OverlayPlan = {
  mode?: string;
  composition?: string;
  fadeSeconds?: number;
  theme?: OverlayTheme;
  heroMetric?: OverlayHeroMetric | null;
  ambientFocal?: OverlayAmbientFocal | null;
  cinematicScrim?: boolean;
  cornerBrackets?: boolean;
  mediaFrame?: {x: number; y: number; width: number; height: number; framed?: boolean} | null;
  manualPanel?: {
    x: number; y: number; width: number; height: number; mediaWidth: number; mediaHeight: number;
    radius?: number; opacity?: number; framed?: boolean;
  } | null;
  masks?: OverlayRect[];
  rects?: OverlayRect[];
  texts?: OverlayText[];
};
type ManualWindow = {start?: number; end?: number; motion?: string};
type ScenePayload = {
  title?: string;
  body?: string;
  layout?: string;
  role?: string;
  source?: string;
  quote?: string;
  media?: string;
  mediaType?: 'video' | 'image';
  mediaRole?: 'broll' | 'chart' | 'notebooklm' | 'native' | 'book_manual';
  mediaComposition?: 'full_bleed' | 'split_left' | 'split_right' | 'top_band' | 'inset' | 'lower_band';
  motion?: string;
  visualBeat?: string;
  revealMotion?: string;
  cards?: VisualItem[];
  chart?: {unit?: string; points?: ChartPoint[]};
  steps?: VisualItem[];
  events?: VisualItem[];
  left?: string[];
  right?: string[];
  leftTitle?: string;
  rightTitle?: string;
  supporting?: VisualItem[];
  revealTimestamps?: number[];
  manualMediaStart?: number;
  manualMediaDuration?: number;
  manualMediaPosition?: 'left' | 'right' | 'left_wide' | 'right_wide' | 'full_background' | 'full_overlay';
  manualMediaMotion?: string;
  manualMediaFit?: 'contain' | 'cover';
  manualWindows?: ManualWindow[];
  manualGapFill?: boolean;
  // 亮底卡片（第五輪亮度修復）：原生文字場景（mediaRole === 'native'）
  // 沒有 B-roll，卡片用較亮底色 #3a4f6e 取代深色卡片，平均亮度拉回 40 以上。
  brightCard?: boolean;
  overlay?: OverlayPlan | null;
  // 簡報技巧（media/revideo_renderer._technique_payload 依內容+歷史
  // 罰分選）：2026-12-23 早上審計前 payload 帶了但 TSX 從未讀，
  // 選了畫不出來。chartType 決定原生數據幕的繪製分支，
  // overlayTechniques 決定強調色。
  technique?: {combo?: string; chartType?: string; layout?: string;
    overlayTechniques?: string[]};
};
// Rect 與 Txt 都具備的動畫介面；用結構型別避免聯集型別無法呼叫 signal 的問題。
type TimingFn = (value: number) => number;
type Fadable = {
  opacity: (value: number, seconds: number, timing?: TimingFn) => any;
  y: (value: number, seconds: number, timing?: TimingFn) => any;
  scale?: (value: number | [number, number], seconds: number, timing?: TimingFn) => any;
};

// 純數學緩動函式：零外部匯入相依，讓標題、卡片、圖表與轉場具備電影級彈性與節奏感。
const linear: TimingFn = (value: number) => value;
const easeOutCubic: TimingFn = (value: number) => 1 - Math.pow(1 - value, 3);
const easeOutBack: TimingFn = (value: number) => {
  const c1 = 1.35;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(value - 1, 3) + c1 * Math.pow(value - 1, 2);
};

const clean = (value: unknown, max = 180): string =>
  String(value ?? '').replace(/\s+/g, ' ').trim().slice(0, max);

// Revideo canvas textWrap does not reliably break long CJK runs without spaces.
// Wrap by glyph-width budget before creating Txt nodes, not after clipping.
const wrapForBox = (value: unknown, width: number, fontSize: number, maxLines: number, rejectOverflow = false): string => {
  const source = String(value ?? '').replace(/\r/g, '').trim();
  if (!source) return '';
  const maxWidth = Math.max(fontSize * 4, width - fontSize * 1.5);
  // 全形標點與假名也是全形寬度；只把漢字當全形會低估行寬而溢出文字框。
  const glyphWidth = (char: string): number => /[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]/.test(char)
    ? fontSize * 1.04 : /[MW@#%]/.test(char) ? fontSize * 0.9
      : /[A-Z0-9]/.test(char) ? fontSize * 0.64 : fontSize * 0.56;
  const lines: string[] = [];
  for (const paragraph of source.split(/\n+/)) {
    let line = ''; let used = 0;
    for (const char of Array.from(paragraph)) {
      const next = glyphWidth(char);
      if (line && used + next > maxWidth) { lines.push(line); line = char; used = next; }
      else { line += char; used += next; }
    }
    if (line) lines.push(line);
  }
  if (lines.length > maxLines) {
    if (rejectOverflow) {
      throw new Error('文字超出可用行數：' + lines.length + ' 行 > ' + maxLines + ' 行');
    }
    const clipped = lines.slice(0, maxLines);
    clipped[maxLines - 1] = clipped[maxLines - 1].replace(/[，、；：,;:]?$/, '…');
    return clipped.join('\n');
  }
  return lines.join('\n');
};
const cleanLines = (values: unknown[], max = 90): string =>
  values.map(value => clean(value, max)).filter(Boolean).join('\n');
 
// 原生卡片內文下限（Daily 驗收 item 6）：所有卡片內文不得小於 42px。
// 舊版用「字越長字越小」的縮小擬合把內文壓到 26–30px，成品幀實測只有 30px
// （run 49093969374）；且 telemetry 的 <26px 門檻讓 30px 被認證為合格。
// 新版改為「42px 下限＋版式重排」：字級固定 42px、卡片加高、行數設上限，
// 超長文案拋錯（與 evidence 卡既有的 rejectOverflow 一致），由計畫層縮短文案，
// 不再靜靜縮小字級或截斷。行數預算（42px、行距 1.48）：
//   addCard：標題 ≤2 行、內文 ≤4 行、合計 ≤5 行；卡片高 470px。
//   evidence 內文 ≤5 行；卡片高 500px。timeline ≤3 行。bar 軸標籤 ≤2 行。
//   metric KPI 說明 ≤4 行。
//   其餘文字一律 fail-loud，不靜靜縮小或截斷：原生標題列／fallback 標題／
//   Ambient 焦點標題與說明皆以 wrapForBox rejectOverflow 排版；chartAxisLabel
//   不再截到 11 字；metric KPI 的數值／標籤／說明與預設引言卡的來源只留
//   1000 字防呆 bound，行數預算負責拋錯。Plan 層預算見
//   media/card_text_budget.py——超長文案要在生成／切分／驗證時被攔下，
//   不要走到 render 才在這裡 throw。
const MIN_BODY_FONT_PX = 42;
// Badge 字級（第七輪小修）：42px 名義字級的 CJK 墨高實測約 38–39px，
// 低於 42px 驗收下限；badge 拉到 46px（墨高約 42–43px），框同步放大。
const BADGE_FONT_PX = 46;
const CARD_HEADING_MAX_LINES = 2;
const CARD_DETAIL_MAX_LINES = 4;
const CARD_TOTAL_MAX_LINES = 5;

// 卡片行數預算檢查：超出就拋錯，讓計畫層縮短文案，
// 而不是在成品幀上縮小字級或截斷（驗收 item 6）。
const assertCardLinesFit = (cardName: string, headingLines: number, detailLines: number): void => {
  if (headingLines > CARD_HEADING_MAX_LINES || detailLines > CARD_DETAIL_MAX_LINES
    || headingLines + detailLines > CARD_TOTAL_MAX_LINES) {
    throw new Error(
      '卡片文字超出 42px 行數預算：' + cardName + '（標題 ' + headingLines
      + ' 行／內文 ' + detailLines + ' 行；上限標題 2 行、內文 4 行、合計 5 行）',
    );
  }
};

const chartAxisLabel = (value: unknown): string => {
  const label = clean(value, 28);
  const isoDate = label.match(/^\d{4}[-/]([01]\d)[-/]([0-3]\d)$/);
  if (isoDate) return isoDate[1] + '/' + isoDate[2];
  const chineseDate = label.match(/^\d{4}年([01]?\d)月([0-3]?\d)日?$/);
  if (chineseDate) return chineseDate[1].padStart(2, '0') + '/' + chineseDate[2].padStart(2, '0');
  // 不再靜默截到 11 字：超長標籤要由下游 wrapForBox（2 行、rejectOverflow）
  // 拋錯，計畫層縮短，而不是在這裡丟掉內容又假裝排得下。
  return label;
};

// 舊版 payload 沒有 overlay 時的保底：至少把標題正確排在標題列上。
const fallbackOverlay = (title: string, fontSize: number): OverlayPlan => {
  // 超長標題拋錯（與原生標題列一致），不要靜靜截掉。
  const text = wrapForBox(title, 1640, fontSize, 2, true);
  const lineCount = text ? text.split('\n').length : 0;
  return {
    rects: [{x: 0, y: -330, width: 1720, height: 180, radius: 18, fill: 'rgba(5,12,23,0.92)', keys: [[0, 1]]}],
    texts: lineCount ? [{
      id: 'title', kind: 'title', text, x: 0, y: -330, width: 1640,
      height: lineCount * fontSize * 1.3, fontSize, fontWeight: 900, lineHeight: 1.3,
      fill: '#fff4d6', slide: -24, keys: [[0.05, 1]],
    }] : [],
  };
};

export default makeScene2D('幣看深潛動態分鏡', function* (view) {
  const variables = useScene().variables;
  const scene = variables.get<ScenePayload>('scene', {})();
  const duration = Math.max(1 / 30, Number(variables.get<number>('duration', 12)()));
  const sceneLayout = clean(scene.layout || 'evidence', 32).toLowerCase();
  // 技巧真繪製：原生幕且資料齊備時，chartType 映射到對應繪製分支
  // （bar/metric/timeline/process/comparison/evidence），不再永遠
  // 照 scene 寫死的 layout 畫同一種。資料不齊就退回 sceneLayout，
  // 不硬畫空圖。B-roll/圖表圖片幕不套（素材本身即版面）。
  const techniqueChart = clean(scene.technique?.chartType || '', 48).toLowerCase();
  const techniqueLayoutMap: Record<string, string> = {
    bar_compare: 'bar', column_compare: 'bar', waterfall: 'bar',
    mini_bars_array: 'bar', heatmap_tiles: 'bar', ranking_list: 'bar',
    share_bar: 'bar', candlestick: 'bar', line_trend: 'bar',
    area_stack: 'bar', scatter: 'bar', radar: 'bar', funnel: 'bar',
    number_impact: 'metric', bignum_cards: 'metric', gauge_arc: 'metric',
    index_gauge: 'metric', progress_ring: 'metric', thermometer: 'metric',
    price_change: 'metric', donut_share: 'metric', pie_chart: 'metric',
    timeline_events: 'timeline', milestone_steps: 'process',
    flow_arrows: 'process', checklist_card: 'process',
    vs_cards: 'comparison', quote_card: 'evidence',
    headline_card: 'evidence', news_card: 'evidence',
    section_title: 'evidence', full_bigtext: 'evidence',
    countdown_card: 'evidence', translucent_card: 'evidence',
  };
  const techniqueLayout = techniqueLayoutMap[techniqueChart] || '';
  const techniqueDataReady =
    techniqueLayout === 'bar' ? ((scene.chart?.points?.length || 0) >= 2 || (scene.cards?.length || 0) >= 2)
    : techniqueLayout === 'metric' ? (scene.cards?.length || 0) >= 1
    : techniqueLayout === 'timeline' ? ((scene.events?.length || 0) >= 2 || (scene.steps?.length || 0) >= 2)
    : techniqueLayout === 'process' ? ((scene.steps?.length || 0) >= 2 || (scene.events?.length || 0) >= 2)
    : techniqueLayout === 'comparison' ? ((scene.left?.length || 0) >= 1 && (scene.right?.length || 0) >= 1)
    : techniqueLayout === 'evidence';
  const layout = (scene.mediaRole === 'native' && techniqueLayout && techniqueDataReady)
    ? techniqueLayout : sceneLayout;
  const overlayTechnique = clean((scene.technique?.overlayTechniques || [])[0] || '', 64);
  const title = clean(scene.title || '本集重點', 48);
  // 標題字級下限 42px（第五輪）：長標題舊版縮到 36px，是 run 49108840641
  // 實測 28–32px 小字的來源之一。42px × 2 行可容 48 字標題上限。
  const titleFontSize = title.length > 36 ? 42 : title.length > 28 ? 42 : title.length > 18 ? 48 : 58;
  const body = clean(scene.body || scene.quote || '', 220);
  const role = clean(scene.role || 'context', 32);
  const visualBeat = clean(scene.visualBeat || '', 40);
  const revealMotion = clean(scene.revealMotion || layout, 32);
  const titleScaleStart = visualBeat === 'cinematic_hook' ? 1.14
    : visualBeat === 'visual_conflict' ? 1.08
      : visualBeat === 'counterpoint_turn' ? 1.06
        : visualBeat === 'mechanism_reveal' ? 0.92
          : visualBeat === 'evidence_reveal' ? 0.96
            : visualBeat === 'cinematic_payoff' ? 0.88 : 0.94;
  const baseRoleAccent = role === 'tension' || role === 'counterpoint'
    ? '#e77d67'
    : role === 'mechanism' || role === 'evidence'
      ? '#39c6b0'
      : '#e7b65c';
  // overlay 技巧真繪製（強調色輪替）：不同 overlay 技巧給不同強調色，
  // 跨集隨技巧輪替而換色；卡片頂條/柱色/標籤色都吃 roleAccent。
  const overlayAccentPalette = ['#e7b65c', '#39c6b0', '#e77d67', '#7ab8e7', '#b48ce7', '#e78cc0'];
  const roleAccent = overlayTechnique
    ? overlayAccentPalette[[...overlayTechnique].reduce((sum, ch) => sum + ch.charCodeAt(0), 0) % overlayAccentPalette.length]
    : baseRoleAccent;
  // 亮底卡片（brightCard）上的 metric 數值文字色：原金／青／紅在 #3a4f6e
  // 亮底對比不足（金 4.46／青 3.91／紅 2.98，低於 4.5），改用同色系較淺版
  // （金 5.62／青 5.34／紅 5.53）；卡片描邊／頂條仍用原 accent（裝飾，不驗對比）。
  // 與 media/slide_layout_telemetry.py 的 BRIGHT_CARD_TEXT_ACCENTS 同步修改。
  const brightCardValueFill = (accent: string): string =>
    accent === '#e7b65c' ? '#f7cf7d' : accent === '#39c6b0' ? '#7fe0d0' : accent === '#e77d67' ? '#fbc7b8' : accent;
  const isHighImpactBeat = role === 'hook' || role === 'tension' || role === 'counterpoint'
    || visualBeat === 'cinematic_hook' || visualBeat === 'visual_conflict';
  const isManualMedia = scene.mediaRole === 'book_manual';
  // B-roll 與人工素材場景的所有文字都走疊層計畫；原生版型（卡片、圖表）維持原邏輯。
  const isOverlayScene = scene.mediaRole === 'broll' || isManualMedia;
  const overlay: OverlayPlan = isOverlayScene
    ? (scene.overlay && Array.isArray(scene.overlay.texts) ? scene.overlay : fallbackOverlay(title, titleFontSize))
    : {};
  const roleGlow = overlay?.theme?.glow
    || (role === 'tension' || role === 'counterpoint'
      ? 'rgba(231,125,103,0.18)'
      : role === 'mechanism' || role === 'evidence'
        ? 'rgba(57,198,176,0.16)'
        : 'rgba(245,197,107,0.15)');
  const overlayFade = Math.max(0.05, Number(overlay.fadeSeconds || 0.3));
  // 圖表／NotebookLM 圖片場景也需要鏡頭運動（Daily 第六輪動態修復，項目 2）：
  // 舊版 cameraMotion 只對 B-roll 取 scene.motion，圖表場景永遠 'static'，
  // 加上圖表場景標題隱藏、又沒有疊層動畫，整幕 100% 靜止——近靜止 180 秒、
  // 最長 27 秒的主因。chartMotion 取 scene.motion（main_renderer 已用
  // resolve_slide_motion 排掉 static），仍為 static 或未知值時退回
  // slow_zoom_in，絕不讓圖表場景靜止。
  const chartMotionRaw = clean(scene.motion || 'slow_zoom_in', 32);
  const chartMotion = ['slow_zoom_in', 'slow_zoom_out', 'pan_left', 'pan_right', 'pan_up', 'pan_down', 'parallax'].includes(chartMotionRaw)
    ? chartMotionRaw : 'slow_zoom_in';
  const cameraMotion = scene.mediaRole === 'broll' ? clean(scene.motion || 'static', 32)
    : (scene.mediaRole === 'chart' || scene.mediaRole === 'notebooklm') ? chartMotion : 'static';
  const isChartMedia = scene.mediaRole === 'chart' || scene.mediaRole === 'notebooklm';
  // 圖表推鏡上限 1.05（B-roll 是 1.06–1.08）：全幅圖表的座標軸標籤貼近
  // 畫面邊緣（左約 4%），放大再多會把標籤推出框外。
  const chartZoomInScale = 1.05;
  const chartPunchScale = 1.05;
  // 圖表場景恆速來回漂移（第六輪動態修復）：實測純推鏡 1→1.05／15 秒的
  // 相鄰 3 秒像素差只有 1.62（近靜止門檻 2.0）；單向 pan 的總位移固定，
  // 場景越長速度越慢，長場景一樣會被判近靜止。改為恆速 ping-pong 漂移：
  // 振幅 18px、速度 3.5px/s，任何場景長度下相鄰 3 秒位移都約 10.5px。
  // 圖表起始縮放至少 1.02（水平溢出約 19px），漂移不露出框外底色。
  const chartDriftAmp = 18;
  const chartDriftSpeed = 3.5; // px per second
  // 媒體框由疊層計畫依版型決定（全幅、左右分割、上下橫帶），文字欄永遠落在框外或底板上。
  const brollFrame = scene.mediaRole === 'broll' && overlay.mediaFrame
    ? overlay.mediaFrame
    : {x: 0, y: 0, width: 1920, height: 1080, framed: false};
  const mediaInitialScale = isChartMedia
    ? cameraMotion === 'slow_zoom_in' ? 1.02
      : cameraMotion === 'slow_zoom_out' ? 1.05 : 1.035
    : scene.mediaRole === 'broll'
      && ['slow_zoom_out', 'pan_left', 'pan_right', 'pan_up', 'parallax'].includes(cameraMotion)
      ? 1.05 : 1;
  // 圖表漂移從左極端出發（與文末 drift job 的起點一致）。
  const mediaInitialX = isChartMedia ? -chartDriftAmp : 0;
  // 全幅 B-roll 的判定：composition 為 full_bleed 且 media frame 真正蓋滿
  // 整塊畫布才算全幅。偏移的 frame（如 lower_band 下移 167px）不是全幅。
  // （2026-12-13：全幅 B-roll 不再延後到尾端蓋住文字，改在場景開頭先渲染，
  // 文字疊在素材之上；此常數保留供日誌／除錯參考。）
  const isFullBleedBroll = scene.mediaRole === 'broll' && Boolean(scene.media && scene.mediaType)
    && (overlay.composition || scene.mediaComposition) === 'full_bleed'
    && brollFrame.x === 0 && brollFrame.y === 0
    && brollFrame.width >= 1920 && brollFrame.height >= 1080;
  void isFullBleedBroll;
  const titleRef = createRef<Txt>();

  // 原生畫布底色：亮底卡片場景用 #1a2c47（與計畫層 CANVAS_FILL 一致，
  // 亮度約 42）取代 #080b12（亮度約 11），全片平均亮度才能回到 40 以上。
  view.fill(scene.brightCard ? '#1a2c47' : '#080b12');
  const mediaVideoRef = createRef<Video>();
  const mediaImageRef = createRef<Img>();
  const manualPanelRef = createRef<Rect>();
  const manualLayout = scene.manualMediaPosition || 'right';
  const isFullBleedManual = manualLayout === 'full_background' || manualLayout === 'full_overlay';
  const manualPanelSpec = isManualMedia ? overlay.manualPanel : null;
  const manualPanelX = manualPanelSpec?.x ?? (manualLayout === 'left' ? -530
    : manualLayout === 'left_wide' ? -410
      : manualLayout === 'right_wide' ? 410
        : isFullBleedManual ? 0 : 530);
  const manualPanelY = manualPanelSpec?.y ?? (isFullBleedManual ? 0 : -10);
  const manualPanelWidth = manualPanelSpec?.width ?? (isFullBleedManual ? 1920
    : manualLayout === 'left_wide' || manualLayout === 'right_wide' ? 980 : 740);
  const manualPanelHeight = manualPanelSpec?.height ?? (isFullBleedManual ? 1080 : 640);
  // 素材顯示尺寸必須等於 Python 合成時間軸時輸出的像素尺寸，才不會被二次縮放出黑邊。
  const manualMediaSize: [number, number] = [
    Math.max(1, manualPanelSpec?.mediaWidth ?? (manualPanelWidth - (isFullBleedManual ? 0 : 40))),
    Math.max(1, manualPanelSpec?.mediaHeight ?? (manualPanelHeight - (isFullBleedManual ? 0 : 40))),
  ];
  // 全螢幕素材必須是不透明前景層；簡報文字／資訊卡留在素材後方。
  const manualMediaTargetOpacity = isFullBleedManual ? 1 : (manualPanelSpec?.opacity ?? 1);
  const manualMediaMotion = scene.manualMediaMotion ?? 'evidence';
  // 每筆人工素材依自己的 motion 參數進場；位移量小於素材框內距，不會露出框外。
  const manualMotionOffsetX = (motion: string): number => isFullBleedManual ? 0
    : motion === 'timeline' ? -18 : motion === 'comparison' ? 18 : 0;
  const manualMotionOffsetY = (motion: string): number => isFullBleedManual ? 0
    : motion === 'process' ? -16 : motion === 'data' ? 16 : 0;
  const manualMotionScale = (motion: string): number => isFullBleedManual ? 1
    : motion === 'focus' ? 0.94 : motion === 'comparison' ? 0.97 : motion === 'evidence' ? 0.98 : 1;
  const manualWindows = (scene.manualWindows || [])
    .map(item => ({
      start: Math.max(0, Number(item.start || 0)),
      end: Math.min(duration, Number(item.end || 0)),
      motion: clean(item.motion || manualMediaMotion, 24),
    }))
    .filter(item => item.end > item.start)
    .sort((first, second) => first.start - second.start);
  const manualGapFill = Boolean(scene.manualGapFill);
  const hasManualMedia = isManualMedia && Boolean(scene.media && scene.mediaType);
  const needsEditorialCanvas = !scene.media || !scene.mediaType
    || (isManualMedia && !isFullBleedManual)
    || (scene.mediaRole === 'broll' && Boolean(brollFrame.framed));
  const addCornerBrackets = (
    cx: number, cy: number, width: number, height: number, color: string, initialOpacity = 0.9,
  ) => {
    // 電影級四角定位框線：讓分割 B-roll 與人工素材像財經紀錄片證據框，不再像平貼方塊。
    // 回傳 ref 陣列，讓人工素材退場時能同步淡出，不在畫面上留下空框。
    const arm = 26;
    const thick = 3;
    const left = cx - width / 2;
    const right = cx + width / 2;
    const top = cy - height / 2;
    const bottom = cy + height / 2;
    const corners: Array<[number, number, number, number]> = [
      [left + arm / 2, top + thick / 2, arm, thick],
      [left + thick / 2, top + arm / 2, thick, arm],
      [right - arm / 2, top + thick / 2, arm, thick],
      [right - thick / 2, top + arm / 2, thick, arm],
      [left + arm / 2, bottom - thick / 2, arm, thick],
      [left + thick / 2, bottom - arm / 2, thick, arm],
      [right - arm / 2, bottom - thick / 2, arm, thick],
      [right - thick / 2, bottom - arm / 2, thick, arm],
    ];
    const refs: Array<ReturnType<typeof createRef<Rect>>> = [];
    for (const [bx, by, bw, bh] of corners) {
      const ref = createRef<Rect>();
      refs.push(ref);
      view.add(<Rect ref={ref} x={bx} y={by} width={bw} height={bh} radius={1} fill={color} opacity={initialOpacity} />);
    }
    return refs;
  };

  if (needsEditorialCanvas) {
    // 百萬級財經新聞棚深景畫布：低干擾幾何細格＋角色情緒氛圍光暈＋80% 安全區地平光線。
    view.add(<Rect width={1920} height={1080} fill={'#080b12'} />);
    for (let gx = -720; gx <= 720; gx += 240) {
      view.add(<Rect x={gx} y={-108} width={1} height={864} fill={'rgba(148,163,184,0.055)'} />);
    }
    for (let gy = -420; gy <= 260; gy += 170) {
      view.add(<Rect x={0} y={gy} width={1820} height={1} fill={'rgba(148,163,184,0.055)'} />);
    }
    view.add(<Circle x={720} y={-260} width={760} height={760} fill={roleGlow} />);
    view.add(<Circle x={-760} y={240} width={680} height={680} fill={'rgba(28,105,125,0.12)'} />);
    view.add(<Rect x={0} y={324} width={1920} height={2} fill={'rgba(148,163,184,0.22)'} />);
  }
  if (hasManualMedia) {
    view.add(
      <Rect
        ref={manualPanelRef}
        x={manualPanelX}
        y={manualPanelY}
        width={manualPanelWidth}
        height={manualPanelHeight}
        radius={isFullBleedManual ? 0 : 18}
        fill={'#080d16'}
        stroke={isFullBleedManual ? 'rgba(0,0,0,0)' : 'rgba(245,197,107,0.82)'}
        lineWidth={isFullBleedManual ? 0 : 3}
        opacity={0}
      />,
    );
    if (!isFullBleedManual) {
      if (scene.mediaType === 'video') {
        // Python 已把本幕所有人工素材（含素材之間以 B-roll 補滿的空檔）合成為
        // 一支與本幕等長的靜音影片，所以從第 0 秒開始連續播放即可。
        yield view.add(
          <Video
            ref={mediaVideoRef}
            src={scene.media}
            decoder={'web'}
            play={true}
            loop={true}
            volume={0}
            x={manualPanelX}
            y={manualPanelY}
            size={manualMediaSize}
            opacity={0}
          />,
        );
      } else {
        yield view.add(
          <Img
            ref={mediaImageRef}
            src={scene.media}
            x={manualPanelX}
            y={manualPanelY}
            size={manualMediaSize}
            opacity={0}
          />,
        );
      }
    }
  } else if (scene.media && scene.mediaType === 'video') {
    // B-roll（含全幅）一律在這裡先渲染，讓投影片標題／要點／資訊卡疊在
    // 素材之上。舊寫法把全幅 B-roll 延後到場景尾端加入，蓋住整張投影片
    // 的文字（2026-12-13：slide 2、14 在片中完全沒出現，只剩 B-roll）。
    // 全幅的 brollFrame 本就是整塊畫布（0,0,1920,1080），不會漏出底層。
    yield view.add(
      <Rect x={brollFrame.x} y={brollFrame.y} width={brollFrame.width} height={brollFrame.height} clip={true}>
        <Video
          ref={mediaVideoRef}
          src={scene.media}
          decoder={'web'}
          play={true}
          loop={true}
          volume={0}
          scale={mediaInitialScale}
          size={[brollFrame.width, brollFrame.height]}
        />
      </Rect>,
    );
  } else if (scene.media && scene.mediaType === 'image') {
    yield view.add(
      <Rect x={brollFrame.x} y={brollFrame.y} width={brollFrame.width} height={brollFrame.height} clip={true}>
        <Img ref={mediaImageRef} src={scene.media} x={mediaInitialX}
          scale={mediaInitialScale} size={[brollFrame.width, brollFrame.height]} />
      </Rect>,
    );
  }
  // 側欄人工素材是觀眾要看的主體，不再蓋上整片暗化層。
  // 圖表場景不加暗化層（第六輪亮度修復）：淺底圖表本身已是亮面，0.08 暗化
  // 會直接吃掉約 8% 亮度；關鍵數據強調改走下方的強調閃光脈衝。
  const mediaDimmer = isManualMedia ? (isFullBleedManual ? 0.14 : 0)
    : scene.mediaRole === 'broll' ? 0.14
      : scene.mediaRole === 'notebooklm' ? 0.08
        : scene.mediaRole === 'chart' ? 0 : 0.18;
  if (mediaDimmer > 0) {
    view.add(<Rect width={1920} height={1080} fill={`rgba(5,8,14,${mediaDimmer})`} />);
  }
  // 圖表關鍵數據強調閃光層（第六輪動態修復，Mo 12-13 要求：關鍵數據突然
  // 變亮／強調）：平時完全透明，在口播重點時間短暫閃動（見文末
  // chartPulseJob），與持續漂移並行——閃光走自己的 opacity 屬性，不搶
  // 圖像的 scale／x，不衝突。圖表已改淺底，白閃在近白底上幾乎看不見，
  // 改用圖表主色深青色閃光，淺底上才有可見的強調感。
  const chartFlashRef = createRef<Rect>();
  if (scene.mediaRole === 'chart') {
    view.add(<Rect ref={chartFlashRef} width={1920} height={1080} fill={'#0E7490'} opacity={0} />);
  }
  // 全幅實景電影級暗角氛圍遮罩：拉開實景畫面與前景資訊層次的景深，左側文字區再疊柔和導視暗層。
  if (overlay.cinematicScrim && scene.media && scene.mediaType) {
    view.add(<Rect x={0} y={-465} width={1920} height={150} fill={'rgba(3,7,14,0.34)'} />);
    view.add(<Rect x={0} y={380} width={1920} height={320} fill={'rgba(3,7,14,0.42)'} />);
    view.add(<Rect x={-890} y={0} width={140} height={1080} fill={'rgba(3,7,14,0.22)'} />);
    view.add(<Rect x={890} y={0} width={140} height={1080} fill={'rgba(3,7,14,0.22)'} />);
    if ((overlay.composition || scene.mediaComposition) === 'full_bleed') {
      view.add(<Rect x={-420} y={0} width={1080} height={1080} fill={'rgba(4,9,18,0.16)'} />);
    }
  }
  // 橫帶版型：以不透明色帶遮住素材的一部分，文字放在色帶上而不是直接壓在畫面上。
  for (const mask of overlay.masks || []) {
    view.add(<Rect x={mask.x} y={mask.y} width={mask.width} height={mask.height}
      radius={mask.radius || 0} fill={mask.fill} />);
  }
  if (scene.mediaRole === 'broll' && brollFrame.framed && scene.media && scene.mediaType) {
    view.add(<Rect x={brollFrame.x} y={brollFrame.y} width={brollFrame.width} height={brollFrame.height}
      fill={'rgba(0,0,0,0)'} stroke={'rgba(255,255,255,0.28)'} lineWidth={2} />);
    if (overlay.cornerBrackets !== false) {
      addCornerBrackets(brollFrame.x, brollFrame.y, brollFrame.width + 14, brollFrame.height + 14, roleAccent);
    }
  }
  // 人工素材未播放時不顯示空外框：角框線預設 opacity=0，與素材面板同步進退場。
  const manualBracketRefs: Array<ReturnType<typeof createRef<Rect>>> =
    hasManualMedia && !isFullBleedManual && overlay.cornerBrackets !== false
      ? addCornerBrackets(
          manualPanelX, manualPanelY, manualPanelWidth + 14, manualPanelHeight + 14, roleAccent, 0,
        )
      : [];

  // 無框編輯焦點舞台（Ambient Visual Focal）：當側欄人工素材尚未進場或播放結束且無 B-roll 補檔時，
  // 以無邊框柔光光暈＋關鍵數據／主題標記平滑接手該視覺區，徹底消滅「空方框」或空白缺口。
  const manualIdleRefs: Array<ReturnType<typeof createRef<any>>> = [];
  const hasManualIdleStage = Boolean(
    hasManualMedia && !isFullBleedManual && !manualGapFill && overlay.ambientFocal,
  );
  const manualIdleInitialOpacity =
    hasManualIdleStage && manualWindows.length > 0 && manualWindows[0].start > 0.2 ? 1 : 0;
  if (hasManualIdleStage && overlay.ambientFocal) {
    const focal = overlay.ambientFocal;
    const haloRef = createRef<Circle>();
    const accentLineRef = createRef<Rect>();
    const badgeBgRef = createRef<Rect>();
    const badgeTxtRef = createRef<Txt>();
    const primaryTxtRef = createRef<Txt>();
    const secondaryTxtRef = createRef<Txt>();
    manualIdleRefs.push(haloRef, accentLineRef, badgeBgRef, badgeTxtRef, primaryTxtRef);
    const focalWidth = Math.max(360, manualPanelWidth - 96);
    const hasMetric = Boolean(focal.metricValue);
    view.add(
      <Circle
        ref={haloRef}
        x={manualPanelX}
        y={manualPanelY}
        width={Math.min(manualPanelWidth, manualPanelHeight) * 0.88}
        height={Math.min(manualPanelWidth, manualPanelHeight) * 0.88}
        fill={roleGlow}
        opacity={manualIdleInitialOpacity}
      />,
    );
    view.add(
      <Rect
        ref={accentLineRef}
        x={manualPanelX}
        y={manualPanelY - 120}
        width={120}
        height={5}
        radius={3}
        fill={focal.accent || roleAccent}
        opacity={manualIdleInitialOpacity}
      />,
    );
    view.add(
      <Rect
        ref={badgeBgRef}
        x={manualPanelX}
        y={manualPanelY - 78}
        width={340}
        height={72}
        radius={36}
        fill={focal.accentSoft || 'rgba(245,197,107,0.16)'}
        stroke={focal.accent || roleAccent}
        lineWidth={1.5}
        opacity={manualIdleInitialOpacity}
      />,
    );
    view.add(
      <Txt
        ref={badgeTxtRef}
        x={manualPanelX}
        y={manualPanelY - 78}
        width={320}
        height={60}
        textAlign={'center'}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={BADGE_FONT_PX}
        fontWeight={800}
        fill={focal.accent || roleAccent}
        opacity={manualIdleInitialOpacity}
      >
        {clean(focal.badge || '重點脈絡', 6)}
      </Txt>,
    );
    view.add(
      <Txt
        ref={primaryTxtRef}
        x={manualPanelX}
        y={hasMetric ? manualPanelY + 8 : manualPanelY + 18}
        width={focalWidth}
        height={hasMetric ? 96 : 160}
        textAlign={'center'}
        textWrap={false}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={hasMetric ? 64 : MIN_BODY_FONT_PX}
        fontWeight={900}
        lineHeight={'124%'}
        fill={hasMetric ? (focal.accent || roleAccent) : '#fff4d6'}
        opacity={manualIdleInitialOpacity}
      >
        {hasMetric
          ? clean(focal.metricValue, 16)
          : wrapForBox(focal.headline || title, focalWidth, MIN_BODY_FONT_PX, 3, true)}
      </Txt>,
    );
    if (hasMetric && (focal.metricLabel || focal.headline)) {
      manualIdleRefs.push(secondaryTxtRef);
      view.add(
        <Txt
          ref={secondaryTxtRef}
          x={manualPanelX}
          y={manualPanelY + 92}
          width={focalWidth}
          height={112}
          textAlign={'center'}
          textWrap={false}
          fontFamily={'Noto Sans CJK TC'}
          fontSize={MIN_BODY_FONT_PX}
          fontWeight={700}
          lineHeight={'130%'}
          fill={'#e8edf5'}
          opacity={manualIdleInitialOpacity}
        >
          {wrapForBox(focal.metricLabel || focal.headline || '', focalWidth, MIN_BODY_FONT_PX, 2, true)}
        </Txt>,
      );
    }
  }

  // 右上安全邊距角色標籤徽章：不干擾主標題與媒體區，提升節目識別度與段落轉場感。
  const editorialBadgeText = clean(overlay.theme?.badge || '', 6);
  if (editorialBadgeText && scene.mediaRole !== 'chart' && scene.mediaRole !== 'notebooklm') {
    view.add(
      <Rect
        x={765}
        y={-474}
        width={340}
        height={72}
        radius={36}
        fill={'rgba(6,13,24,0.82)'}
        stroke={roleAccent}
        lineWidth={1.5}
      />,
    );
    view.add(
      <Txt
        x={765}
        y={-474}
        width={320}
        height={60}
        textAlign={'center'}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={BADGE_FONT_PX}
        fontWeight={800}
        fill={roleAccent}
      >
        {editorialBadgeText}
      </Txt>,
    );
  }

  // Quote layouts already show the full thesis in the central quote card.
  // When the generated title is identical, hide the duplicate header instead
  // of repeating the same sentence twice on one frame.
  const duplicateQuoteTitle = layout === 'quote' && clean(scene.quote || body, 220) === title;
  const titleEnabled = !isOverlayScene
    && scene.mediaRole !== 'chart' && scene.mediaRole !== 'notebooklm' && !duplicateQuoteTitle;
  const nativeAccentRef = createRef<Rect>();
  if (!isOverlayScene) {
    view.add(
      <Txt
        ref={titleRef}
        // Revideo positions Txt nodes by their center. Center the 1640px title box
        // at x=0 so its left edge is -820 (inside the 1920px frame with margin).
        x={0}
        y={-385}
        width={1640}
        height={130}
        textAlign={'left'}
        textWrap={true}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={titleFontSize}
        fontWeight={900}
        fill={'#fff4d6'}
        opacity={0}
        scale={titleScaleStart}
      >
        {wrapForBox(title, 1580, titleFontSize, 2, true)}
      </Txt>,
    );
    view.add(<Rect ref={nativeAccentRef} x={-690} y={-245} width={260} height={8} radius={4} fill={roleAccent} scale={[0.05, 1]} />);
  }

  // 疊層文字與底板：每個節點依 keys（[秒數, 不透明度]）以緩動曲線滑入、點亮、變暗或換頁。
  const overlayJobs: any[] = [];
  const keyJob = (node: Fadable, keys: OverlayKey[] | undefined, restY: number, sweep = false) => (function* () {
    let now = 0;
    let entered = false;
    const list = (keys || []).filter(key => Array.isArray(key) && Number.isFinite(Number(key[0])));
    for (let index = 0; index < list.length; index++) {
      const at = Math.max(now, Math.min(duration, Number(list[index][0])));
      const next = index + 1 < list.length ? Number(list[index + 1][0]) : duration;
      const span = Math.max(0.05, Math.min(overlayFade, next - at));
      if (at > now) yield* waitFor(at - now);
      const value = Math.max(0, Math.min(1, Number(list[index][1])));
      if (!entered && value > 0) {
        entered = true;
        const enterAnims: any[] = [
          node.opacity(value, span, easeOutCubic),
          node.y(restY, span, easeOutCubic),
        ];
        if (sweep && node.scale) {
          enterAnims.push(node.scale([1, 1], Math.min(0.42, span * 1.3), easeOutCubic));
        }
        yield* all(...enterAnims);
      } else {
        yield* node.opacity(value, span, easeOutCubic);
      }
      now = at + span;
    }
  })();
  for (const item of overlay.rects || []) {
    const ref = createRef<Rect>();
    const animated = Boolean(item.keys && item.keys.length);
    const isProgress = Boolean(item.progressSweep);
    const isSweep = Boolean(item.sweep);
    const leftEdge = item.x - item.width / 2;
    view.add(
      <Rect ref={ref}
        x={isProgress ? leftEdge : item.x}
        y={item.y}
        width={isProgress ? 0 : item.width}
        height={item.height}
        radius={item.radius || 0} fill={item.fill}
        stroke={item.stroke || 'rgba(0,0,0,0)'} lineWidth={item.lineWidth || 0}
        scale={isSweep && animated ? [0.05, 1] : 1}
        opacity={animated ? 0 : 1} />,
    );
    if (isProgress) {
      overlayJobs.push((function* () {
        yield* all(
          ref().width(item.width, duration, linear),
          ref().x(item.x, duration, linear),
        );
      })());
    } else if (animated) {
      overlayJobs.push(keyJob(ref() as unknown as Fadable, item.keys, item.y, isSweep));
    }
  }
  for (const item of overlay.texts || []) {
    const ref = createRef<Txt>();
    const animated = Boolean(item.keys && item.keys.length);
    view.add(
      // 文字已在 Python 端依字寬換行：textWrap 關閉以保留換行位置，
      // lineHeight 必須是百分比字串——Revideo 會把數字當成像素，導致各行疊在一起。
      <Txt ref={ref} x={item.x} y={item.y + (animated ? Number(item.slide || 0) : 0)}
        width={item.width} height={item.height}
        textAlign={item.align || 'left'} textWrap={false}
        fontFamily={'Noto Sans CJK TC'} fontSize={item.fontSize}
        fontWeight={item.fontWeight || 750}
        lineHeight={`${Math.round((item.lineHeight || 1.38) * 100)}%`}
        fill={item.fill || '#ffffff'} opacity={animated ? 0 : 1}>
        {item.text}
      </Txt>,
    );
    if (animated) overlayJobs.push(keyJob(ref() as unknown as Fadable, item.keys, item.y));
  }

  // 全幅實景右側留白區關鍵數據焦點膠囊：在不碰觸左側字幕面板與下方 20% 字幕安全區的前提下，放大關鍵指標。
  if (
    isOverlayScene
    && !hasManualMedia
    && (overlay.composition || scene.mediaComposition) === 'full_bleed'
    && overlay.heroMetric?.value
  ) {
    const kpiCardRef = createRef<Rect>();
    const kpiBarRef = createRef<Rect>();
    const kpiValRef = createRef<Txt>();
    const kpiLblRef = createRef<Txt>();
    const kpiX = 580;
    const kpiY = 185;
    view.add(
      <Rect
        ref={kpiCardRef}
        x={kpiX}
        y={kpiY + 20}
        width={480}
        height={240}
        radius={22}
        fill={'rgba(5,12,23,0.92)'}
        stroke={roleAccent}
        lineWidth={2.5}
        scale={0.9}
        opacity={0}
      />,
    );
    view.add(
      <Rect
        ref={kpiBarRef}
        x={kpiX}
        y={kpiY - 105 + 20}
        width={420}
        height={5}
        radius={3}
        fill={roleAccent}
        opacity={0}
      />,
    );
    view.add(
      <Txt
        ref={kpiValRef}
        x={kpiX}
        y={kpiY - 45 + 20}
        width={430}
        height={78}
        textAlign={'center'}
        textWrap={false}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={overlay.heroMetric.value.length > 9 ? 46 : 58}
        fontWeight={900}
        fill={roleAccent}
        opacity={0}
      >
        {clean(overlay.heroMetric.value, 16)}
      </Txt>,
    );
    view.add(
      <Txt
        ref={kpiLblRef}
        x={kpiX}
        y={kpiY + 55 + 20}
        width={420}
        height={112}
        textAlign={'center'}
        textWrap={false}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={MIN_BODY_FONT_PX}
        fontWeight={700}
        fill={'#e8edf5'}
        opacity={0}
      >
        {wrapForBox(clean(overlay.heroMetric.label || overlay.theme?.badge || '關鍵指標', 16), 420, MIN_BODY_FONT_PX, 2)}
      </Txt>,
    );
    overlayJobs.push((function* () {
      yield* waitFor(Math.min(0.45, duration * 0.16));
      yield* all(
        kpiCardRef().opacity(1, 0.36, easeOutCubic),
        kpiCardRef().y(kpiY, 0.36, easeOutCubic),
        kpiCardRef().scale(1, 0.42, easeOutBack),
        kpiBarRef().opacity(1, 0.36, easeOutCubic),
        kpiBarRef().y(kpiY - 105, 0.36, easeOutCubic),
        kpiValRef().opacity(1, 0.36, easeOutCubic),
        kpiValRef().y(kpiY - 45, 0.36, easeOutCubic),
        kpiLblRef().opacity(1, 0.36, easeOutCubic),
        kpiLblRef().y(kpiY + 55, 0.36, easeOutCubic),
      );
    })());
  }

  const cardRefs: Array<ReturnType<typeof createRef<Rect>>> = [];
  const cardAccentRefs: Array<ReturnType<typeof createRef<Rect>> | null> = [];
  const textRefs: Array<ReturnType<typeof createRef<Txt>>> = [];
  const detailRefs: Array<ReturnType<typeof createRef<Txt>> | null> = [];
  const cardTargetX: number[] = [];
  const cardTargetY: number[] = [];
  const cardAccentTargetX: number[] = [];
  const cardAccentTargetY: number[] = [];
  const textTargetX: number[] = [];
  const textTargetY: number[] = [];
  const detailTargetY: number[] = [];
  const extraMotionJobs: any[] = [];
  const addCard = (x: number, y: number, w: number, h: number, heading: string, detail: string, accent: string, index: number) => {
    const card = createRef<Rect>();
    const topBar = createRef<Rect>();
    const headingRef = createRef<Txt>();
    const detailRef = detail ? createRef<Txt>() : null;
    cardRefs.push(card);
    cardAccentRefs.push(topBar);
    textRefs.push(headingRef);
    detailRefs.push(detailRef);
    cardTargetX.push(x);
    cardTargetY.push(y);
    let barY = y - h / 2 + 8;
    cardAccentTargetX.push(x);
    cardAccentTargetY.push(barY);
    textTargetX.push(x);
    // 1000 只是防呆上限（避免異常長字串），不是內容預算：
    // 真正的上限是 42px 行數預算（wrapForBox rejectOverflow＋assertCardLinesFit），
    // 超長文案要拋錯，不能在這裡靜靜切掉（舊版切到 52／120 字就是無聲截斷）。
    const safeHeading = clean(heading, 1000);
    const safeDetail = clean(detail, 1000);
    // 42px 下限（Daily 驗收 item 6）：標題與內文固定 42px，不再依字數縮小。
    // 卡片加高到 470px，行數預算標題 ≤2 行、內文 ≤4 行、合計 ≤5 行；
    // 超出預算就拋錯，由計畫層縮短文案（與 evidence 卡的 rejectOverflow 一致）。
    // 舊版縮小擬合（26–30px）是 run 49093969374 成品幀 30px 小字的根因。
    const fittedFontSize = MIN_BODY_FONT_PX;
    const detailFontSize = MIN_BODY_FONT_PX;
    const innerWidth = Math.max(120, w - 112);
    const innerHeight = Math.max(100, h - 88);
    const fittedHeading = wrapForBox(safeHeading, innerWidth, fittedFontSize, CARD_HEADING_MAX_LINES, true);
    const fittedDetail = safeDetail
      ? wrapForBox(safeDetail, innerWidth, detailFontSize, CARD_DETAIL_MAX_LINES, true)
      : '';
    const headingLineCount = fittedHeading ? fittedHeading.split('\n').length : 0;
    const detailLineCount = fittedDetail ? fittedDetail.split('\n').length : 0;
    assertCardLinesFit(safeHeading.slice(0, 12) || 'card', headingLineCount, detailLineCount);
    // Reserve extra leading around CJK glyphs; Txt's visual glyph bounds can
    // exceed its nominal font-size line box on the production font.
    const headingHeight = Math.max(0, headingLineCount * fittedFontSize * 1.48 + 14);
    const detailHeight = Math.max(0, detailLineCount * detailFontSize * 1.48 + 14);
    const textGap = fittedDetail ? Math.max(20, Math.round(Math.max(fittedFontSize, detailFontSize) * 0.72)) : 0;
    const totalTextHeight = headingHeight + textGap + detailHeight;
    const fitsHeight = totalTextHeight <= innerHeight;
    if (!fitsHeight) {
      throw new Error(
        '卡片文字超出卡片高度：' + (safeHeading.slice(0, 12) || 'card') + '（'
        + totalTextHeight + 'px > ' + innerHeight + 'px）',
      );
    }
    // 卡片高度依內容收縮（第七輪空框密度）：固定 470px 大框只裝 2–3 行
    // 字就是近空框（第六輪 impact 82.1s）；框高 = 文字高＋留白，下限
    // 340px 保版面重量，上限不超過呼叫端給的 h。
    const effectiveHeight = Math.min(h, Math.max(340, totalTextHeight + 150));
    barY = y - effectiveHeight / 2 + 8;
    cardAccentTargetY[cardAccentTargetY.length - 1] = barY;
    // Keep the complete heading/body group centered and non-intersecting.
    const groupTop = y - totalTextHeight / 2;
    const headingY = fittedDetail
      ? groupTop + headingHeight / 2
      : y;
    const detailY = groupTop + headingHeight + textGap + detailHeight / 2;
    textTargetY.push(headingY);
    detailTargetY.push(detailY);
    const entranceX = revealMotion === 'comparison' ? (index % 2 === 0 ? -84 : 84) : 0;
    const entranceY = revealMotion === 'process' ? 48
      : revealMotion === 'timeline' ? 34 : 24;
    view.add(
      <Rect
        ref={card}
        x={x + entranceX}
        y={y + entranceY}
        width={w}
        height={effectiveHeight}
        radius={24}
        fill={scene.brightCard ? '#3a4f6e' : 'rgba(5,12,23,0.97)'}
        stroke={accent}
        lineWidth={3}
        opacity={0}
      />,
    );
    // 卡片頂部發光色帶：建立強烈視覺重心，讓不同主題與風險立場一眼區分。
    view.add(
      <Rect
        ref={topBar}
        x={x + entranceX}
        y={barY + entranceY}
        width={Math.max(120, w - 56)}
        height={6}
        radius={3}
        fill={accent}
        opacity={0}
      />,
    );
    // Heading and body are separate scene nodes with independent measured boxes.
    // A single multiline Txt previously hid intra-element collisions from geometry QA.
    // 文字不再加黑色描邊：Revideo 先填色再描邊，描邊會蓋掉筆畫讓字變得又細又暗。
    // lineHeight 使用百分比字串；數字會被當成像素，造成多行文字疊在同一行。
    view.add(
      <Txt
        ref={headingRef}
        x={x + entranceX}
        y={headingY + entranceY}
        width={innerWidth}
        height={headingHeight}
        textAlign={'center'}
        textWrap={false}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={fittedFontSize}
        fontWeight={800}
        lineHeight={'130%'}
        fill={'#ffffff'}
        opacity={0}
      >
        {fittedHeading}
      </Txt>,
    );
    if (detailRef && fittedDetail) {
      view.add(
        <Txt
          ref={detailRef}
          x={x + entranceX}
          y={detailY + entranceY}
          width={innerWidth}
          height={detailHeight}
          textAlign={'center'}
          textWrap={false}
          fontFamily={'Noto Sans CJK TC'}
          fontSize={detailFontSize}
          fontWeight={650}
          lineHeight={'130%'}
          fill={'#e8edf5'}
          opacity={0}
        >
          {fittedDetail}
        </Txt>,
      );
    }
  };

  const addEvidenceCard = (
    x: number, y: number, w: number, h: number,
    heading: string, detail: string, accent: string,
    detailMaxLines: number,
  ) => {
    const card = createRef<Rect>();
    const topBar = createRef<Rect>();
    const headingRef = createRef<Txt>();
    const detailRef = detail ? createRef<Txt>() : null;
    cardRefs.push(card);
    cardAccentRefs.push(topBar);
    textRefs.push(headingRef);
    detailRefs.push(detailRef);
    cardTargetX.push(x);
    cardTargetY.push(y);
    const barY = y - h / 2 + 8;
    cardAccentTargetX.push(x);
    cardAccentTargetY.push(barY);
    textTargetX.push(x);
    const innerWidth = Math.max(120, w - 112);
    const innerHeight = Math.max(100, h - 88);
    // 42px 下限（Daily 驗收 item 6）：標題與內文固定 42px，不再依字數縮小。
    // 500px 卡片的內文行數上限為 5 行（呼叫端傳入），超出就拋錯（既有行為）。
    const headingFontSize = MIN_BODY_FONT_PX;
    const headingHeight = headingFontSize * 1.42 + 12;
    const textGap = detail ? 16 : 0;
    const fittedDetail = wrapForBox(detail, innerWidth, MIN_BODY_FONT_PX, detailMaxLines, true);
    const detailLineCount = fittedDetail ? fittedDetail.split('\n').length : 0;
    const detailHeight = detailLineCount ? detailLineCount * MIN_BODY_FONT_PX * 1.34 + 12 : 0;
    if (headingHeight + textGap + detailHeight > innerHeight) {
      throw new Error(
        'Evidence 文字配置超出卡片高度：' + heading + ' (' +
        (headingHeight + textGap + detailHeight) + 'px > ' + innerHeight + 'px)',
      );
    }
    const effectiveHeight = Math.min(
      h, Math.max(320, headingHeight + textGap + detailHeight + 150));
    const effectiveBarY = y - effectiveHeight / 2 + 8;
    cardAccentTargetY[cardAccentTargetY.length - 1] = effectiveBarY;
    const groupTop = y - (headingHeight + textGap + detailHeight) / 2;
    const headingY = groupTop + headingHeight / 2;
    const detailY = groupTop + headingHeight + textGap + detailHeight / 2;
    textTargetY.push(headingY);
    detailTargetY.push(detailY);
    const entranceY = 24;
    view.add(
      <Rect ref={card} x={x} y={y + entranceY} width={w} height={effectiveHeight}
        radius={24} fill={scene.brightCard ? '#3a4f6e' : 'rgba(5,12,23,0.97)'} stroke={accent} lineWidth={3} opacity={0} />,
    );
    view.add(
      <Rect ref={topBar} x={x} y={effectiveBarY + entranceY} width={Math.max(120, w - 56)} height={6}
        radius={3} fill={accent} opacity={0} />,
    );
    view.add(
      <Txt ref={headingRef} x={x} y={headingY + entranceY} width={innerWidth}
        height={headingHeight} textAlign={'center'} textWrap={false}
        fontFamily={'Noto Sans CJK TC'} fontSize={headingFontSize} fontWeight={850}
        lineHeight={'130%'} fill={'#ffffff'} opacity={0}>{heading}</Txt>,
    );
    if (detailRef && fittedDetail) {
      view.add(
        <Txt ref={detailRef} x={x} y={detailY + entranceY} width={innerWidth}
          height={detailHeight} textAlign={'center'} textWrap={false}
          fontFamily={'Noto Sans CJK TC'} fontSize={MIN_BODY_FONT_PX} fontWeight={650}
          lineHeight={'128%'} fill={'#e8edf5'} opacity={0}>{fittedDetail}</Txt>,
      );
    }
  };

  if (scene.mediaRole !== 'native') {
    // Real footage, chart images and NotebookLM pages stay visually dominant.
    // B-roll／人工素材的標題與重點已由上方的疊層計畫繪製；圖表與 NotebookLM
    // 頁面本身就是完整版面，不再疊加第二層卡片。
  } else if (layout.includes('bar') && (scene.chart?.points?.length || 0) >= 2) {
    const points = (scene.chart?.points || []).slice(0, 5);
    const maxValue = Math.max(1, ...points.map(point => Math.abs(Number(point.value || 0))));
    // 每欄 280px：42px 軸標籤（如 Ethereum 約 193px）才能放進一行；
    // 舊的 245px 在 42px 下連 8 個拉丁字母都放不下。
    const chartWidth = Math.min(1450, points.length * 280);
    const gap = points.length > 1 ? chartWidth / points.length : 0;
    const baseY = 195;
    const maxBarHeight = 320;
    // 財經圖表參考格線：建立清晰的量級對照感。
    for (const ratio of [0.33, 0.66, 1.0]) {
      view.add(<Rect x={0} y={baseY - Math.round(maxBarHeight * ratio)} width={chartWidth + 60} height={1} fill={'rgba(255,255,255,0.12)'} />);
    }
    view.add(<Rect x={0} y={baseY + 2} width={chartWidth + 60} height={3} fill={'rgba(255,255,255,0.34)'} />);
    points.forEach((point, index) => {
      const x = -chartWidth / 2 + gap * (index + 0.5);
      const numericValue = Number(point.value || 0);
      const barHeight = Math.max(8, Math.abs(numericValue) / maxValue * maxBarHeight);
      const bar = createRef<Rect>();
      const cap = createRef<Rect>();
      const text = createRef<Txt>();
      const barColor = numericValue < 0 ? '#e77d67' : index % 2 ? '#39c6b0' : roleAccent;
      cardRefs.push(bar);
      cardAccentRefs.push(cap);
      textRefs.push(text);
      detailRefs.push(null);
      cardTargetX.push(x);
      cardTargetY.push(baseY - barHeight / 2);
      cardAccentTargetX.push(x);
      cardAccentTargetY.push(baseY - barHeight + 3);
      textTargetX.push(x);
      textTargetY.push(270);
      detailTargetY.push(270);
      view.add(
        <Rect x={x} y={baseY - maxBarHeight / 2} width={112} height={maxBarHeight} radius={12}
          fill={'rgba(255,255,255,0.055)'} />,
      );
      view.add(
        <Rect ref={bar} x={x} y={baseY - barHeight / 2} width={112} height={barHeight}
          radius={10} scale={[1, 0.01]}
          fill={barColor} opacity={0} />,
      );
      view.add(
        <Rect ref={cap} x={x} y={baseY} width={112} height={6} radius={3}
          fill={'#fff7e2'} opacity={0} />,
      );
      view.add(
        // 42px 下限（Daily 驗收 item 6）：軸標籤＋數值共最多 2 行，
        // 標籤過長就拋錯，由計畫層縮短軸標籤。文字框 160px 高、
        // 中心 y=265，2 行字形底緣約在 315px，仍在上方 80% 安全區內。
        <Txt ref={text} x={x} y={265} width={gap - 12} height={160}
          textAlign={'center'} textWrap={false} fontFamily={'Noto Sans CJK TC'}
          fontSize={MIN_BODY_FONT_PX} fontWeight={700} lineHeight={'120%'} fill={'#f7f8fa'} opacity={0}>
          {wrapForBox(chartAxisLabel(point.label || ('項目 ' + (index + 1))) + '\n' + clean(point.display || point.value, 24), gap - 12, MIN_BODY_FONT_PX, 2, true)}
        </Txt>,
      );
    });
  } else if (layout.includes('metric') || layout === 'data' || layout.includes('chart') || layout.includes('bar')) {
    const items = (scene.cards || []).slice(0, 4);
    const values = items.length ? items : [{label: body || title, value: '', detail: scene.source || ''}];
    const width = values.length >= 4 ? 370 : values.length === 3 ? 470 : 590;
    const gap = 28;
    const total = values.length * width + (values.length - 1) * gap;
    values.forEach((item, index) => {
      const x = -total / 2 + width / 2 + index * (width + gap);
      const hasHeading = Boolean(item.label || item.title);
      const accent = index % 2 ? '#39c6b0' : roleAccent;
      // 1000 只是防呆上限（避免異常長字串），不是內容預算：數值／標籤／說明
      // 的真正上限是 42px 行數預算（wrapForBox rejectOverflow），超長要拋錯，
      // 不能在這裡靜靜切掉——舊版 clean(20／28／60) 會把過長內容先截短再排版，
      // 截完剛好排得下時，成品就靜靜少了內容又不拋錯。
      const heroVal = clean(item.value || '', 1000);
      const labelText = clean(item.label || item.title || '', 1000);
      const detailText = clean(item.detail || '', 1000);
      if (hasHeading && heroVal && heroVal.length <= 16) {
        // 關鍵數據卡採用大字級 KPI 焦點排版：數字一眼奪目，標籤與補充說明保持在安全預算內不重疊。
        const card = createRef<Rect>();
        const topBar = createRef<Rect>();
        const valRef = createRef<Txt>();
        const subRef = createRef<Txt>();
        cardRefs.push(card);
        cardAccentRefs.push(topBar);
        textRefs.push(valRef);
        detailRefs.push(subRef);
        cardTargetX.push(x);
        cardTargetY.push(35);
        cardAccentTargetX.push(x);
        cardAccentTargetY.push(35 - 200 + 8);
        textTargetX.push(x);
        const innerW = Math.max(120, width - 84);
        const valFont = heroVal.length > 10 ? 44 : 56;
        const valHeight = Math.round(valFont * 1.38 + 14);
        const subCopy = [labelText, detailText].filter(Boolean).join('\n');
        // 42px 下限（Daily 驗收 item 6）：KPI 說明固定 42px、最多 4 行，
        // 超出就拋錯，由計畫層縮短標籤／說明。
        const subWrapped = wrapForBox(subCopy, innerW, MIN_BODY_FONT_PX, 4, true);
        const subLines = subWrapped ? subWrapped.split('\n').length : 1;
        const subHeight = Math.round(subLines * MIN_BODY_FONT_PX * 1.44 + 14);
        const groupTop = 35 - (valHeight + 22 + subHeight) / 2;
        const valY = groupTop + valHeight / 2;
        const subY = groupTop + valHeight + 22 + subHeight / 2;
        textTargetY.push(valY);
        detailTargetY.push(subY);
        const metricCardHeight = Math.min(
          400, Math.max(320, valHeight + 22 + subHeight + 140));
        cardAccentTargetY[cardAccentTargetY.length - 1] =
          35 - metricCardHeight / 2 + 8;
        view.add(
          <Rect ref={card} x={x} y={35 + 26} width={width} height={metricCardHeight} radius={24}
            fill={scene.brightCard ? '#3a4f6e' : 'rgba(5,12,23,0.97)'} stroke={accent} lineWidth={3} opacity={0} />,
        );
        view.add(
          <Rect ref={topBar} x={x} y={35 - metricCardHeight / 2 + 8 + 26} width={Math.max(120, width - 56)} height={6}
            radius={3} fill={accent} opacity={0} />,
        );
        view.add(
          <Txt ref={valRef} x={x} y={valY + 26} width={innerW} height={valHeight}
            textAlign={'center'} textWrap={false} fontFamily={'Noto Sans CJK TC'}
            fontSize={valFont} fontWeight={900} lineHeight={'124%'}
            fill={scene.brightCard ? brightCardValueFill(accent) : accent} opacity={0}>
            {heroVal}
          </Txt>,
        );
        view.add(
          <Txt ref={subRef} x={x} y={subY + 26} width={innerW} height={subHeight}
            textAlign={'center'} textWrap={false} fontFamily={'Noto Sans CJK TC'}
            fontSize={MIN_BODY_FONT_PX} fontWeight={700} lineHeight={'134%'} fill={'#edf2f7'} opacity={0}>
            {subWrapped}
          </Txt>,
        );
      } else {
        addCard(x, 35, width, 470, clean(item.label || item.title || item.value || item.detail || '關鍵數據', 32),
          clean([hasHeading ? item.value : '', hasHeading ? item.detail : ''].filter(Boolean).join('\n'), 70),
          accent, index);
      }
    });
  } else if (layout.includes('timeline')) {
    const items = (scene.events?.length ? scene.events : scene.steps || []).slice(0, 4);
    const values = items.length ? items : [{label: '關鍵節點', detail: body || title}];
    const span = 1400;
    const gap = values.length > 1 ? span / (values.length - 1) : 0;
    view.add(<Rect x={0} y={20} width={span} height={10} radius={5} fill={roleGlow} />);
    view.add(<Rect x={0} y={20} width={span} height={4} radius={2} fill={roleAccent} />);
    values.forEach((item, index) => {
      const x = values.length > 1 ? -span / 2 + index * gap : 0;
      const node = createRef<Rect>();
      const halo = createRef<Rect>();
      const text = createRef<Txt>();
      cardRefs.push(node);
      cardAccentRefs.push(halo);
      textRefs.push(text);
      detailRefs.push(null);
      cardTargetX.push(x);
      cardTargetY.push(20);
      cardAccentTargetX.push(x);
      cardAccentTargetY.push(20);
      textTargetX.push(x);
      // 進場後文字框為 75～255：在節點圓點（下緣 49）之下，也在上方 80% 安全區內。
      textTargetY.push(165);
      detailTargetY.push(165);
      view.add(
        <Rect ref={halo} x={x} y={54} width={78} height={78} radius={39}
          fill={roleGlow} stroke={roleAccent} lineWidth={2} opacity={0} />,
      );
      view.add(
        <Rect ref={node} x={x} y={54} width={58} height={58} radius={29}
          fill={roleAccent} stroke={'#fff4d6'} lineWidth={3} opacity={0} />,
      );
      view.add(
        // Keep timeline labels inside the upper 80% reserved for slide content;
        // the lower 20% is reserved for subtitles and host avatars.
        // 42px 下限（Daily 驗收 item 6）：時間＋標籤＋說明共最多 3 行，
        // 超出就拋錯，由計畫層縮短說明。3 行字形約 154px，框高 180px，
        // 最終中心 y=165，底緣約 255px，仍在安全區內。
        <Txt ref={text} x={x} y={130} width={Math.min(360, gap ? gap - 40 : 620)} height={180}
          textAlign={'center'} textWrap={false} fontFamily={'Noto Sans CJK TC'}
          fontSize={MIN_BODY_FONT_PX} fontWeight={700} lineHeight={'122%'} fill={'#f7f8fa'} opacity={0}>
          {wrapForBox([item.time || item.date, item.label || item.title, item.detail || item.value].map(value => clean(value, 70)).filter(Boolean).join('\n'), Math.min(360, gap ? gap - 40 : 620), MIN_BODY_FONT_PX, 3, true)}
        </Txt>,
      );
    });
  } else if (layout.includes('process')) {
    const items = (scene.steps?.length ? scene.steps : scene.events || []).slice(0, 4);
    const values = items.length ? items : [{label: '核心脈絡', detail: body || title}];
    const width = values.length >= 4 ? 370 : values.length === 3 ? 470 : 590;
    const gap = 28;
    const total = values.length * width + (values.length - 1) * gap;
    values.forEach((item, index) => {
      const x = -total / 2 + width / 2 + index * (width + gap);
      const hasHeading = Boolean(item.label || item.title);
      addCard(x, 45, width, 470,
        clean(item.label || item.title || item.detail || item.value || '核心步驟', 28),
        clean(hasHeading ? (item.detail || item.value || '') : '', 75),
        '#39c6b0', index);
      if (index < values.length - 1) {
        const arrowRef = createRef<Txt>();
        view.add(
          <Txt ref={arrowRef} x={x + width / 2 + gap / 2} y={45} fontSize={42} fill={roleAccent} fontWeight={900} opacity={0}>›</Txt>,
        );
        extraMotionJobs.push((function* () {
          yield* waitFor(Math.min(duration * 0.7, duration * (0.22 + index * 0.09)));
          yield* arrowRef().opacity(1, 0.28, easeOutCubic);
        })());
      }
    });
  } else if (layout.includes('comparison') || layout.includes('versus')) {
    const left = (scene.left || []).slice(0, 3);
    const right = (scene.right || []).slice(0, 3);
    addCard(-430, 35, 760, 470, scene.leftTitle || '支持因素', cleanLines(left, 90) || '目前可確認的支持因素', '#36bfa5', 0);
    addCard(430, 35, 760, 470, scene.rightTitle || '限制與風險', cleanLines(right, 90) || '仍需留意的限制與風險', '#e77d67', 1);
    const vsRingRef = createRef<Rect>();
    const vsTxtRef = createRef<Txt>();
    // 雙圈金色對決圓章：讓紅綠雙欄對比擁有明確的視覺撞擊焦點。
    view.add(
      <Rect ref={vsRingRef} x={0} y={35} width={114} height={114} radius={57}
        fill={'#0b1424'} stroke={'#f5c56b'} lineWidth={4} scale={0.4} opacity={0} />,
    );
    view.add(
      <Txt ref={vsTxtRef} x={0} y={35} fontSize={44} fontWeight={900} fill={'#f5c56b'} scale={0.4} opacity={0}>VS</Txt>,
    );
    extraMotionJobs.push((function* () {
      yield* waitFor(Math.min(0.45, duration * 0.16));
      yield* all(
        vsRingRef().opacity(1, 0.36, easeOutCubic),
        vsRingRef().scale(1, 0.42, easeOutBack),
        vsTxtRef().opacity(1, 0.36, easeOutCubic),
        vsTxtRef().scale(1, 0.42, easeOutBack),
      );
    })());
  } else if (layout.includes('evidence') || layout.includes('news')) {
    const quote = clean(scene.quote || title, 170);
    const source = clean(scene.source || '', 72);
    const supporting = (scene.supporting || [])
      .map(item => clean(item.detail || item.value || item.label, 45))
      .filter(Boolean)
      .slice(0, 4);
    const quoteCopy = [quote, source ? '來源：' + source : ''].filter(Boolean).join('\n');
    const supportCopy = supporting.length
      ? supporting.map((item, index) => (index + 1) + '. ' + item).join('\n')
      : clean(body, 180) || '依來源資料交叉核對';
    // Evidence uses dedicated body-copy typography rather than forcing long
    // quotes and four supporting points into the generic heading/detail card.
    addEvidenceCard(-400, 20, 900, 500, '核心證據', quoteCopy, roleAccent, 5);
    addEvidenceCard(480, 20, 620, 500, '可核對資料', supportCopy, '#39c6b0', 5);
  } else {
    const quote = clean(scene.quote || body || title, 220);
    // 引言卡補內容（第五輪空框修復）：只放引言＋來源時，卡片就是「標題＋
    // 單行引言」的靜態空卡。內文放 supporting 要點（每點 ≤28 字、最多 2 點，
    // 行數預算：標題 ≤2 行＋內文 ≤2 行，合計 ≤5 行才不會拋錯）；沒有要點
    // 時才退回來源一行。supporting 來自計畫層 synthesize 的
    // supporting_points（fill 階段選出的數據句），不是燒錄字幕的逐字重複。
    // 1000 只是防呆 bound：要點與來源皆由計畫層守預算（每點 ≤28 字），
    // 超長由 addCard 的行數預算拋錯，不在這裡靜靜截斷（與計畫層 fail-loud 一致）。
    const quoteSupporting = (scene.supporting || [])
      .map(item => clean(item.detail || item.value || item.label, 1000))
      .filter(Boolean)
      .slice(0, 3);
    const quoteDetail = quoteSupporting.length
      ? quoteSupporting.join('\n')
      : clean(scene.source || '', 1000);
    addCard(0, 30, 1420, 470, quote, quoteDetail, roleAccent, 0);
  }

  const titleDuration = Math.min(0.55, duration * 0.25);
  const cardDuration = Math.min(0.44, duration * 0.14);
  const cameraJobs = [];
  const cameraTarget = (scene.mediaRole === 'broll' || isChartMedia)
    ? scene.mediaType === 'video' ? mediaVideoRef()
      : scene.mediaType === 'image' ? mediaImageRef() : null
    : null;
  // 位移量依媒體框大小縮放，確保在 1.05 倍起始縮放的邊界內，不會露出框外底色。
  const panX = Math.round(brollFrame.width * 0.016);
  const panY = Math.round(brollFrame.height * 0.02);
  if (cameraTarget && isChartMedia) {
    // 圖表／NotebookLM 圖片：恆速來回漂移（x ping-pong）＋依 motion 的緩慢
    // 縮放，兩者並行（不同屬性，不衝突）。漂移速度恆定，長場景也不會慢到
    // 被判近靜止；pan 方向感由漂移承擔，縮放上限 1.05 保護座標軸標籤。
    cameraJobs.push((function* () {
      let remaining = duration;
      let from = -chartDriftAmp;
      let dir = 1;
      while (remaining > 0.001) {
        const to = dir > 0 ? chartDriftAmp : -chartDriftAmp;
        const segTime = Math.abs(to - from) / chartDriftSpeed;
        if (segTime <= remaining) {
          yield* cameraTarget.x(to, segTime, linear);
          remaining -= segTime;
          from = to;
          dir = -dir;
        } else {
          yield* cameraTarget.x(from + dir * chartDriftSpeed * remaining, remaining, linear);
          remaining = 0;
        }
      }
    })());
    if (isHighImpactBeat && cameraMotion === 'slow_zoom_in') {
      // 破題與張力鏡頭：開場微衝擊推近（1.02→1.035→1.05），漂移照常並行。
      cameraJobs.push((function* () {
        const punch = Math.min(0.45, duration * 0.16);
        yield* cameraTarget.scale(1.035, punch, easeOutCubic);
        if (duration > punch) {
          yield* cameraTarget.scale(chartPunchScale, duration - punch, linear);
        }
      })());
    } else if (cameraMotion === 'slow_zoom_out') {
      cameraJobs.push(cameraTarget.scale(1.02, duration, linear));
    } else {
      cameraJobs.push(cameraTarget.scale(chartZoomInScale, duration, linear));
    }
  } else if (cameraTarget && isHighImpactBeat && cameraMotion === 'slow_zoom_in') {
    // 破題與張力鏡頭採用開場微衝擊推近，強化畫面第一秒吸睛力。
    cameraJobs.push((function* () {
      const punch = Math.min(0.45, duration * 0.16);
      yield* cameraTarget.scale(1.035, punch, easeOutCubic);
      if (duration > punch) {
        yield* cameraTarget.scale(1.075, duration - punch, linear);
      }
    })());
  } else if (cameraTarget && cameraMotion === 'slow_zoom_in') {
    cameraJobs.push(cameraTarget.scale(1.06, duration, linear));
  } else if (cameraTarget && cameraMotion === 'slow_zoom_out') {
    cameraJobs.push(cameraTarget.scale(1.0, duration, linear));
  } else if (cameraTarget && cameraMotion === 'pan_left') {
    cameraJobs.push(cameraTarget.x(-panX, duration, linear));
  } else if (cameraTarget && cameraMotion === 'pan_right') {
    cameraJobs.push(cameraTarget.x(panX, duration, linear));
  } else if (cameraTarget && cameraMotion === 'pan_up') {
    cameraJobs.push(cameraTarget.y(-panY, duration, linear));
  } else if (cameraTarget && cameraMotion === 'pan_down') {
    cameraJobs.push(cameraTarget.scale(1.05, Math.min(1, duration), easeOutCubic));
    cameraJobs.push(cameraTarget.y(panY, duration, linear));
  } else if (cameraTarget && cameraMotion === 'parallax') {
    cameraJobs.push(cameraTarget.scale(1.08, duration, linear));
    cameraJobs.push(cameraTarget.x(-Math.round(panX * 0.6), duration, linear));
  }
  // 圖表關鍵數據強調脈衝（第六輪動態修復，Mo 12-13 要求：關鍵數據突然
  // 變亮／縮放強調）：在口播重點時間（revealTimestamps；沒有時每 6 秒）
  // 閃動一次，深青色閃光 0→0.16→0 約 0.9 秒；與持續漂移並行（不同
  // 節點、不同屬性，不衝突）。
  const chartPulseJob = (scene.mediaRole === 'chart' && cameraTarget)
    ? (function* () {
        const supplied = (scene.revealTimestamps || [])
          .map(Number).filter(t => Number.isFinite(t) && t > 0.5 && t < duration - 1);
        const times = supplied.length ? supplied.slice(0, 4)
          : Array.from({length: Math.max(0, Math.floor(duration / 6))}, (_, i) => 3 + i * 6)
            .filter(t => t < duration - 1).slice(0, 4);
        let now = 0;
        for (const at of times) {
          if (at > now) {
            yield* waitFor(at - now);
            now = at;
          }
          yield* chartFlashRef().opacity(0.16, 0.3, easeOutCubic);
          yield* chartFlashRef().opacity(0, 0.6, easeOutCubic);
          now += 0.9;
        }
      })()
    : waitFor(0.001);
  const suppliedTimes = (scene.revealTimestamps || []).map(Number).filter(Number.isFinite);
  const latestStart = Math.max(0, duration - cardDuration);
  const revealStarts = cardRefs.map((_, index) => {
    const fallback = Math.min(latestStart, duration * (0.18 + index * 0.08));
    return Math.max(0, Math.min(latestStart, suppliedTimes[index] ?? fallback));
  });
  const useSpringReveal = layout.includes('bar') || layout.includes('timeline') || layout.includes('comparison');
  const scaleTiming = useSpringReveal ? easeOutBack : easeOutCubic;
  const revealJobs = cardRefs.map((ref, index) => (function* () {
    yield* waitFor(revealStarts[index]);
    const accentNode = cardAccentRefs[index];
    yield* all(
      ref().opacity(1, cardDuration, easeOutCubic),
      ref().scale(1.015, cardDuration, scaleTiming),
      ref().x(cardTargetX[index], cardDuration, easeOutCubic),
      ref().y(cardTargetY[index], cardDuration, easeOutCubic),
      ...(accentNode ? [
        accentNode().opacity(1, cardDuration, easeOutCubic),
        accentNode().x(cardAccentTargetX[index], cardDuration, easeOutCubic),
        accentNode().y(cardAccentTargetY[index], cardDuration, easeOutCubic),
      ] : []),
      textRefs[index]().opacity(1, cardDuration, easeOutCubic),
      textRefs[index]().x(textTargetX[index], cardDuration, easeOutCubic),
      textRefs[index]().y(textTargetY[index], cardDuration, easeOutCubic),
      ...(detailRefs[index] ? [detailRefs[index]!().opacity(1, cardDuration, easeOutCubic)] : []),
      ...(detailRefs[index] ? [detailRefs[index]!().x(textTargetX[index], cardDuration, easeOutCubic)] : []),
      ...(detailRefs[index] ? [detailRefs[index]!().y(detailTargetY[index], cardDuration, easeOutCubic)] : []),
    );
  })());
  // 全幅 B-roll 已在場景開頭先渲染（見前方 B-roll 分支），投影片標題／
  // 要點疊在素材之上，不再延後到尾端蓋住文字（2026-12-13：slide 2、14
  // 的文字被全幅 B-roll 蓋掉，片中完全沒出現）。
  // 全螢幕人工素材延後建立，確保 Revideo 的繪製順序將影片／圖片放在所有簡報底板、
  // 文字、資訊卡與圖表之上。字幕與主持人由後續外層合成，仍會保持在素材前景。
  if (hasManualMedia && isFullBleedManual) {
    if (scene.mediaType === 'video') {
      yield view.add(
        <Video
          ref={mediaVideoRef}
          src={scene.media}
          decoder={'web'}
          play={true}
          loop={true}
          volume={0}
          x={manualPanelX}
          y={manualPanelY}
          size={manualMediaSize}
          opacity={0}
        />,
      );
    } else {
      yield view.add(
        <Img
          ref={mediaImageRef}
          src={scene.media}
          x={manualPanelX}
          y={manualPanelY}
          size={manualMediaSize}
          opacity={0}
        />,
      );
    }
  }
  const manualMediaJob = hasManualMedia
    ? (function* () {
        const target = scene.mediaType === 'video' ? mediaVideoRef() : mediaImageRef();
        const panel = manualPanelRef();
        let now = 0;
        let visible = false;
        if (manualGapFill || manualWindows.length === 0) {
          // 空檔已由 B-roll 補滿（或沒有排程資訊）：素材框與角框線整幕同步顯示。
          yield* all(
            panel.opacity(1, 0.32, easeOutCubic),
            target.opacity(manualMediaTargetOpacity, 0.32, easeOutCubic),
            ...manualBracketRefs.map(ref => ref().opacity(0.9, 0.32, easeOutCubic)),
            ...manualIdleRefs.map(ref => ref().opacity(0, 0.25, easeOutCubic)),
          );
          now = 0.32;
          visible = true;
        }
        for (let index = 0; index < manualWindows.length; index++) {
          const slot = manualWindows[index];
          const start = Math.max(now, Math.min(duration, slot.start));
          if (start > now) {
            yield* waitFor(start - now);
            now = start;
          }
          // 依這筆素材的 motion 參數以彈性緩動進場位移／縮放，再回到素材框中央。
          target.x(manualPanelX + manualMotionOffsetX(slot.motion));
          target.y(manualPanelY + manualMotionOffsetY(slot.motion));
          target.scale(manualMotionScale(slot.motion));
          const enter = Math.max(0.1, Math.min(0.45, slot.end - start));
          yield* all(
            ...(visible ? [] : [
              panel.opacity(1, Math.min(0.32, enter), easeOutCubic),
              target.opacity(manualMediaTargetOpacity, Math.min(0.32, enter), easeOutCubic),
              ...manualBracketRefs.map(ref => ref().opacity(0.9, Math.min(0.32, enter), easeOutCubic)),
              ...manualIdleRefs.map(ref => ref().opacity(0, Math.min(0.24, enter), easeOutCubic)),
            ]),
            target.x(manualPanelX, enter, easeOutCubic),
            target.y(manualPanelY, enter, easeOutCubic),
            target.scale(1, enter, easeOutCubic),
          );
          visible = true;
          now += enter;
          if (!manualGapFill) {
            // 沒有 B-roll 可補空檔時，素材播完同步淡出素材框與四角定位線，
            // 並切回無框編輯焦點舞台（Ambient Focal），絕不在畫面留下空方框。
            const nextStart = index + 1 < manualWindows.length ? manualWindows[index + 1].start : Infinity;
            const end = Math.min(duration, slot.end);
            if (nextStart - end > 0.6 && end < duration - 0.3) {
              if (end - 0.25 > now) {
                yield* waitFor(end - 0.25 - now);
                now = end - 0.25;
              }
              yield* all(
                panel.opacity(0, 0.25, easeOutCubic),
                target.opacity(0, 0.25, easeOutCubic),
                ...manualBracketRefs.map(ref => ref().opacity(0, 0.25, easeOutCubic)),
                ...manualIdleRefs.map(ref => ref().opacity(1, 0.32, easeOutCubic)),
              );
              now += 0.25;
              visible = false;
            }
          }
        }
      })()
    : waitFor(0.001);
  const titleJobs = isOverlayScene ? [] : [
    titleRef().opacity(titleEnabled ? 1 : 0, titleDuration, easeOutCubic),
    titleRef().y(-330, titleDuration, easeOutCubic),
    titleRef().scale(1, titleDuration, easeOutBack),
    nativeAccentRef().scale([1, 1], Math.min(0.6, duration * 0.28), easeOutCubic),
  ];
  // 所有動畫與整幕時間並行；render.mjs 以 range [0, duration] 決定實際輸出長度。
  yield* all(
    ...titleJobs,
    manualMediaJob,
    ...overlayJobs,
    ...revealJobs,
    ...extraMotionJobs,
    ...cameraJobs,
    chartPulseJob,
    waitFor(duration + 0.05),
  );
});
