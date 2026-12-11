"""Playwright capture and FFmpeg assembly for animated presentation slides."""

import json
import os
import subprocess
import time

from media.production_telemetry import record_stage
from media.browser_capture import BrowserVideoCapture


def _capture_speed():
    """Return a conservative time-compression factor for browser slide recording."""
    try:
        value = float(os.environ.get("SLIDE_CAPTURE_SPEED", "2.0"))
    except (TypeError, ValueError):
        value = 2.0
    return max(1.0, min(2.0, value))


def capture_slide_video(
    *,
    idx,
    slide_data,
    html_doc,
    browser,
    dur_sec,
    out_mp4,
    main_video_width,
    main_video_height,
    video_fps,
    video_crf,
    capture_preroll,
    tail_record_seconds,
):
    """Record the rendered slide and assemble its poster plus animated tail."""
    total_started_at = time.monotonic()
    capture_speed = _capture_speed()
    with BrowserVideoCapture(
        browser,
        viewport={"width": main_video_width, "height": main_video_height},
        record_video_size={"width": main_video_width, "height": main_video_height},
        device_scale_factor=2,
        prefix=f"slide_{idx}_",
    ) as capture:
        record_dir = capture.record_dir
        page = capture.page
        recording_started_at = time.monotonic()
        video = capture.video
        try:
            setup_started_at = time.monotonic()
            page.set_content(html_doc, wait_until="load")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            record_stage("slide_browser_setup", time.monotonic() - setup_started_at, slide=idx)
            # 不只確認檔案存在：必須確認 Chromium 真正解碼並播放 Pixabay 影片，
            # 否則禁止把「已下載」誤當成「已顯示」。
            broll_started_at = time.monotonic()
            if slide_data.get("broll_path"):
                try:
                    page.wait_for_function(
                        "() => { const v = document.querySelector('.broll-bg'); "
                        "return !!v && v.readyState >= 2 && v.videoWidth > 0 && v.videoHeight > 0; }",
                        timeout=8000,
                    )
                    page.evaluate(
                        "() => { const v = document.querySelector('.broll-bg'); "
                        "if (v) { v.muted = true; v.play().catch(() => false); } }"
                    )
                    page.wait_for_function(
                        "() => { const v = document.querySelector('.broll-bg'); "
                        "return !!v && v.currentTime > 0.15; }",
                        timeout=8000,
                    )
                    print(
                        f"[Pixabay B-Roll] 第 {idx} 頁已確認影片解碼播放："
                        f"{os.path.basename(slide_data['broll_path'])}"
                    )
                except Exception as broll_error:
                    # A browser codec/autoplay failure is an optional visual-asset failure,
                    # not a reason to discard the complete narrated episode.
                    page.evaluate("""() => {
                      const video = document.querySelector('.broll-bg');
                      if (video) { video.pause(); video.remove(); }
                      const veil = document.querySelector('.broll-veil');
                      if (veil) veil.remove();
                      document.querySelectorAll('.slide-stage.has-broll').forEach(stage => {
                        stage.classList.remove('has-broll');
                        stage.style.background = '#070b14';
                      });
                    }""")
                    print(
                        f"::warning::第 {idx} 頁 Pixabay 影片無法在 Chromium 解碼播放，"
                        f"本頁改用簡報背景繼續渲染：{type(broll_error).__name__}: {broll_error}"
                    )
            record_stage("slide_broll_decode", time.monotonic() - broll_started_at, slide=idx, present=bool(slide_data.get("broll_path")))
            layout_started_at = time.monotonic()
            # Wait for fonts and the first layout pass before measuring.
            page.evaluate("""() => new Promise(resolve => {
              requestAnimationFrame(() => requestAnimationFrame(resolve));
            })""")
            # Pin the narration panel first; every reveal state must be fitted
            # against the exact final capture container, not the initial CSS box.
            page.evaluate("""() => {
              const frame = document.querySelector('.frame');
              const stage = document.querySelector('.slide-stage');
              const fullBleedBroll = !!(stage && stage.classList.contains('has-broll')
                && !document.querySelector('.editorial-chart-panel'));
              if (frame) {
                frame.style.setProperty('left', '5%', 'important');
                frame.style.setProperty('right', '5%', 'important');
                frame.style.setProperty('width', '90%', 'important');
                if (fullBleedBroll) {
                  // Keep the documentary footage dominant and leave the lower
                  // subtitle/mascot safe zone unobstructed.
                  frame.style.setProperty('top', 'auto', 'important');
                  frame.style.setProperty('bottom', '22%', 'important');
                  frame.style.setProperty('height', 'auto', 'important');
                  frame.style.setProperty('max-height', '20%', 'important');
                  frame.style.setProperty('padding', '14px 24px', 'important');
                } else {
                  frame.style.setProperty('top', '2%', 'important');
                  frame.style.setProperty('height', '80%', 'important');
                  frame.style.setProperty('max-height', '80%', 'important');
                  frame.style.setProperty('bottom', 'auto', 'important');
                }
              }
              document.querySelectorAll('.reveal-node.is-active').forEach(node => {
                node.style.setProperty('margin-left', 'auto', 'important');
                node.style.setProperty('margin-right', 'auto', 'important');
              });
            }""")
            page.evaluate("""() => new Promise(resolve => {
              requestAnimationFrame(() => requestAnimationFrame(resolve));
            })""")
            page.evaluate("() => window.prepareSlideLayout && window.prepareSlideLayout()")
            page.evaluate("""() => new Promise(resolve => {
              requestAnimationFrame(() => requestAnimationFrame(resolve));
            })""")
            layout_ok = page.evaluate("""() => {
              const fits = window.fitSlideLayout();
              const audit = window.__slideLayoutStateAudit || {};
              return !!fits && Number(audit.failed_state_count || 0) === 0;
            }""")
            layout_audit = page.evaluate("""(args) => {
              const fitLayoutResult = args.fitLayoutResult;
              const slideMetadata = args.slideMetadata || {};
              const rect = el => {
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return {left:+r.left.toFixed(1), right:+r.right.toFixed(1),
                  top:+r.top.toFixed(1), bottom:+r.bottom.toFixed(1),
                  width:+r.width.toFixed(1), height:+r.height.toFixed(1),
                  scrollWidth:el.scrollWidth, clientWidth:el.clientWidth,
                  scrollHeight:el.scrollHeight, clientHeight:el.clientHeight};
              };
              const frame = document.querySelector('.frame');
              const title = document.querySelector('.frame h1');
              const content = document.querySelector('.content');
              const hasRenderableContent = el => {
                const text = (el.innerText || el.textContent || '').replace(/\s+/g, '').trim();
                return text.length > 0 || !!el.querySelector('img, svg, canvas, video');
              };
              const isVisibleContent = el => {
                if (!el.getClientRects().length || !hasRenderableContent(el)) return false;
                const r = el.getBoundingClientRect();
                const style = getComputedStyle(el);
                return r.width > 1 && r.height > 1 &&
                  style.display !== 'none' && style.visibility !== 'hidden' &&
                  parseFloat(style.opacity || '1') > 0.01;
              };
              const active = [...document.querySelectorAll(
                '.reveal-node, .frame li, .impact-quote-text, .impact-sub, .step-text, .versus-body, .timeline-card, .spotlight-card, .metric-card'
              )].filter(isVisibleContent)
                .map(el => {
                  const r = el.getBoundingClientRect();
                  return {
                    tag:el.tagName.toLowerCase(),
                    class_name:String(el.className || '').toString(),
                    text:(el.innerText || el.textContent || '').replace(/\\s+/g, ' ').slice(0,240),
                    ...rect(el),
                    overflow_width:el.scrollWidth > el.clientWidth + 1,
                    overflow_height:el.scrollHeight > el.clientHeight + 1,
                    above_content:r.top < (content ? content.getBoundingClientRect().top - 1 : 0),
                    below_frame:r.bottom > (frame ? frame.getBoundingClientRect().bottom - 12 : innerHeight)
                  };
                });
              const frameRect = frame ? frame.getBoundingClientRect() : null;
              const centeredNodes = [...document.querySelectorAll('.reveal-node.is-active')]
                .filter(isVisibleContent)
                .map(el => {
                  const r = el.getBoundingClientRect();
                  return +Math.abs((r.left + r.right) / 2 - innerWidth / 2).toFixed(1);
                });
              const titleRect = title ? title.getBoundingClientRect() : null;
              const frameRectForAudit = frame ? frame.getBoundingClientRect() : null;
              const contentRectForAudit = content ? content.getBoundingClientRect() : null;
              const visualPanel = document.querySelector('.visual-panel');
              const visualPanelRect = visualPanel ? visualPanel.getBoundingClientRect() : null;
              const visualPanelSafeArea = !visualPanelRect || !frameRectForAudit || (
                visualPanelRect.left >= frameRectForAudit.left - 1 &&
                visualPanelRect.right <= frameRectForAudit.right + 1 &&
                visualPanelRect.top >= frameRectForAudit.top - 1 &&
                visualPanelRect.bottom <= frameRectForAudit.bottom - 12
              );
              // scrollHeight/clientHeight are integer-rounded; allow only a 4px
              // parent-container rounding tolerance. Individual text/card checks
              // below remain strict so actual clipped copy is never waved through.
              const contentRoundingTolerancePx = 4;
              const contentOverflowPx = content
                ? Math.max(0, content.scrollHeight - content.clientHeight) : 0;
              const overflowChecks = {
                title_width: !!title && title.scrollWidth > title.clientWidth + 1,
                title_height: !!title && title.scrollHeight > title.clientHeight + 1,
                title_below_frame: !!titleRect && !!frameRectForAudit && titleRect.bottom > frameRectForAudit.bottom - 12,
                content_height: contentOverflowPx > contentRoundingTolerancePx,
                frame_height: !!frame && frame.scrollHeight > frame.clientHeight + 1,
                reveal_state_failure: !!(window.__slideLayoutStateAudit &&
                  Number(window.__slideLayoutStateAudit.failed_state_count || 0) > 0)
              };
              const slideStage = document.querySelector('.slide-stage');
              const stageTransform = slideStage ? getComputedStyle(slideStage).transform : 'none';
              const stageScale = stageTransform && stageTransform !== 'none'
                ? (parseFloat(stageTransform.match(/^matrix\(([^,]+)/)?.[1] || '1') || 1) : 1;
              const textElements = [...document.querySelectorAll('.frame h1, .frame h1 *, .frame .scene-overlay, .frame .scene-overlay *, .frame .content, .frame .content *, .frame .visual-panel, .frame .visual-panel *')]
                .filter(el => [...el.childNodes].some(node =>
                  node.nodeType === Node.TEXT_NODE && String(node.textContent || '').trim()
                ))
                .map(el => {
                  const style = getComputedStyle(el);
                  const r = el.getBoundingClientRect();
                  const text = [...el.childNodes]
                    .filter(node => node.nodeType === Node.TEXT_NODE)
                    .map(node => node.textContent || '').join(' ')
                    .replace(/\s+/g, ' ').trim();
                  const className = String(el.className || '').toString();
                  const role = !!el.closest('h1') ? 'title' :
                    /caption|label|badge|eyebrow|pill|time|scene-overlay/i.test(className) ? 'label' : 'body';
                  const fontSize = parseFloat(style.fontSize) || 0;
                  const renderedFontSize = fontSize * stageScale;
                  const minimum = role === 'title' ? Math.max(48, innerHeight * 0.045) :
                    role === 'label' ? Math.max(16, innerHeight * 0.014) :
                    Math.max(42, innerHeight * 0.039);
                  const rgba = value => {
                    const match = String(value || '').match(/rgba?\\(([^)]+)\\)/i);
                    if (!match) return null;
                    const parts = match[1].split(',').map(part => parseFloat(part.trim()));
                    return {r:parts[0],g:parts[1],b:parts[2],a:parts.length>3?parts[3]:1};
                  };
                  const luminance = color => {
                    if (!color) return null;
                    const channel = value => {
                      const v = Math.max(0,Math.min(255,value))/255;
                      return v <= 0.04045 ? v/12.92 : Math.pow((v+0.055)/1.055,2.4);
                    };
                    return 0.2126*channel(color.r)+0.7152*channel(color.g)+0.0722*channel(color.b);
                  };
                  let background = null, backgroundSource = 'unknown', ancestor = el;
                  while (ancestor && !background) {
                    const candidate = rgba(getComputedStyle(ancestor).backgroundColor);
                    if (candidate && candidate.a > 0.05) {
                      background = candidate; backgroundSource = ancestor.tagName.toLowerCase() + '.' + String(ancestor.className || '');
                    }
                    ancestor = ancestor.parentElement;
                  }
                  if (!background) {
                    const stage = document.querySelector('.slide-stage, .stage, body');
                    background = stage ? rgba(getComputedStyle(stage).backgroundColor) : null;
                    backgroundSource = 'stage_fallback';
                  }
                  const foreground = rgba(style.color);
                  const fgL = luminance(foreground), bgL = luminance(background);
                  const contrastRatio = fgL === null || bgL === null ? null :
                    +((Math.max(fgL,bgL)+0.05)/(Math.min(fgL,bgL)+0.05)).toFixed(2);
                  const bounds = rect(el);
                  return {
                    role, tag:el.tagName.toLowerCase(), class_name:className,
                    text, font_family:style.fontFamily, font_size_px:+fontSize.toFixed(1),
                    rendered_font_size_px:+renderedFontSize.toFixed(1),
                    line_height:style.lineHeight, font_weight:style.fontWeight,
                    letter_spacing:style.letterSpacing,
                    text_color:style.color, text_opacity:style.opacity,
                    background_color:background ? 'rgba('+[background.r,background.g,background.b,background.a].join(',')+')' : 'unknown',
                    background_source:backgroundSource, contrast_ratio:contrastRatio,
                    contrast_status:contrastRatio===null?'unknown':contrastRatio>=4.5?'pass':contrastRatio>=3?'large_text_only':'low',
                    readability_status:renderedFontSize >= minimum ? 'readable_by_size' : 'small_for_role',
                    recommended_min_font_size_px:+minimum.toFixed(1),
                    visible_at_capture:isVisibleContent(el),
                    bounds,
                    normalized_bounds:bounds ? {x:+(bounds.left/innerWidth).toFixed(5),y:+(bounds.top/innerHeight).toFixed(5),width:+(bounds.width/innerWidth).toFixed(5),height:+(bounds.height/innerHeight).toFixed(5)} : null
                  };
                });
              const visibleGeometry = textElements.filter(item => item.visible_at_capture && item.bounds && item.bounds.width>0 && item.bounds.height>0);
              const textOverlapPairs = [];
              for (let i=0;i<visibleGeometry.length;i++) for (let j=i+1;j<visibleGeometry.length;j++) {
                const a=visibleGeometry[i].bounds,b=visibleGeometry[j].bounds;
                const overlapWidth=Math.min(a.right,b.right)-Math.max(a.left,b.left);
                const overlapHeight=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
                if (overlapWidth>3 && overlapHeight>3) textOverlapPairs.push({
                  first_text:visibleGeometry[i].text,second_text:visibleGeometry[j].text,
                  first_class:visibleGeometry[i].class_name,second_class:visibleGeometry[j].class_name,
                  overlap_px:{width:+overlapWidth.toFixed(1),height:+overlapHeight.toFixed(1)}
                });
              }
              const contentBounds = content ? content.getBoundingClientRect() : null;
              const visibleTextItems = textElements.filter(item => item.visible_at_capture);
              const visibleTextBounds = visibleTextItems.reduce((bounds, item) => {
                const r = item.bounds;
                if (!r || !r.width || !r.height) return bounds;
                return {
                  left:Math.min(bounds.left, r.left), top:Math.min(bounds.top, r.top),
                  right:Math.max(bounds.right, r.right), bottom:Math.max(bounds.bottom, r.bottom)
                };
              }, {left:Infinity,top:Infinity,right:-Infinity,bottom:-Infinity});
              const occupiedBounds = Number.isFinite(visibleTextBounds.left) ? {
                left:+visibleTextBounds.left.toFixed(1), top:+visibleTextBounds.top.toFixed(1),
                right:+visibleTextBounds.right.toFixed(1), bottom:+visibleTextBounds.bottom.toFixed(1),
                width:+(visibleTextBounds.right-visibleTextBounds.left).toFixed(1),
                height:+(visibleTextBounds.bottom-visibleTextBounds.top).toFixed(1)
              } : null;
              const frameArea = frameRectForAudit ? frameRectForAudit.width * frameRectForAudit.height : 0;
              const occupiedArea = occupiedBounds ? occupiedBounds.width * occupiedBounds.height : 0;
              const visualRegions = [...document.querySelectorAll(
                '.visual-panel, .editorial-chart-panel, .spotlight-visual, .frame .visual'
              )].filter(isVisibleContent).map(el => ({
                class_name:String(el.className || '').toString(),
                bounds:rect(el)
              }));
              const visualArea = visualRegions.reduce((total, item) =>
                total + Math.max(0, item.bounds.width) * Math.max(0, item.bounds.height), 0);
              const topic = String(slideMetadata.topic_title || '').toLocaleLowerCase();
              const slideCopy = [
                slideMetadata.title, slideMetadata.body, slideMetadata.narration_text,
                ...((slideMetadata.highlights || []))
              ].join(' ').toLocaleLowerCase();
              const cjkBigrams = value => {
                const chars = Array.from(String(value || '').replace(/[^\u3400-\u9fff]/g, ''));
                return [...new Set(chars.slice(0,-1).map((ch,index)=>ch+chars[index+1]).filter(x=>x.length===2))];
              };
              const topicTerms = cjkBigrams(topic);
              const matchedTopicTerms = topicTerms.filter(term => slideCopy.includes(term));
              const topicOverlap = topicTerms.length ? matchedTopicTerms.length / topicTerms.length : null;
              const slideBackgroundNode = document.querySelector('.slide-stage, .stage, body');
              const slideBackgroundColor = slideBackgroundNode ? getComputedStyle(slideBackgroundNode).backgroundColor : 'unknown';
              return {viewport:{width:innerWidth,height:innerHeight,stage_scale:stageScale,background_color:slideBackgroundColor},
                slide_metadata:slideMetadata,
                typography:{text_elements:textElements,
                  text_element_count:textElements.length,
                  visible_text_element_count:visibleTextItems.length,
                  small_text_count:textElements.filter(item=>item.readability_status==='small_for_role').length,
                  low_contrast_count:textElements.filter(item=>item.visible_at_capture && item.contrast_status==='low').length,
                  unknown_contrast_count:textElements.filter(item=>item.visible_at_capture && item.contrast_status==='unknown').length,
                  text_overlap_count:textOverlapPairs.length,text_overlap_pairs:textOverlapPairs,
                  minimum_body_font_size_px:Math.max(42,innerHeight*0.039),
                  minimum_title_font_size_px:Math.max(48,innerHeight*0.045)},
                  mobile_preview_480p:{width_px:480,
                    small_text_count:visibleTextItems.filter(item=>item.rendered_font_size_px*(480/innerWidth)<10).length,
                    min_effective_font_px:visibleTextItems.length?+Math.min(...visibleTextItems.map(item=>item.rendered_font_size_px*(480/innerWidth))).toFixed(1):null,
                    note:'480p 手機預覽等效字體：1920 寬的 42px 內文在 480p 約 10.5px；低於 10px 視為手機不可讀'},
                occupancy:{content_bounds:rect(content),text_occupied_bounds:occupiedBounds,
                  text_occupied_bbox_ratio:frameArea ? +Math.min(1,occupiedArea/frameArea).toFixed(4) : null,
                  visual_regions:visualRegions,
                  visual_region_area_ratio:frameArea ? +Math.min(1,visualArea/frameArea).toFixed(4) : null,
                  combined_coverage_estimate:frameArea ? +Math.min(1,(occupiedArea+visualArea)/frameArea).toFixed(4) : null,
                  whitespace_note:'Bounding-box estimate only; includes visible visual panels separately. Intentional negative space is not automatically a defect.'},
                topic_alignment:{topic_reference:slideMetadata.topic_title || '',
                  method:'CJK bigram overlap heuristic; review signal only',
                  matched_terms:matchedTopicTerms,topic_terms_checked:topicTerms.length,
                  overlap_estimate:topicOverlap,
                  status:topicOverlap===null?'not_computable':topicOverlap>=0.15?'some_topic_overlap':'review_topic_relevance'},
                frame:rect(frame), title:rect(title), content:rect(content),
                visual_panel:rect(visualPanel), visual_panel_safe_area:visualPanelSafeArea,
                content_overflow_px:contentOverflowPx,
                fit_layout_result:fitLayoutResult,
                reveal_state_audit:window.__slideLayoutStateAudit || null,
                layout_failure:window.__slideLayoutFailure || null,
                overflow_checks:overflowChecks,
                frame_center_offset_px: frameRect ? +Math.abs((frameRect.left + frameRect.right) / 2 - innerWidth / 2).toFixed(1) : null,
                active_center_offsets_px:centeredNodes, active};
            }""", {
                "fitLayoutResult": layout_ok,
                "slideMetadata": {
                    "title": slide_data.get("title") or "",
                    "body": slide_data.get("body") or "",
                    "narration_text": slide_data.get("_narration_text") or "",
                    "highlights": slide_data.get("highlights") or [],
                    "topic_title": slide_data.get("topic_title") or "",
                    "layout_type": slide_data.get("layout_type") or "",
                    "layout_hint": slide_data.get("layout") or "",
                    "effective_layout": slide_data.get("_rendered_layout") or slide_data.get("layout") or "",
                    "visual_style": slide_data.get("visual_style") or "",
                    "composition": slide_data.get("composition") or "",
                    "chart_type": slide_data.get("chart_type") or "",
                    "has_chart": bool(slide_data.get("chart_path")),
                    "has_broll": bool(slide_data.get("broll_path")),
                },
            })
            # Active reveal nodes may intentionally occupy one side of a split layout
            # (e.g. chart + explanation panel). Requiring every node's center to match
            # the viewport center rejects valid compositions by hundreds of pixels.
            # Only the outer slide frame must be centered; text clipping remains guarded
            # by fitSlideLayout() and the measured content/frame bounds.
            centered = (
                layout_audit.get("frame_center_offset_px") is not None
                and layout_audit["frame_center_offset_px"] <= 3
            )
            layout_audit.update({"slide": idx, "passed": bool(layout_ok and centered)})
            with open("daily_slide_layout_audit.jsonl", "a", encoding="utf-8") as audit_file:
                audit_file.write(json.dumps(layout_audit, ensure_ascii=False) + "\n")
            print("[SLIDE_LAYOUT_AUDIT] " + json.dumps(layout_audit, ensure_ascii=False))
            # Persist full per-element text/style/geometry/color telemetry as JSONL.
            # This is diagnostic evidence; it never changes render pass/fail by itself.
            typography = layout_audit.get("typography") or {}
            record_stage(
                "slide_text_layout",
                0,
                slide=idx,
                canvas=layout_audit.get("viewport") or {},
                text_elements=typography.get("text_elements") or [],
                text_overlap_count=typography.get("text_overlap_count", 0),
                text_overlap_pairs=typography.get("text_overlap_pairs") or [],
                low_contrast_count=typography.get("low_contrast_count", 0),
                unknown_contrast_count=typography.get("unknown_contrast_count", 0),
                layout_audit_path="daily_slide_layout_audit.jsonl",
            )
            from media.slide_layout_telemetry import append_stage_layout_summary
            append_stage_layout_summary()
            if not layout_audit["passed"]:
                raise RuntimeError(
                    f"Slide {idx} failed final layout verification; "
                    "refusing to render cropped slide text."
                )
            record_stage("slide_layout_prepare_and_audit", time.monotonic() - layout_started_at, slide=idx, passed=True)
            poster_started_at = time.monotonic()
            # Compress browser wall-clock time without changing the authored slide timeline.
            page.evaluate("(speed) => { window.__slideTimeScale = speed; }", capture_speed)
            page.evaluate("() => window.resetSlideRevealClock && window.resetSlideRevealClock()")
            page.wait_for_timeout(max(1, round(capture_preroll * 1000 / capture_speed)))
            capture_offset = time.monotonic() - recording_started_at
            poster_path = os.path.join(record_dir, "poster.png")
            page.screenshot(path=poster_path)
            record_stage("slide_poster_capture", time.monotonic() - poster_started_at, slide=idx, capture_speed=capture_speed)
            motion_started_at = time.monotonic()
            # Start motion at the first recorded tail frame, not during the poster preroll.
            page.evaluate("""(speed) => {
              document.getAnimations().forEach(animation => {
                try { animation.playbackRate = speed; } catch (_) {}
              });
              document.querySelectorAll("video").forEach(video => {
                try { video.playbackRate = speed; } catch (_) {}
              });
            }""", capture_speed)
            page.evaluate("() => window.startPresentationMotion && window.startPresentationMotion()")
            page.wait_for_timeout(max(1, round(tail_record_seconds * 1000 / capture_speed)))
            record_stage("slide_motion_capture", time.monotonic() - motion_started_at, slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed)
        finally:
            recording_path = capture.close()
        record_stage(
            "slide_browser_capture", time.monotonic() - recording_started_at,
            slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed,
        )
        tail_duration = max(0.1, float(dur_sec) - capture_preroll)
        poster_filter = (
            f"[0:v]fps={video_fps},scale={main_video_width}:{main_video_height}:flags=lanczos,"
            f"trim=duration={capture_preroll:.6f},setpts=PTS-STARTPTS,format=yuv420p[poster];"
            f"[1:v]trim=start={capture_offset:.6f},setpts={capture_speed:.6f}*(PTS-STARTPTS),fps={video_fps},"
            f"scale={main_video_width}:{main_video_height}:flags=lanczos,"
            f"tpad=stop_mode=clone:stop_duration={float(dur_sec):.6f},"
            f"trim=duration={tail_duration:.6f},format=yuv420p[tail];"
            "[poster][tail]concat=n=2:v=1:a=0[v]"
        )
        encode_started_at = time.monotonic()
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-loop", "1", "-framerate", str(video_fps),
                    "-t", f"{capture_preroll:.6f}", "-i", poster_path,
                    "-i", recording_path,
                    "-filter_complex", poster_filter, "-map", "[v]",
                    "-t", f"{dur_sec:.6f}", "-an", "-r", str(video_fps),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", video_crf,
                    "-pix_fmt", "yuv420p", out_mp4,
                ],
                check=True, timeout=max(600, int(float(dur_sec) * 3.0)),
            )
        except Exception:
            record_stage(
                "slide_ffmpeg_encode", time.monotonic() - encode_started_at,
                slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed,
                preset="veryfast", outcome="failed",
            )
            raise
        record_stage(
            "slide_ffmpeg_encode", time.monotonic() - encode_started_at,
            slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed,
            preset="veryfast", outcome="passed",
        )
        record_stage(
            "slide_total", time.monotonic() - total_started_at,
            slide=idx, target_seconds=round(float(dur_sec), 3), capture_speed=capture_speed,
        )
