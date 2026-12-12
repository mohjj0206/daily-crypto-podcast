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
  // H7（Mo 2026-12-12）：場景句全幅放場景——B-roll 上不疊任何簡報卡片。
  // Python 端不建疊層計畫（overlay=None），這裡也不得用 fallbackOverlay
  // 補一個標題卡回來，否則全幅畫面又被蓋住。
  fullFrameMedia?: boolean;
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
  // H6：數據對照版型的巨大數字與結論橫條（InvestorsTW 規格）；
  // 文件／新聞版型的逐段內容（每段一段文字＋出現時間）。
  leftBigNumber?: string;
  rightBigNumber?: string;
  conclusionBar?: string;
  paragraphs?: Array<{text?: string; revealAt?: number}>;
  supporting?: VisualItem[];
  revealTimestamps?: number[];
  manualMediaStart?: number;
  manualMediaDuration?: number;
  manualMediaPosition?: 'left' | 'right' | 'left_wide' | 'right_wide' | 'full_background' | 'full_overlay';
  manualMediaMotion?: string;
  manualMediaFit?: 'contain' | 'cover';
  manualWindows?: ManualWindow[];
  manualGapFill?: boolean;
  overlay?: OverlayPlan | null;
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
// 與 Python media/slide_overlay_plan.py 的 _wrap_greedy 同規則：
// 英數字串（代號、日期、百分比，如 MVRV、evergreen、2026-12-11）視為一個
// 不可拆的詞，不從中間斷開；行首不放收尾標點，行尾不放開頭括號；
// 超過 maxLines 時在最後一行結尾加「…」。舊版逐字換行會把 MVRV 拆成
// MV／RV、把 evergreen 拆成 e／vergreen、把溫度計拆成溫度／計。
const TOKEN_RE = /[A-Za-z0-9$#@][A-Za-z0-9._\-+/%$#@&',:]*[A-Za-z0-9%]|[A-Za-z0-9]|\s+|./g;
const NO_LINE_START = new Set('，。、；：！？）」』》〉】…—％%,.;:!?)]}·・'.split(''));
const NO_LINE_END = new Set('「『（《〈【([{“‘'.split(''));
const wrapForBox = (value: unknown, width: number, fontSize: number, maxLines: number, rejectOverflow = false): string => {
  const source = String(value ?? '').replace(/\r/g, '').trim();
  if (!source) return '';
  // 水平留白：行寬預留 1.5 個字級，避免文字貼到框邊（版面幾何契約）；
  // 行尾標點懸掛與截斷改用不含留白的硬上限，與 Python 遙測同一組定義。
  const maxWidth = Math.max(fontSize * 4, width - fontSize * 1.5);
  const limit = Math.max(fontSize * 3, width);
  const softLimit = maxWidth;
  // 全形標點與假名也是全形寬度；只把漢字當全形會低估行寬而溢出文字框。
  const glyphWidth = (char: string): number => /[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]/.test(char)
    ? fontSize * 1.04 : /[MW@#%]/.test(char) ? fontSize * 0.9
      : /[A-Z0-9]/.test(char) ? fontSize * 0.64 : fontSize * 0.56;
  const textWidth = (text: string): number =>
    Array.from(text).reduce((sum, char) => sum + glyphWidth(char), 0);
  const lines: string[] = [];
  for (const paragraph of source.split(/\n+/)) {
    const cleaned = paragraph.split(/\s+/).join(' ');
    if (!cleaned) continue;
    let line: string[] = [];
    let used = 0;
    for (const token of cleaned.match(TOKEN_RE) ?? []) {
      if (/^\s+$/.test(token)) {
        if (line.length && line[line.length - 1] !== ' ') {
          line.push(' ');
          used += glyphWidth(' ');
        }
        continue;
      }
      const pieces = textWidth(token) <= softLimit ? [token] : Array.from(token);
      for (const piece of pieces) {
        const pieceWidth = textWidth(piece);
        if (!line.length || used + pieceWidth <= softLimit) {
          line.push(piece);
          used += pieceWidth;
          continue;
        }
        if (NO_LINE_START.has(piece) && used + pieceWidth <= limit) {
          line.push(piece);
          used += pieceWidth;
          continue;
        }
        const carried: string[] = [];
        while (line.length && (line[line.length - 1] === ' ' || NO_LINE_END.has(line[line.length - 1]))) {
          const last = line.pop()!;
          if (last !== ' ') carried.unshift(last);
        }
        if (line.length) lines.push(line.join('').replace(/\s+$/, ''));
        line = [...carried, piece];
        used = textWidth(line.join(''));
      }
    }
    if (line.length) lines.push(line.join('').replace(/\s+$/, ''));
  }
  if (lines.length > maxLines) {
    if (rejectOverflow) {
      throw new Error('Evidence 文字超出可用行數：' + lines.length + ' 行 > ' + maxLines + ' 行');
    }
    const clipped = lines.slice(0, maxLines);
    let last = clipped[maxLines - 1].replace(/[，、；：,;:。. ]+$/, '');
    while (last && textWidth(last + '…') > limit) last = last.slice(0, -1);
    clipped[maxLines - 1] = last.replace(/[，、；：,;: ]+$/, '') + '…';
    return clipped.join('\n');
  }
  return lines.join('\n');
};
const cleanLines = (values: unknown[], max = 90): string =>
  values.map(value => clean(value, max)).filter(Boolean).join('\n');
 
const chartAxisLabel = (value: unknown): string => {
  const label = clean(value, 28);
  const isoDate = label.match(/^\d{4}[-/]([01]\d)[-/]([0-3]\d)$/);
  if (isoDate) return isoDate[1] + '/' + isoDate[2];
  const chineseDate = label.match(/^\d{4}年([01]?\d)月([0-3]?\d)日?$/);
  if (chineseDate) return chineseDate[1].padStart(2, '0') + '/' + chineseDate[2].padStart(2, '0');
  return label.length > 12 ? label.slice(0, 11) + '…' : label;
};

// 舊版 payload 沒有 overlay 時的保底：至少把標題正確排在標題列上。
const fallbackOverlay = (title: string, fontSize: number): OverlayPlan => {
  const text = wrapForBox(title, 1640, fontSize, 2);
  const lineCount = text ? text.split('\n').length : 0;
  return {
    rects: [{x: 0, y: -330, width: 1720, height: 180, radius: 18, fill: 'rgba(22,44,72,0.92)', keys: [[0, 1]]}],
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
  const layout = clean(scene.layout || 'evidence', 32).toLowerCase();
  // J-R2/J-R3：數據幕（comparison/versus/document/news/data/metric/bar/chart）
  // 是全幅投影片，背後不得放影片；同時是第二道關——即使 Python 端漏擋，
  // 影片媒體在這裡也會被作廢，絕不以 B-roll 當投影片背景。
  const DATA_SLIDE_TOKENS = ['comparison', 'versus', 'document', 'news', 'data', 'metric', 'bar', 'chart'];
  const isDataSlide = DATA_SLIDE_TOKENS.some(token => layout === token || layout.startsWith(token))
    || (scene.chart?.points?.length || 0) >= 2
    || Boolean((scene as any).chartSpec || (scene as any).chart_spec);
  // Q-R2：book_manual（釘選／人工素材）不受此限——Python 端已明確保留
  // 它（_select_source_media），且 P 輪疊層計畫在影片窗口內只留標題列、
  // 投影片內容延到窗口結束才出現，影片不是「投影片背景」。舊寫法連
  // book_manual 一起作廢，P 輪 15 支釘選因此只看得見 5 支（數據幕
  // comparison／document／metrics／news 全滅）。
  if (isDataSlide && scene.mediaType === 'video' && scene.mediaRole !== 'book_manual') {
    (scene as any).media = '';
    (scene as any).mediaType = null;
    if (scene.mediaRole === 'broll') (scene as any).mediaRole = 'native';
  }
  const title = clean(scene.title || '本集重點', 48);
  const titleFontSize = title.length > 36 ? 36 : title.length > 28 ? 42 : title.length > 18 ? 48 : 58;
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
  const roleAccent = role === 'tension' || role === 'counterpoint'
    ? '#e77d67'
    : role === 'mechanism' || role === 'evidence'
      ? '#39c6b0'
      : '#e7b65c';
  const isHighImpactBeat = role === 'hook' || role === 'tension' || role === 'counterpoint'
    || visualBeat === 'cinematic_hook' || visualBeat === 'visual_conflict';
  const isManualMedia = scene.mediaRole === 'book_manual';
  // B-roll 與人工素材場景的所有文字都走疊層計畫；原生版型（卡片、圖表）維持原邏輯。
  const isOverlayScene = scene.mediaRole === 'broll' || isManualMedia;
  // H7：全幅場景幕不畫疊層——overlay 用空計畫，不用 fallbackOverlay 補標題卡。
  const isFullFrameMedia = scene.mediaRole === 'broll' && Boolean(scene.fullFrameMedia);
  const overlay: OverlayPlan = isFullFrameMedia
    ? {}
    : isOverlayScene
      ? (scene.overlay && Array.isArray(scene.overlay.texts) ? scene.overlay : fallbackOverlay(title, titleFontSize))
      : {};
  const roleGlow = overlay?.theme?.glow
    || (role === 'tension' || role === 'counterpoint'
      ? 'rgba(231,125,103,0.18)'
      : role === 'mechanism' || role === 'evidence'
        ? 'rgba(57,198,176,0.16)'
        : 'rgba(245,197,107,0.15)');
  const overlayFade = Math.max(0.05, Number(overlay.fadeSeconds || 0.3));
  // I4：鏡頭運動不限 broll——原生幕也要有整體推近／平移；但 J-R2 之後
  // 相機不再移動整幅 view（標題與卡片留在靜態層），只作用在媒體節點
  // 本身（見下方 cameraTarget）。沒有媒體的原生幕就沒有相機運動，
  // 動感改由卡片 reveal 與 J-R4 的切短節拍提供。
  const cameraMotion = clean(scene.motion || 'static', 32);
  // 媒體框由疊層計畫依版型決定（全幅、左右分割、上下橫帶），文字欄永遠落在框外或底板上。
  const brollFrame = scene.mediaRole === 'broll' && overlay.mediaFrame
    ? overlay.mediaFrame
    : {x: 0, y: 0, width: 1920, height: 1080, framed: false};
  // J-R2：原生幕的相機改作用在媒體節點上（見 cameraTarget），平移類
  // 運動同樣需要 1.05 起始縮放才不會露出邊緣。
  const mediaInitialScale = (scene.mediaRole === 'broll' || scene.mediaRole === 'native')
    && ['slow_zoom_out', 'pan_left', 'pan_right', 'pan_up', 'parallax'].includes(cameraMotion)
    ? 1.05 : 1;
  // B-roll（全螢幕與否）一律在背景層加入，不再區分 full-bleed：全幅影片
  // 與非全幅媒體同一位置，在 dimmer／scrim／標題之前，避免蓋住簡報層。
  const titleRef = createRef<Txt>();

  view.fill('#1a2f4a');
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
    view.add(<Rect width={1920} height={1080} fill={'#1a2f4a'} />);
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
        fill={'#1a2f4a'}
        stroke={isFullBleedManual ? 'rgba(0,0,0,0)' : 'rgba(245,197,107,0.82)'}
        lineWidth={isFullBleedManual ? 0 : 3}
        opacity={0}
      />,
    );
    if (isFullBleedManual) {
      // 全螢幕人工素材放在背景層：與非全螢幕人工素材同一位置加入，
      // 在 dimmer／scrim／標題／資訊卡之前，畫面與標題可以同時看見。
      // 字幕與主持人由後續外層合成，仍會保持在素材前景。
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
    } else if (scene.mediaType === 'video') {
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
  } else if (scene.media && scene.mediaType === 'video') {
    // B-roll 一律在背景層加入（全螢幕與非全螢幕同一位置），在 dimmer／
    // scrim／標題／數據卡之前：不透明全幅影片不再蓋住標題與資訊層。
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
        <Img ref={mediaImageRef} src={scene.media}
          scale={mediaInitialScale} size={[brollFrame.width, brollFrame.height]} />
      </Rect>,
    );
  }
  // 側欄人工素材是觀眾要看的主體，不再蓋上整片暗化層。
  const mediaDimmer = isManualMedia ? (isFullBleedManual ? 0.14 : 0)
    : scene.mediaRole === 'broll' ? 0.14
      : scene.mediaRole === 'notebooklm' || scene.mediaRole === 'chart' || scene.mediaRole === 'native' ? 0.08 : 0.18;
  if (mediaDimmer > 0) {
    view.add(<Rect width={1920} height={1080} fill={`rgba(5,8,14,${mediaDimmer})`} />);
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
        width={210}
        height={42}
        radius={21}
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
        width={190}
        height={32}
        textAlign={'center'}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={22}
        fontWeight={800}
        fill={focal.accent || roleAccent}
        opacity={manualIdleInitialOpacity}
      >
        {clean(focal.badge || '重點脈絡', 12)}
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
        fontSize={hasMetric ? 64 : 38}
        fontWeight={900}
        lineHeight={'124%'}
        fill={hasMetric ? (focal.accent || roleAccent) : '#fff4d6'}
        opacity={manualIdleInitialOpacity}
      >
        {hasMetric
          ? clean(focal.metricValue, 16)
          : wrapForBox(focal.headline || title, focalWidth, 38, 3)}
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
          height={78}
          textAlign={'center'}
          textWrap={false}
          fontFamily={'Noto Sans CJK TC'}
          fontSize={28}
          fontWeight={700}
          lineHeight={'130%'}
          fill={'#e8edf5'}
          opacity={manualIdleInitialOpacity}
        >
          {wrapForBox(focal.metricLabel || focal.headline || '', focalWidth, 28, 2)}
        </Txt>,
      );
    }
  }

  // 右上安全邊距角色標籤徽章：不干擾主標題與媒體區，提升節目識別度與段落轉場感。
  const editorialBadgeText = clean(overlay.theme?.badge || '', 12);
  if (editorialBadgeText && scene.mediaRole !== 'chart' && scene.mediaRole !== 'notebooklm') {
    view.add(
      <Rect
        x={785}
        y={-474}
        width={190}
        height={38}
        radius={19}
        fill={'rgba(6,13,24,0.82)'}
        stroke={roleAccent}
        lineWidth={1.5}
      />,
    );
    view.add(
      <Txt
        x={785}
        y={-474}
        width={172}
        height={28}
        textAlign={'center'}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={20}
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
  // H6：文件／新聞版型自帶深色標題（白卡內），全域淺色標題會與白卡
  // 撞色看不見，改由 document 分支自己畫標題。
  const isDocumentLayout = layout.includes('document') || layout.includes('news');
  const titleEnabled = !isOverlayScene
    && scene.mediaRole !== 'chart' && scene.mediaRole !== 'notebooklm' && !duplicateQuoteTitle
    && !isDocumentLayout;
  const nativeAccentRef = createRef<Rect>();
  const nativeProgressRef = createRef<Rect>();
  const nativeProgressDotRef = createRef<Rect>();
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
        {wrapForBox(title, 1580, titleFontSize, 2)}
      </Txt>,
    );
    view.add(<Rect ref={nativeAccentRef} x={-690} y={-245} width={260} height={8} radius={4} fill={roleAccent} scale={[0.05, 1]} />);
    if (scene.mediaRole === 'native') {
      // 原生簡報安全區底緣進度光軌，提供持續的視覺節奏感。
      // H6：舊光軌只有 4px、逐幀差異量不到（item 14 判定靜止）。
      // 加粗到 6px 並在軌頭加一顆 14px 亮點，全程等速前進，
      // 讓原生幕每 5 秒取幀都有可量測的畫面變化。
      // I4：亮點 14px 在 1920 寬畫面仍太小，放大到 20px。
      view.add(<Rect x={0} y={321} width={1800} height={6} radius={3} fill={'rgba(255,255,255,0.12)'} />);
      view.add(<Rect ref={nativeProgressRef} x={-900} y={321} width={0} height={6} radius={3} fill={roleAccent} />);
      view.add(<Rect ref={nativeProgressDotRef} x={-900} y={321} width={20} height={20} radius={10} fill={'#ffd166'} />);
    }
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
  // H7：全幅場景幕不疊任何資訊層，焦點膠囊也不畫。
  if (
    isOverlayScene
    && !isFullFrameMedia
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
        height={178}
        radius={22}
        fill={'rgba(22,44,72,0.92)'}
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
        y={kpiY - 82 + 20}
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
        y={kpiY - 16 + 20}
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
        y={kpiY + 46 + 20}
        width={420}
        height={40}
        textAlign={'center'}
        textWrap={false}
        fontFamily={'Noto Sans CJK TC'}
        fontSize={24}
        fontWeight={700}
        fill={'#e8edf5'}
        opacity={0}
      >
        {clean(overlay.heroMetric.label || overlay.theme?.badge || '關鍵指標', 16)}
      </Txt>,
    );
    overlayJobs.push((function* () {
      yield* waitFor(Math.min(0.45, duration * 0.16));
      yield* all(
        kpiCardRef().opacity(1, 0.36, easeOutCubic),
        kpiCardRef().y(kpiY, 0.36, easeOutCubic),
        kpiCardRef().scale(1, 0.42, easeOutBack),
        kpiBarRef().opacity(1, 0.36, easeOutCubic),
        kpiBarRef().y(kpiY - 82, 0.36, easeOutCubic),
        kpiValRef().opacity(1, 0.36, easeOutCubic),
        kpiValRef().y(kpiY - 16, 0.36, easeOutCubic),
        kpiLblRef().opacity(1, 0.36, easeOutCubic),
        kpiLblRef().y(kpiY + 46, 0.36, easeOutCubic),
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
    const barY = y - h / 2 + 8;
    cardAccentTargetX.push(x);
    cardAccentTargetY.push(barY);
    textTargetX.push(x);
    const safeHeading = clean(heading, 220); // Q-R1：標題不得以 clean() 的
    // 字數上限靜默截斷——147 字引言曾被切成 52 字（P 輪 slide 51 停在
    // 「低於 1 是大家」）。上限改為 220（與 Python _text 上限一致），
    // 超長標題由下方 fit 迴圈以 rejectOverflow 偵測、Python 端
    // preflight 拆頁；渲染端絕不靜默切句。
    // J-R2：內文保留換行分段——clean() 會把 '\n' 壓成空格，兩點併成
    // 一行才超高被截。逐行 clean 再以 '\n' 接回，wrapForBox 會把
    // 每點各排一行，不再跨點斷句。
    const safeDetail = String(detail ?? '').split('\n')
      .map(part => clean(part, 120)).filter(Boolean).join('\n');
    // J-R2：卡片文字不得以「…」截斷。字級 42→36→30 逐檔試、內文行數
    // 2→3 逐檔試，wrapForBox 用 rejectOverflow=true 偵測真溢出（拋錯
    // 即換下一組）；全部組合都不行時，在子句邊界截短內文，絕不輸出
    // 「…」。42px 是驗收下限（item 6），優先保住 42px。
    // 只有標題、沒有內文的卡片（如流程步驟）：標題可用 3 行，卡高夠時可用 4 行，
    // 否則 42px 下流程句一定被截斷；有內文時標題仍限 2 行，留空間給內文。
    let fittedFontSize = 42;
    let detailFontSize = 42;
    // innerWidth/innerHeight 必須在 headingMaxLines 之前宣告：標題-only
    // 卡片（safeDetail 為空）會讀 innerHeight 決定行數；const 在宣告前
    // 讀取是 TDZ ReferenceError，整幕渲染直接死亡（run 48917004431）。
    // 順序與 addEvidenceCard 一致：先算內框尺寸，再用它排版。
    const innerWidth = Math.max(120, w - 112);
    const innerHeight = Math.max(100, h - 88);
    const headingMaxLines = safeDetail ? 2 : (innerHeight >= 260 ? 4 : 3);
    let detailMaxLines = 2;
    let fittedHeading = '';
    let fittedDetail = '';
    let headingLineCount = 0;
    let detailLineCount = 0;
    let headingHeight = 0;
    let detailHeight = 0;
    let textGap = safeDetail ? 20 : 0;
    let totalTextHeight = 0;
    let fitted = false;
    outer: for (const tryFontSize of [42, 36, 30]) {
      for (let tryMaxLines = 2; tryMaxLines <= 3; tryMaxLines++) {
        let candidateHeading = '';
        let candidateDetail = '';
        try {
          candidateHeading = wrapForBox(safeHeading, innerWidth, tryFontSize, headingMaxLines, true);
          candidateDetail = safeDetail
            ? wrapForBox(safeDetail, innerWidth, tryFontSize, tryMaxLines, true)
            : '';
        } catch {
          continue;
        }
        const hLines = candidateHeading ? candidateHeading.split('\n').length : 0;
        const dLines = candidateDetail ? candidateDetail.split('\n').length : 0;
        // Reserve extra leading around CJK glyphs; Txt's visual glyph bounds can
        // exceed its nominal font-size line box on the production font.
        const hHeight = Math.max(0, hLines * tryFontSize * 1.48 + 14);
        const dHeight = Math.max(0, dLines * tryFontSize * 1.48 + 14);
        const gap = candidateDetail ? Math.max(20, Math.round(tryFontSize * 0.72)) : 0;
        if (hHeight + gap + dHeight <= innerHeight) {
          fittedHeading = candidateHeading;
          fittedDetail = candidateDetail;
          headingLineCount = hLines;
          detailLineCount = dLines;
          headingHeight = hHeight;
          detailHeight = dHeight;
          textGap = gap;
          totalTextHeight = hHeight + gap + dHeight;
          fittedFontSize = tryFontSize;
          detailFontSize = tryFontSize;
          detailMaxLines = tryMaxLines;
          fitted = true;
          break outer;
        }
      }
    }
    if (!fitted) {
      // 最後手段：內文只保留第一子句（；／，／。邊界），逐字縮短直到
      // 30px／2 行放得下；標題同樣 30px 重排。仍放不下就只留標題，
      // 絕不輸出「…」——Python 端預檢（revideo_renderer 像素預算）
      // 應先擋下這種內文，這裡只是渲染端保底。
      const firstClause = safeDetail.split(/[；;，,。]/)[0] || safeDetail;
      try {
        fittedHeading = wrapForBox(safeHeading, innerWidth, 30, headingMaxLines, true);
      } catch {
        // Q-R1：最後手段也不得以「…」截斷標題——Python 端 preflight
        // 應先拆頁，走到這裡就是 preflight 漏網，直接炸掉整幕，不要
        // 讓觀眾看到沒寫完的句子。
        throw new Error('卡片標題超出可用行數（30px／' + headingMaxLines + ' 行仍放不下）：' + safeHeading.slice(0, 40));
      }
      let clause = firstClause;
      fittedDetail = '';
      while (clause) {
        try {
          fittedDetail = wrapForBox(clause, innerWidth, 30, 2, true);
          break;
        } catch {
          clause = clause.slice(0, -1);
        }
      }
      fittedFontSize = 30;
      detailFontSize = 30;
      detailMaxLines = 2;
      headingLineCount = fittedHeading ? fittedHeading.split('\n').length : 0;
      detailLineCount = fittedDetail ? fittedDetail.split('\n').length : 0;
      headingHeight = Math.max(0, headingLineCount * 30 * 1.48 + 14);
      detailHeight = Math.max(0, detailLineCount * 30 * 1.48 + 14);
      textGap = fittedDetail ? Math.max(20, Math.round(30 * 0.72)) : 0;
      totalTextHeight = headingHeight + textGap + detailHeight;
    }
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
        height={h}
        radius={24}
        fill={'rgba(22,44,72,0.97)'}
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
    detailFontSize: number, detailMaxLines: number,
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
    const headingFontSize = 42;
    const headingHeight = headingFontSize * 1.42 + 12;
    const textGap = detail ? 16 : 0;
    // H1（run 48919217824 R1）：Evidence 內文超過 5 行時舊程式直接 throw，
    // 預檢否決的 S2／S4 因此重製失敗、只能留著被否決的 B-roll。改為降級：
    // 先縮字級（42→36→30px），再縮行數（5→1 行），一定塞得進卡片；
    // Q-R1：降級絕不能以「…」截斷——wrapForBox 必須用 rejectOverflow=true
    // 偵測真溢出（舊寫法接受被截斷的候選，P 輪 evidence 右卡第 3 項
    // 「留意賣…」、第 4 項消失）。放不下就換下一組字級／行數，全部
    // 不行就 throw；Python 端 preflight 應先拆頁，走到這裡就是漏網。
    let fittedDetail = '';
    let fittedFontSize = detailFontSize;
    let fittedMaxLines = detailMaxLines;
    let detailHeight = 0;
    outer: for (const tryFontSize of [detailFontSize, 36, 30]) {
      for (let tryMaxLines = detailMaxLines; tryMaxLines >= 1; tryMaxLines -= 1) {
        let candidate = '';
        try {
          candidate = wrapForBox(detail, innerWidth, tryFontSize, tryMaxLines, true);
        } catch {
          continue;
        }
        const lineCount = candidate ? candidate.split('\n').length : 0;
        const height = lineCount ? lineCount * tryFontSize * 1.34 + 12 : 0;
        if (headingHeight + textGap + height <= innerHeight) {
          fittedDetail = candidate;
          fittedFontSize = tryFontSize;
          fittedMaxLines = tryMaxLines;
          detailHeight = height;
          break outer;
        }
      }
    }
    if (!fittedDetail && detail) {
      throw new Error('Evidence 內文超出卡片（30px／1 行仍放不下）：' + detail.slice(0, 40));
    }
    detailFontSize = fittedFontSize;
    detailMaxLines = fittedMaxLines;
    const groupTop = y - (headingHeight + textGap + detailHeight) / 2;
    const headingY = groupTop + headingHeight / 2;
    const detailY = groupTop + headingHeight + textGap + detailHeight / 2;
    textTargetY.push(headingY);
    detailTargetY.push(detailY);
    const entranceY = 24;
    view.add(
      <Rect ref={card} x={x} y={y + entranceY} width={w} height={h}
        radius={24} fill={'rgba(22,44,72,0.97)'} stroke={accent} lineWidth={3} opacity={0} />,
    );
    view.add(
      <Rect ref={topBar} x={x} y={barY + entranceY} width={Math.max(120, w - 56)} height={6}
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
          fontFamily={'Noto Sans CJK TC'} fontSize={detailFontSize} fontWeight={650}
          lineHeight={'128%'} fill={'#e8edf5'} opacity={0}>{fittedDetail}</Txt>,
      );
    }
  };

  // I4：巨大數字逐句出現——revealTimestamps 是口播逐句起始秒（H 輪冷熱區間
  // 幕為 [5.956, 20.995, 37.509, 52.198]）。左大數字跟第一句、右大數字
  // 跟第二句、結論橫條跟第三句；沒有時間戳時退回舊固定時間。
  // 放在版型分支之前：suppliedTimes 定義在 1509 行，分支裡引用它會踩
  // TDZ（F 輪 run 48917004431 的同類錯誤）。
  const revealTimes = (scene.revealTimestamps || []).map(Number).filter(Number.isFinite);
  const revealAt = (index: number, fallback: number) =>
    Math.max(0, Math.min(duration - 0.5, revealTimes[index] ?? fallback));

  if (scene.mediaRole !== 'native') {    // Real footage, chart images and NotebookLM pages stay visually dominant.
    // B-roll／人工素材的標題與重點已由上方的疊層計畫繪製；圖表與 NotebookLM
    // 頁面本身就是完整版面，不再疊加第二層卡片。
  } else if (layout.includes('bar') && (scene.chart?.points?.length || 0) >= 2) {
    const points = (scene.chart?.points || []).slice(0, 5);
    const maxValue = Math.max(1, ...points.map(point => Math.abs(Number(point.value || 0))));
    const chartWidth = Math.min(1450, points.length * 245);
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
        // 最多三行、每行 26px × 120%：文字框 222～318，落在上方 80% 安全區內。
        <Txt ref={text} x={x} y={270} width={gap - 12} height={96}
          textAlign={'center'} textWrap={false} fontFamily={'Noto Sans CJK TC'}
          fontSize={26} fontWeight={700} lineHeight={'120%'} fill={'#f7f8fa'} opacity={0}>
          {wrapForBox(chartAxisLabel(point.label || ('項目 ' + (index + 1))) + '\n' + clean(point.display || point.value, 24), gap - 12, 26, 3)}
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
      const heroVal = clean(item.value || '', 20);
      const labelText = clean(item.label || item.title || '', 28);
      const detailText = clean(item.detail || '', 60);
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
        // Q-R1：內文字體下限 42px：卡片副標固定 42px，最多 2 行，寧可刪字不縮字。
        // 副標超出行數時以「…」截斷是靜默截斷（與 P 輪 evidence 同類缺陷）：
        // rejectOverflow 偵測到就直接炸掉，Python 端 preflight 應先拆頁。
        const subWrapped = wrapForBox(subCopy, innerW, 42, 2, true);
        const subLines = subWrapped ? subWrapped.split('\n').length : 1;
        const subHeight = Math.round(subLines * 42 * 1.44 + 14);
        const groupTop = 35 - (valHeight + 22 + subHeight) / 2;
        const valY = groupTop + valHeight / 2;
        const subY = groupTop + valHeight + 22 + subHeight / 2;
        textTargetY.push(valY);
        detailTargetY.push(subY);
        view.add(
          <Rect ref={card} x={x} y={35 + 26} width={width} height={400} radius={24}
            fill={'rgba(22,44,72,0.97)'} stroke={accent} lineWidth={3} opacity={0} />,
        );
        view.add(
          <Rect ref={topBar} x={x} y={35 - 200 + 8 + 26} width={Math.max(120, width - 56)} height={6}
            radius={3} fill={accent} opacity={0} />,
        );
        view.add(
          <Txt ref={valRef} x={x} y={valY + 26} width={innerW} height={valHeight}
            textAlign={'center'} textWrap={false} fontFamily={'Noto Sans CJK TC'}
            fontSize={valFont} fontWeight={900} lineHeight={'124%'} fill={accent} opacity={0}>
            {heroVal}
          </Txt>,
        );
        view.add(
          <Txt ref={subRef} x={x} y={subY + 26} width={innerW} height={subHeight}
            textAlign={'center'} textWrap={false} fontFamily={'Noto Sans CJK TC'}
            fontSize={42} fontWeight={700} lineHeight={'134%'} fill={'#edf2f7'} opacity={0}>
            {subWrapped}
          </Txt>,
        );
      } else {
        addCard(x, 35, width, 400, clean(item.label || item.title || item.value || item.detail || '關鍵數據', 32),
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
        <Txt ref={text} x={x} y={130} width={Math.min(360, gap ? gap - 40 : 620)} height={180}
          textAlign={'center'} textWrap={false} fontFamily={'Noto Sans CJK TC'}
          fontSize={42} fontWeight={700} lineHeight={'122%'} fill={'#f7f8fa'} opacity={0}>
          {wrapForBox([item.time || item.date, item.label || item.title, item.detail || item.value].map(value => clean(value, 70)).filter(Boolean).join('\n'), Math.min(360, gap ? gap - 40 : 620), 42, 3, true)}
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
      // 流程卡高 360：標題-only 的卡片可用 4 行 42px（內高 272 ≥ 4 行所需 262），
      // 320 高的卡片 3 行是上限，S1「以 2026-12-11 前可查證的公開資料」會被截掉 2 字。
      addCard(x, 45, width, 360,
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
    // H6：帶巨大數字的數據對照（InvestorsTW 規格）：數字放大到版面主角，
    // 卡片下移縮高，結論橫條收尾；無巨大數字時維持原版面。
    const hasBigNumbers = Boolean(scene.leftBigNumber && scene.rightBigNumber);
    const cardY = hasBigNumbers ? 130 : 35;
    // J-R2：帶巨大數字時卡高 300→350——42px 下標題 1 行＋內文 2 行
    // 共需約 244px，300px 卡的內高 212px 根本塞不下，舊程式只能把
    // 內文截成 1 行加「…」。350px 卡內高 262px，42px／2 行放得下；
    // 卡底 y=305，仍在進度光軌（y=321）與結論橫條（y=345）之上。
    const cardH = hasBigNumbers ? 350 : 380;
    addCard(-430, cardY, 760, cardH, scene.leftTitle || '支持因素', cleanLines(left, 90) || '目前可確認的支持因素', '#36bfa5', 0);
    addCard(430, cardY, 760, cardH, scene.rightTitle || '限制與風險', cleanLines(right, 90) || '仍需留意的限制與風險', '#e77d67', 1);
    if (hasBigNumbers) {
      const leftBigRef = createRef<Txt>();
      const rightBigRef = createRef<Txt>();
      view.add(
        <Txt ref={leftBigRef} x={-430} y={-150} width={700} height={190}
          textAlign={'center'} fontFamily={'Noto Sans CJK TC'}
          fontSize={150} fontWeight={900} fill={'#ffd166'} scale={0.6} opacity={0}>
          {scene.leftBigNumber}
        </Txt>,
      );
      view.add(
        <Txt ref={rightBigRef} x={430} y={-150} width={700} height={190}
          textAlign={'center'} fontFamily={'Noto Sans CJK TC'}
          fontSize={150} fontWeight={900} fill={'#34d399'} scale={0.6} opacity={0}>
          {scene.rightBigNumber}
        </Txt>,
      );
      // I4：左右巨大數字分開出現——左數字跟第一句口播、右數字跟第二句，
      // 不再兩顆同時彈出（舊寫法同一個 waitFor）。
      extraMotionJobs.push((function* () {
        yield* waitFor(revealAt(0, Math.min(0.45, duration * 0.16)));
        yield* all(
          leftBigRef().opacity(1, 0.42, easeOutCubic),
          leftBigRef().scale(1, 0.42, easeOutBack),
        );
      })());
      extraMotionJobs.push((function* () {
        yield* waitFor(revealAt(1, revealAt(0, Math.min(0.45, duration * 0.16)) + 0.5));
        yield* all(
          rightBigRef().opacity(1, 0.42, easeOutCubic),
          rightBigRef().scale(1, 0.42, easeOutBack),
        );
      })());
      if (scene.conclusionBar) {
        // 結論橫條改為無底板的金色文字行，放在進度光軌（y=321）之下、
        // 字幕區之上（y=345，約螢幕 885–925）：有底板的橫條會蓋住光軌、
        // 再往下又會撞字幕。
        const barTxtRef = createRef<Txt>();
        view.add(
          <Txt ref={barTxtRef} x={0} y={345} width={1560} height={60}
            textAlign={'center'} fontFamily={'Noto Sans CJK TC'}
            fontSize={40} fontWeight={800} fill={'#ffd166'} opacity={0}>
            {scene.conclusionBar}
          </Txt>,
        );
        // I4：結論橫條跟第三句口播出現（舊寫法固定 duration*0.35）。
        extraMotionJobs.push((function* () {
          yield* waitFor(revealAt(2, Math.min(1.0, duration * 0.35)));
          yield* barTxtRef().opacity(1, 0.3, easeOutCubic);
        })());
      }
    }
    const vsRingRef = createRef<Rect>();
    const vsTxtRef = createRef<Txt>();
    // 雙圈金色對決圓章：讓紅綠雙欄對比擁有明確的視覺撞擊焦點。
    view.add(
      <Rect ref={vsRingRef} x={0} y={cardY} width={114} height={114} radius={57}
        fill={'#1a2f4a'} stroke={'#f5c56b'} lineWidth={4} scale={0.4} opacity={0} />,
    );
    view.add(
      <Txt ref={vsTxtRef} x={0} y={cardY} fontSize={44} fontWeight={900} fill={'#f5c56b'} scale={0.4} opacity={0}>VS</Txt>,
    );
    extraMotionJobs.push((function* () {
      // I4：VS 圓章跟第一句口播（左大數字）一起出現。
      yield* waitFor(revealAt(0, Math.min(0.45, duration * 0.16)));
      yield* all(
        vsRingRef().opacity(1, 0.36, easeOutCubic),
        vsRingRef().scale(1, 0.42, easeOutBack),
        vsTxtRef().opacity(1, 0.36, easeOutCubic),
        vsTxtRef().scale(1, 0.42, easeOutBack),
      );
    })());
  } else if (isDocumentLayout) {
    // H6：InvestorsTW 文件／新聞版型：羊皮紙底＋白文件卡＋逐段藍底亮起。
    // 新聞版型與文件版型共用結構（標題＋來源＋內文逐段），照片由
    // B-roll／manual 媒體擔任，不另加佔位圖。卡片以 scale 0.96→1
    // 進場（radial_zoom 的平價替代：中心放大＋淡入）。
    const paragraphs = (scene.paragraphs || []).slice(0, 4);
    const isNews = layout.includes('news');
    const cardRef = createRef<Rect>();
    const docTitleRef = createRef<Txt>();
    const docSourceRef = createRef<Txt>();
    view.add(<Rect width={1920} height={1080} fill={'#e9dfc8'} />);
    view.add(
      <Rect ref={cardRef} x={0} y={10} width={1640} height={860} radius={24}
        fill={'#ffffff'} opacity={0} scale={0.96} />,
    );
    view.add(
      <Txt ref={docTitleRef} x={0} y={-360} width={1480} height={110}
        textAlign={'left'} textWrap={true} fontFamily={'Noto Sans CJK TC'}
        fontSize={52} fontWeight={900} fill={'#1f2937'} opacity={0}>
        {wrapForBox(title, 1400, 52, 2, true)}
      </Txt>,
    );
    if (isNews && scene.source) {
      view.add(
        <Txt ref={docSourceRef} x={0} y={-290} width={1480} height={40}
          textAlign={'left'} fontFamily={'Noto Sans CJK TC'}
          fontSize={28} fontWeight={700} fill={'#6b7280'} opacity={0}>
          {scene.source}
        </Txt>,
      );
    }
    extraMotionJobs.push((function* () {
      yield* all(
        cardRef().opacity(1, 0.45, easeOutBack),
        cardRef().scale([1, 1], 0.45, easeOutBack),
        docTitleRef().opacity(1, 0.3, easeOutCubic),
      );
      if (isNews && scene.source) {
        yield* docSourceRef().opacity(1, 0.3, easeOutCubic);
      }
    })());
    // 逐段亮起：每段先藍底、後文字，照口播 revealAt 出現、亮起後常駐。
    let paragraphTop = -190;
    for (const [index, paragraph] of paragraphs.entries()) {
      const text = paragraph.text || '';
      if (!text) continue;
      const wrapped = wrapForBox(text, 1400, 40, 3, true);
      const lineCount = wrapped ? wrapped.split('\n').length : 0;
      const blockHeight = Math.max(72, lineCount * 40 * 1.4 + 24);
      const blockCenterY = paragraphTop + blockHeight / 2;
      const highlightRef = createRef<Rect>();
      const paragraphRef = createRef<Txt>();
      view.add(
        <Rect ref={highlightRef} x={0} y={blockCenterY}
          width={1480} height={blockHeight} radius={12} fill={'#BFDBFE'} opacity={0} />,
      );
      view.add(
        <Txt ref={paragraphRef} x={0} y={blockCenterY} width={1440} height={blockHeight}
          textAlign={'left'} textWrap={true} fontFamily={'Noto Sans CJK TC'}
          fontSize={40} fontWeight={700} fill={'#1f2937'} opacity={0}>
          {wrapped}
        </Txt>,
      );
      const revealAt = Math.max(0, Math.min(duration, Number(paragraph.revealAt) || (index + 1) * duration / (paragraphs.length + 1)));
      extraMotionJobs.push((function* () {
        if (revealAt > 0) yield* waitFor(revealAt);
        yield* all(
          highlightRef().opacity(1, 0.3, easeOutCubic),
          paragraphRef().opacity(1, 0.3, easeOutCubic),
        );
      })());
      paragraphTop += blockHeight + 28;
    }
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
    addEvidenceCard(-400, 20, 900, 500, '核心證據', quoteCopy, roleAccent, 42, 5);
    addEvidenceCard(480, 20, 620, 500, '可核對資料', supportCopy, '#39c6b0', 42, 5);
  } else {
    const quote = clean(scene.quote || body || title, 220);
    addCard(0, 30, 1420, 360, quote, clean(scene.source || '', 90), roleAccent, 0);
  }

  const titleDuration = Math.min(0.55, duration * 0.25);
  const cardDuration = Math.min(0.44, duration * 0.14);
  const cameraJobs = [];
  // J-R2：相機不再移動整幅 view——標題、卡片、進度條留在靜態 view 層，
  // 鏡頭運動只作用在媒體節點本身（B-roll／圖表／原生媒體）；沒有媒體
  // 的原生幕就沒有相機運動。（run 48935236439 的 comparison 幕整幅 view
  // 線性左移約 900px，標題與左卡被切出框；唯一連續的 view 層變換就是
  // 舊寫法裡原生幕的 view 相機作業。）
  const cameraTarget = scene.mediaRole === 'broll'
    ? scene.mediaType === 'video' ? mediaVideoRef()
      : scene.mediaType === 'image' ? mediaImageRef() : null
    // H6：程式圖（chart）是全幅靜態圖，舊流程亮起後完全靜止
    // （run 48919217824 item 14：鐘形圖 50s 兩幀相同）。給它
    // Ken Burns 慢推近 1.0→1.07，全程持續動態。
    : scene.mediaRole === 'chart' && scene.mediaType === 'image' ? mediaImageRef()
    : scene.mediaRole === 'native'
      ? scene.mediaType === 'video' ? mediaVideoRef()
        : scene.mediaType === 'image' ? mediaImageRef() : null
      : null;
  // 位移量依媒體框大小縮放，確保在 1.05 倍起始縮放的邊界內，不會露出框外底色。
  const panX = Math.round(brollFrame.width * 0.016);
  const panY = Math.round(brollFrame.height * 0.02);
  if (cameraTarget && scene.mediaRole === 'native') {
    // J-R2：原生幕相機只動媒體節點（cameraTarget 已不是 view），
    // 標題與卡片不再跟著平移。slow_zoom_out 一律當慢推近處理；pan
    // 搭配 1.02 倍推近，位移不超出縮放邊界（媒體起始縮放 1.05，
    // 見 mediaInitialScale）。沒有媒體時 cameraTarget 為 null，
    // 這裡不執行，原生幕完全靜態、動感由 reveal 與切短節拍提供。
    const nativeMotion = cameraMotion === 'slow_zoom_out' ? 'slow_zoom_in' : cameraMotion;
    if (nativeMotion === 'pan_left' || nativeMotion === 'pan_right') {
      cameraJobs.push(cameraTarget.scale(1.02, duration, linear));
      cameraJobs.push(cameraTarget.x(nativeMotion === 'pan_left' ? -panX : panX, duration, linear));
    } else if (nativeMotion === 'pan_up' || nativeMotion === 'pan_down') {
      cameraJobs.push(cameraTarget.scale(1.02, duration, linear));
      cameraJobs.push(cameraTarget.y(nativeMotion === 'pan_up' ? -panY : panY, duration, linear));
    } else if (nativeMotion === 'parallax') {
      cameraJobs.push(cameraTarget.scale(1.025, duration, linear));
      cameraJobs.push(cameraTarget.x(-Math.round(panX * 0.6), duration, linear));
    } else if (nativeMotion !== 'static') {
      cameraJobs.push(cameraTarget.scale(1.02, duration, linear));
    }
  } else if (cameraTarget && scene.mediaRole === 'chart') {
    cameraJobs.push(cameraTarget.scale(1.07, duration, linear));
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
  // 全螢幕 B-roll 與全螢幕人工素材已在背景層加入（背景／格線之後、
  // dimmer／scrim／標題之前），此處不再重複加入，避免不透明全幅影片
  // 蓋住標題、數據卡與 slide text。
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
    ...(scene.mediaRole === 'native' ? [
      nativeProgressRef().width(1800, duration, linear),
      nativeProgressRef().x(0, duration, linear),
      nativeProgressDotRef().x(900, duration, linear),
    ] : []),
  ];
  // 所有動畫與整幕時間並行；render.mjs 以 range [0, duration] 決定實際輸出長度。
  yield* all(
    ...titleJobs,
    manualMediaJob,
    ...overlayJobs,
    ...revealJobs,
    ...extraMotionJobs,
    ...cameraJobs,
    waitFor(duration + 0.05),
  );
});
