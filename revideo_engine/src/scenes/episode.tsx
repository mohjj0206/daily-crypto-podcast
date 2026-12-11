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
};

const clean = (value: unknown, max = 180): string =>
  String(value ?? '').replace(/\s+/g, ' ').trim().slice(0, max);

// Revideo canvas textWrap does not reliably break long CJK runs without spaces.
// Wrap by glyph-width budget before creating Txt nodes, not after clipping.
const wrapForBox = (value: unknown, width: number, fontSize: number, maxLines: number, rejectOverflow = false): string => {
  const source = String(value ?? '').replace(/\r/g, '').trim();
  if (!source) return '';
  const maxWidth = Math.max(fontSize * 4, width - fontSize * 1.5);
  const glyphWidth = (char: string): number => /[\u3400-\u9fff\uf900-\ufaff]/.test(char)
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
      throw new Error('Evidence 文字超出可用行數：' + lines.length + ' 行 > ' + maxLines + ' 行');
    }
    const clipped = lines.slice(0, maxLines);
    clipped[maxLines - 1] = clipped[maxLines - 1].replace(/[，、；：,;:]?$/, '…');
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

export default makeScene2D('幣看深潛動態分鏡', function* (view) {
  const variables = useScene().variables;
  const scene = variables.get<ScenePayload>('scene', {})();
  const duration = Math.max(1 / 30, Number(variables.get<number>('duration', 12)()));
  const layout = clean(scene.layout || 'evidence', 32).toLowerCase();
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
  const cameraMotion = scene.mediaRole === 'broll' ? clean(scene.motion || 'static', 32) : 'static';
  const mediaComposition = scene.mediaRole === 'broll' ? clean(scene.mediaComposition || 'full_bleed', 24) : 'full_bleed';
  const brollFrame = mediaComposition === 'split_left'
    ? {x: -390, y: 35, width: 980, height: 552, textX: 560, textY: 45, textWidth: 650, textHeight: 360}
    : mediaComposition === 'split_right'
      ? {x: 390, y: 35, width: 980, height: 552, textX: -560, textY: 45, textWidth: 650, textHeight: 360}
      : mediaComposition === 'top_band'
        ? {x: 0, y: -230, width: 1500, height: 844, textX: 0, textY: 350, textWidth: 1500, textHeight: 170}
        : mediaComposition === 'lower_band'
          ? {x: 0, y: 360, width: 1244, height: 700, textX: 0, textY: -120, textWidth: 1500, textHeight: 150}
          : mediaComposition === 'inset'
            ? {x: 250, y: 70, width: 1160, height: 652, textX: -540, textY: 40, textWidth: 650, textHeight: 360}
            : {x: 0, y: 0, width: 1920, height: 1080, textX: -600, textY: 175, textWidth: 1040, textHeight: 150};
  const mediaInitialScale = scene.mediaRole === 'broll'
    && ['slow_zoom_out', 'pan_left', 'pan_right', 'pan_up', 'parallax'].includes(cameraMotion)
    ? 1.05 : 1;
  const titleRef = createRef<Txt>();

  view.fill('#080b12');
  const mediaVideoRef = createRef<Video>();
  const mediaImageRef = createRef<Img>();
  const manualPanelRef = createRef<Rect>();
  const isManualMedia = scene.mediaRole === 'book_manual';
  const manualLayout = scene.manualMediaPosition || 'right';
  const isFullBleedManual = manualLayout === 'full_background' || manualLayout === 'full_overlay';
  const manualPanelX = manualLayout === 'left' ? -540
    : manualLayout === 'left_wide' ? -430
      : manualLayout === 'right_wide' ? 430
        : isFullBleedManual ? 0 : 540;
  const manualPanelY = isFullBleedManual ? 0 : 15;
  const manualPanelWidth = isFullBleedManual ? 1920
    : manualLayout === 'left_wide' || manualLayout === 'right_wide' ? 980 : 740;
  const manualPanelHeight = isFullBleedManual ? 1080
    : manualLayout === 'left_wide' || manualLayout === 'right_wide' ? 700 : 640;
  const manualMediaSize: [number, number] = [
    Math.max(1, manualPanelWidth - (isFullBleedManual ? 0 : 40)),
    Math.max(1, manualPanelHeight - (isFullBleedManual ? 0 : 40)),
  ];
  const manualMediaTargetOpacity = manualLayout === 'full_overlay' ? 0.34 : 1;
  const manualMediaMotion = scene.manualMediaMotion ?? 'evidence';
  const manualMotionOffsetX = manualMediaMotion === 'timeline' ? -64 : 0;
  const manualMotionOffsetY = manualMediaMotion === 'process' ? -56
    : manualMediaMotion === 'data' ? 56 : 0;
  const manualMotionScale = manualMediaMotion === 'focus' ? 0.84
    : manualMediaMotion === 'comparison' ? 0.92 : 1;
  const manualTextX = manualLayout === 'left' ? 540
    : manualLayout === 'left_wide' ? 650
      : manualLayout === 'right' ? -540
        : manualLayout === 'right_wide' ? -650 : 0;
  const manualTextWidth = manualLayout === 'left_wide' || manualLayout === 'right_wide' ? 620
    : manualLayout === 'left' || manualLayout === 'right' ? 760 : 1540;
  const manualMediaStart = Math.min(
    Math.max(0, Number(scene.manualMediaStart || 0)),
    Math.max(0, duration - 0.5),
  );
  const manualMediaDuration = Math.max(
    0.5,
    Math.min(Number(scene.manualMediaDuration || 8), Math.max(0.5, duration - manualMediaStart)),
  );
  if (isManualMedia && scene.media && scene.mediaType) {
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
    if (scene.mediaType === 'video') {
      // The source interval is pre-trimmed to silent H.264 MP4 by Python.
      // Playback starts at the narration anchor, not at the beginning of the scene.
      yield view.add(
        <Video
          ref={mediaVideoRef}
          src={scene.media}
          decoder={'web'}
          play={false}
          loop={true}
          volume={0}
          x={manualPanelX + manualMotionOffsetX}
          y={manualPanelY + manualMotionOffsetY}
          size={manualMediaSize}
          scale={manualMotionScale}
          opacity={0}
        />,
      );
    } else {
      yield view.add(
        <Img
          ref={mediaImageRef}
          src={scene.media}
          x={manualPanelX + manualMotionOffsetX}
          y={manualPanelY + manualMotionOffsetY}
          size={manualMediaSize}
          scale={manualMotionScale}
          opacity={0}
        />,
      );
    }
  } else if (scene.media && scene.mediaType === 'video') {
    // B-roll frame geometry is selected per scene by the visual director.
    yield view.add(
      <Video
        ref={mediaVideoRef}
        src={scene.media}
        decoder={'web'}
        play={true}
        loop={true}
        volume={0}
        x={brollFrame.x}
        y={brollFrame.y}
        scale={mediaInitialScale}
        size={[brollFrame.width, brollFrame.height]}
      />,
    );
  } else if (scene.media && scene.mediaType === 'image') {
    yield view.add(
      <Img ref={mediaImageRef} src={scene.media}
        x={brollFrame.x} y={brollFrame.y}
        scale={mediaInitialScale} size={[brollFrame.width, brollFrame.height]} />
    );
  } else {
    // Purpose-built dark editorial canvas; not a generic blue placeholder.
    view.add(<Rect width={1920} height={1080} fill={'#080b12'} />);
    view.add(<Circle x={720} y={-260} width={720} height={720} fill={'rgba(28,105,125,0.12)'} />);
    view.add(<Circle x={-760} y={380} width={680} height={680} fill={'rgba(184,129,49,0.10)'} />);
  }
  const mediaDimmer = scene.mediaRole === 'broll' ? 0.14
    : scene.mediaRole === 'notebooklm' || scene.mediaRole === 'chart' ? 0.08 : 0.18;
  view.add(<Rect width={1920} height={1080} fill={`rgba(5,8,14,${mediaDimmer})`} />);

  if (scene.mediaRole !== 'native' && scene.mediaRole !== 'chart' && scene.mediaRole !== 'notebooklm') {
    view.add(<Rect x={0} y={-385} width={1720} height={150} radius={18} fill={'rgba(5,12,23,0.88)'} stroke={'rgba(255,255,255,0.14)'} lineWidth={1} />);
  }
  view.add(
    <Txt
      ref={titleRef}
      // Revideo positions Txt nodes by their center. Center the 1640px title box
      // at x=0 so its left edge is -820 (inside the 1920px frame with margin).
      x={isManualMedia ? manualTextX : 0}
      y={-385}
      width={isManualMedia ? manualTextWidth : 1640}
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
      {wrapForBox(title, isManualMedia ? manualTextWidth - 60 : 1580, titleFontSize, 2)}
    </Txt>,
  );

  view.add(<Rect x={-690} y={-245} width={260} height={8} radius={4} fill={roleAccent} />);
  const mediaCaptionRef = createRef<Txt>();
  // Quote layouts already show the full thesis in the central quote card.
  // When the generated title is identical, hide the duplicate header instead
  // of repeating the same sentence twice on one frame.
  const duplicateQuoteTitle = layout === 'quote' && clean(scene.quote || body, 220) === title;
  const titleEnabled = scene.mediaRole !== 'chart' && scene.mediaRole !== 'notebooklm' && !duplicateQuoteTitle;
  const mediaCaptionEnabled = (scene.mediaRole === 'broll' || isManualMedia)
    && Boolean(clean(scene.body || scene.quote || '', 110));
  const cardRefs: Array<ReturnType<typeof createRef<Rect>>> = [];
  const textRefs: Array<ReturnType<typeof createRef<Txt>>> = [];
  const detailRefs: Array<ReturnType<typeof createRef<Txt>> | null> = [];
  const cardTargetX: number[] = [];
  const cardTargetY: number[] = [];
  const textTargetX: number[] = [];
  const textTargetY: number[] = [];
  const detailTargetY: number[] = [];
  const addCard = (x: number, y: number, w: number, h: number, heading: string, detail: string, accent: string, index: number) => {
    const card = createRef<Rect>();
    const headingRef = createRef<Txt>();
    const detailRef = detail ? createRef<Txt>() : null;
    cardRefs.push(card);
    textRefs.push(headingRef);
    detailRefs.push(detailRef);
    cardTargetX.push(x);
    cardTargetY.push(y);
    textTargetX.push(x);
    const safeHeading = clean(heading, 52);
    const safeDetail = clean(detail, 120);
    // Fit both text blocks into one shared vertical budget. The old fixed
    // heading/detail anchors could crowd the card when either block wrapped.
    // Keep comparison/evidence card copy readable at 1080p. Never shrink
    // body copy into the 18-20px range to force an overlong paragraph into a card.
    let fittedFontSize = safeHeading.length > 42 ? 26 : safeHeading.length > 28 ? 28 : 30;
    let detailFontSize = safeDetail.length > 92 ? 22 : safeDetail.length > 58 ? 23 : 25;
    const innerWidth = Math.max(120, w - 112);
    const innerHeight = Math.max(100, h - 88);
    let fittedHeading = '';
    let fittedDetail = '';
    let headingLineCount = 0;
    let detailLineCount = 0;
    let headingHeight = 0;
    let detailHeight = 0;
    let textGap = safeDetail ? 20 : 0;
    let totalTextHeight = 0;
    for (let attempt = 0; attempt < 10; attempt++) {
      fittedHeading = wrapForBox(safeHeading, innerWidth, fittedFontSize, 2);
      fittedDetail = safeDetail
        ? wrapForBox(safeDetail, innerWidth, detailFontSize, 4)
        : '';
      headingLineCount = fittedHeading ? fittedHeading.split('\n').length : 0;
      detailLineCount = fittedDetail ? fittedDetail.split('\n').length : 0;
      // Reserve extra leading around CJK glyphs; Txt's visual glyph bounds can
      // exceed its nominal font-size line box on the production font.
      headingHeight = Math.max(0, headingLineCount * fittedFontSize * 1.48 + 14);
      detailHeight = Math.max(0, detailLineCount * detailFontSize * 1.48 + 14);
      textGap = fittedDetail ? Math.max(20, Math.round(Math.max(fittedFontSize, detailFontSize) * 0.72)) : 0;
      totalTextHeight = headingHeight + textGap + detailHeight;
      if (totalTextHeight <= innerHeight) break;
      if (detailFontSize > 22) detailFontSize -= 1;
      else if (fittedFontSize > 25) fittedFontSize -= 1;
      else break;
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
        fill={'rgba(5,12,23,0.97)'}
        stroke={accent}
        lineWidth={3}
        opacity={0}
      />,
    );
    // Heading and body are separate scene nodes with independent measured boxes.
    // A single multiline Txt previously hid intra-element collisions from geometry QA.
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
        lineHeight={1.3}
        fill={'#ffffff'}
        stroke={'rgba(0,0,0,0.92)'}
        lineWidth={1.5}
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
          lineHeight={1.3}
          fill={'#e8edf5'}
          stroke={'rgba(0,0,0,0.88)'}
          lineWidth={1}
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
    const headingRef = createRef<Txt>();
    const detailRef = detail ? createRef<Txt>() : null;
    cardRefs.push(card);
    textRefs.push(headingRef);
    detailRefs.push(detailRef);
    cardTargetX.push(x);
    cardTargetY.push(y);
    textTargetX.push(x);
    const innerWidth = Math.max(120, w - 112);
    const innerHeight = Math.max(100, h - 88);
    const headingFontSize = 28;
    const headingHeight = headingFontSize * 1.42 + 12;
    const textGap = detail ? 16 : 0;
    const fittedDetail = wrapForBox(detail, innerWidth, detailFontSize, detailMaxLines, true);
    const detailLineCount = fittedDetail ? fittedDetail.split('\n').length : 0;
    const detailHeight = detailLineCount ? detailLineCount * detailFontSize * 1.34 + 12 : 0;
    if (headingHeight + textGap + detailHeight > innerHeight) {
      throw new Error(
        'Evidence 文字配置超出卡片高度：' + heading + ' (' +
        (headingHeight + textGap + detailHeight) + 'px > ' + innerHeight + 'px)',
      );
    }
    const groupTop = y - (headingHeight + textGap + detailHeight) / 2;
    const headingY = groupTop + headingHeight / 2;
    const detailY = groupTop + headingHeight + textGap + detailHeight / 2;
    textTargetY.push(headingY);
    detailTargetY.push(detailY);
    const entranceY = 24;
    view.add(
      <Rect ref={card} x={x} y={y + entranceY} width={w} height={h}
        radius={24} fill={'rgba(5,12,23,0.97)'} stroke={accent} lineWidth={3} opacity={0} />,
    );
    view.add(
      <Txt ref={headingRef} x={x} y={headingY + entranceY} width={innerWidth}
        height={headingHeight} textAlign={'center'} textWrap={false}
        fontFamily={'Noto Sans CJK TC'} fontSize={headingFontSize} fontWeight={850}
        lineHeight={1.3} fill={'#ffffff'} stroke={'rgba(0,0,0,0.92)'}
        lineWidth={1.5} opacity={0}>{heading}</Txt>,
    );
    if (detailRef && fittedDetail) {
      view.add(
        <Txt ref={detailRef} x={x} y={detailY + entranceY} width={innerWidth}
          height={detailHeight} textAlign={'center'} textWrap={false}
          fontFamily={'Noto Sans CJK TC'} fontSize={detailFontSize} fontWeight={650}
          lineHeight={1.28} fill={'#e8edf5'} stroke={'rgba(0,0,0,0.88)'}
          lineWidth={1} opacity={0}>{fittedDetail}</Txt>,
      );
    }
  };

  if (scene.mediaRole !== 'native') {
    // Real footage, chart images and NotebookLM pages stay visually dominant.
    // Only a small editorial caption is overlaid; never cover the media with a
    // second slide/card layout.
    const caption = clean(scene.body || scene.quote || '', 75);
    if (mediaCaptionEnabled) {
      if (!isManualMedia) {
        view.add(
          <Rect x={brollFrame.textX} y={brollFrame.textY} width={brollFrame.textWidth + 70}
            height={brollFrame.textHeight + 54} radius={24}
            fill={'rgba(5,12,23,0.88)'} stroke={'rgba(255,255,255,0.18)'} lineWidth={2} />
        );
      }
      view.add(
        <Txt
          ref={mediaCaptionRef}
          x={isManualMedia ? manualTextX : brollFrame.textX}
          y={isManualMedia ? 175 : brollFrame.textY}
          width={isManualMedia ? manualTextWidth : brollFrame.textWidth}
          height={isManualMedia ? 150 : brollFrame.textHeight}
          textAlign={'left'}
          textWrap={true}
          fontFamily={'Noto Sans CJK TC'}
          fontSize={36}
          fontWeight={750}
          lineHeight={1.22}
          fill={'#ffffff'}
          stroke={'rgba(0,0,0,0.88)'}
          lineWidth={5}
          opacity={0}
        >
          {caption}
        </Txt>,
      );
    }
  } else if (layout.includes('bar') && (scene.chart?.points?.length || 0) >= 2) {
    const points = (scene.chart?.points || []).slice(0, 5);
    const maxValue = Math.max(1, ...points.map(point => Math.abs(Number(point.value || 0))));
    const chartWidth = Math.min(1450, points.length * 245);
    const gap = points.length > 1 ? chartWidth / points.length : 0;
    const baseY = 195;
    const maxBarHeight = 320;
    view.add(<Rect x={0} y={baseY + 2} width={chartWidth + 60} height={3} fill={'rgba(255,255,255,0.34)'} />);
    points.forEach((point, index) => {
      const x = -chartWidth / 2 + gap * (index + 0.5);
      const numericValue = Number(point.value || 0);
      const barHeight = Math.max(8, Math.abs(numericValue) / maxValue * maxBarHeight);
      const bar = createRef<Rect>();
      const text = createRef<Txt>();
      cardRefs.push(bar);
      textRefs.push(text);
      cardTargetX.push(x);
      cardTargetY.push(baseY - barHeight / 2);
      textTargetX.push(x);
      textTargetY.push(275);
      view.add(
        <Rect x={x} y={baseY - maxBarHeight / 2} width={112} height={maxBarHeight} radius={12}
          fill={'rgba(255,255,255,0.055)'} />,
      );
      view.add(
        <Rect ref={bar} x={x} y={baseY - barHeight / 2} width={112} height={barHeight}
          radius={10} scale={[1, 0.01]}
          fill={numericValue < 0 ? '#e77d67' : index % 2 ? '#39c6b0' : roleAccent} opacity={0} />,
      );
      view.add(
        <Txt ref={text} x={x} y={275} width={gap - 12} height={80}
          textAlign={'center'} textWrap={true} fontFamily={'Noto Sans CJK TC'}
          fontSize={26} fontWeight={700} lineHeight={1.2} fill={'#f7f8fa'} opacity={0}>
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
      addCard(x, 35, width, 330, clean(item.label || item.title || item.value || item.detail || '關鍵數據', 32),
        clean([hasHeading ? item.value : '', hasHeading ? item.detail : ''].filter(Boolean).join('\n'), 70),
        index % 2 ? '#39c6b0' : roleAccent, index);
    });
  } else if (layout.includes('timeline')) {
    const items = (scene.events?.length ? scene.events : scene.steps || []).slice(0, 4);
    const values = items.length ? items : [{label: '關鍵節點', detail: body || title}];
    const span = 1400;
    const gap = values.length > 1 ? span / (values.length - 1) : 0;
    view.add(<Rect x={0} y={20} width={span} height={6} radius={3} fill={'rgba(231,182,92,0.48)'} />);
    values.forEach((item, index) => {
      const x = values.length > 1 ? -span / 2 + index * gap : 0;
      const node = createRef<Rect>();
      const text = createRef<Txt>();
      cardRefs.push(node);
      textRefs.push(text);
      cardTargetX.push(x);
      cardTargetY.push(20);
      textTargetX.push(x);
      textTargetY.push(165);
      view.add(
        <Rect ref={node} x={x} y={54} width={58} height={58} radius={29}
          fill={roleAccent} stroke={'#fff4d6'} lineWidth={3} opacity={0} />,
      );
      view.add(
        // Keep timeline labels inside the upper 80% reserved for slide content;
        // the lower 20% is reserved for subtitles and host avatars.
        <Txt ref={text} x={x} y={130} width={Math.min(360, gap ? gap - 40 : 620)} height={180}
          textAlign={'center'} textWrap={true} fontFamily={'Noto Sans CJK TC'}
          fontSize={27} fontWeight={700} lineHeight={1.22} fill={'#f7f8fa'} opacity={0}>
          {wrapForBox([item.time || item.date, item.label || item.title, item.detail || item.value].map(value => clean(value, 70)).filter(Boolean).join('\n'), Math.min(360, gap ? gap - 40 : 620), 27, 5)}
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
      addCard(x, 45, width, 320,
        clean(item.label || item.title || item.detail || item.value || '核心步驟', 28),
        clean(hasHeading ? (item.detail || item.value || '') : '', 75),
        '#39c6b0', index);
      if (index < values.length - 1) {
        view.add(
          <Txt x={x + width / 2 + gap / 2} y={45} fontSize={42} fill={'#e7b65c'} fontWeight={900}>›</Txt>,
        );
      }
    });
  } else if (layout.includes('comparison') || layout.includes('versus')) {
    const left = (scene.left || []).slice(0, 3);
    const right = (scene.right || []).slice(0, 3);
    addCard(-430, 35, 760, 380, scene.leftTitle || '支持因素', cleanLines(left, 90) || '目前可確認的支持因素', '#36bfa5', 0);
    addCard(430, 35, 760, 380, scene.rightTitle || '限制與風險', cleanLines(right, 90) || '仍需留意的限制與風險', '#e77d67', 1);
    view.add(<Txt x={0} y={35} fontSize={58} fontWeight={900} fill={'#f5c56b'}>VS</Txt>);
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
    addEvidenceCard(-400, 20, 900, 440, '核心證據', quoteCopy, roleAccent, 32, 6);
    addEvidenceCard(480, 20, 620, 440, '可核對資料', supportCopy, '#39c6b0', 30, 6);
  } else {
    const quote = clean(scene.quote || body || title, 220);
    addCard(0, 30, 1420, 360, quote, clean(scene.source || '', 90), roleAccent, 0);
  }

  const titleDuration = Math.min(0.55, duration * 0.25);
  const cardDuration = Math.min(0.38, duration * 0.12);
  const cameraJobs = [];
  const cameraTarget = scene.mediaRole === 'broll'
    ? scene.mediaType === 'video' ? mediaVideoRef()
      : scene.mediaType === 'image' ? mediaImageRef() : null
    : null;
  if (cameraTarget && cameraMotion === 'slow_zoom_in') {
    cameraJobs.push(cameraTarget.scale(1.06, duration));
  } else if (cameraTarget && cameraMotion === 'slow_zoom_out') {
    cameraJobs.push(cameraTarget.scale(1.0, duration));
  } else if (cameraTarget && cameraMotion === 'pan_left') {
    cameraJobs.push(cameraTarget.x(brollFrame.x - 32, duration));
  } else if (cameraTarget && cameraMotion === 'pan_right') {
    cameraJobs.push(cameraTarget.x(brollFrame.x + 32, duration));
  } else if (cameraTarget && cameraMotion === 'pan_up') {
    cameraJobs.push(cameraTarget.y(brollFrame.y - 24, duration));
  } else if (cameraTarget && cameraMotion === 'pan_down') {
    cameraJobs.push(cameraTarget.y(brollFrame.y + 24, duration));
  } else if (cameraTarget && cameraMotion === 'parallax') {
    cameraJobs.push(cameraTarget.scale(1.08, duration));
    cameraJobs.push(cameraTarget.x(brollFrame.x - 18, duration));
  }
  const suppliedTimes = (scene.revealTimestamps || []).map(Number).filter(Number.isFinite);
  const latestStart = Math.max(0, duration - cardDuration);
  const revealStarts = cardRefs.map((_, index) => {
    const fallback = Math.min(latestStart, duration * (0.18 + index * 0.08));
    return Math.max(0, Math.min(latestStart, suppliedTimes[index] ?? fallback));
  });
  const revealJobs = cardRefs.map((ref, index) => (function* () {
    yield* waitFor(revealStarts[index]);
    yield* all(
      ref().opacity(1, cardDuration),
      ref().scale(1.015, cardDuration),
      ref().x(cardTargetX[index], cardDuration),
      ref().y(cardTargetY[index], cardDuration),
      textRefs[index]().opacity(1, cardDuration),
      textRefs[index]().x(textTargetX[index], cardDuration),
      textRefs[index]().y(textTargetY[index], cardDuration),
      ...(detailRefs[index] ? [detailRefs[index]!().opacity(1, cardDuration)] : []),
      ...(detailRefs[index] ? [detailRefs[index]!().x(textTargetX[index], cardDuration)] : []),
      ...(detailRefs[index] ? [detailRefs[index]!().y(detailTargetY[index], cardDuration)] : []),
    );
  })());
  const mediaCaptionJob = mediaCaptionEnabled
    ? isManualMedia
      ? (function* () {
          yield* waitFor(manualMediaStart);
          yield* mediaCaptionRef().opacity(1, titleDuration);
        })()
      : mediaCaptionRef().opacity(1, titleDuration)
    : waitFor(0.001);
  const manualMediaJob = isManualMedia
    ? (function* () {
        yield* waitFor(manualMediaStart);
        const target = scene.mediaType === 'video' ? mediaVideoRef() : mediaImageRef();
        yield* all(
          manualPanelRef().opacity(1, 0.2),
          target.opacity(manualMediaTargetOpacity, 0.2),
          target.x(manualPanelX, 0.38),
          target.y(manualPanelY, 0.38),
          target.scale(1, 0.38),
        );
        if (scene.mediaType === 'video') mediaVideoRef().play();
        yield* waitFor(Math.max(0.001, manualMediaDuration - 0.4));
        if (scene.mediaType === 'video') mediaVideoRef().pause();
        yield* all(
          manualPanelRef().opacity(0, 0.2),
          target.opacity(0, 0.2),
          ...(mediaCaptionEnabled ? [mediaCaptionRef().opacity(0, 0.2)] : []),
        );
      })()
    : waitFor(0.001);
  yield* all(
    titleRef().opacity(titleEnabled ? 1 : 0, titleDuration),
    titleRef().y(-330, titleDuration),
    titleRef().scale(1, titleDuration),
    mediaCaptionJob,
    manualMediaJob,
    ...revealJobs,
    ...cameraJobs,
  );
  const finalVisualTime = Math.max(
    titleDuration,
    ...revealStarts.map(start => start + cardDuration),
  );
  yield* waitFor(Math.max(0.001, duration - finalVisualTime));
});
