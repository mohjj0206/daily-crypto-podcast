"""Gemini and OpenRouter text-generation providers.

This module owns network-facing AI provider calls. Script composition remains
in script_writer.py and imports these functions through a compatibility facade.
"""

import json
import os

from scripts.production import is_test_mode
import time
import urllib.error
import urllib.request


PRODUCTION_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]
TEST_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
]


def reuse_script_enabled():
    return os.environ.get("REUSE_SCRIPT", "").strip().lower() == "true"


def _call_openrouter_fallback(prompt_txt, max_output_tokens=8192, timeout=240):
    """Gemini 全線失敗時改用 OpenRouter；只接受非空文字，暫時性錯誤會退避重試。"""
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        print("[OpenRouter] 未設定 OPENROUTER_API_KEY，略過備援。")
        return None

    tc_rule = (
        "請全程使用道地台灣繁體中文（台灣財經習慣用語），嚴禁簡體字；"
        "若要求 JSON 格式請直接輸出純 JSON。"
    )
    full_prompt = f"{prompt_txt}\n\n【格式要求】{tc_rule}"
    openrouter_models = [
        "baidu/ernie-5.5-flash-preview:free",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "openrouter/free",
    ]
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://is.gd/2JOYTF",
        "X-Title": "DailyCryptoPodcast",
    }
    last_err = None
    transient_http_codes = (408, 425, 429, 500, 502, 503, 504)

    for or_model in openrouter_models:
        body = json.dumps({
            "model": or_model,
            "messages": [
                {"role": "system", "content": tc_rule},
                {"role": "user", "content": full_prompt},
            ],
            "max_tokens": max_output_tokens,
        }).encode("utf-8")

        for attempt in range(3):
            req = urllib.request.Request(
                "https://openrouter.ai/api/v1/chat/completions",
                data=body,
                headers=headers,
                method="POST",
            )
            try:
                raw = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8")
                res = json.loads(raw)
                choices = res.get("choices") or []
                message = choices[0].get("message") if choices else None
                content = message.get("content") if isinstance(message, dict) else None

                # 部分供應商可能回傳 content=null/空字串；不能把它誤判為備援成功。
                if isinstance(content, list):
                    content = "".join(
                        item.get("text", "") for item in content
                        if isinstance(item, dict) and item.get("type") == "text"
                    )
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("OpenRouter 回應缺少有效的 message.content")

                print(f"[OpenRouter 備援成功] 模型：{or_model}")
                return content.strip()

            except urllib.error.HTTPError as e:
                err_msg = e.read().decode("utf-8", errors="ignore")
                print(f"OpenRouter API Error ({e.code}) for model '{or_model}': {err_msg}")
                last_err = e
                if e.code in transient_http_codes and attempt < 2:
                    wait_seconds = min(2 ** (attempt + 1), 8)
                    retry_after = e.headers.get("Retry-After") if e.headers else None
                    if retry_after:
                        try:
                            wait_seconds = min(max(float(retry_after), 1), 30)
                        except (TypeError, ValueError):
                            pass
                    print(f"[OpenRouter] 暫時性錯誤，{wait_seconds:.0f} 秒後重試 ({attempt + 1}/2)。")
                    time.sleep(wait_seconds)
                    continue
                break
            except (TimeoutError, urllib.error.URLError, ConnectionError) as e:
                print(f"OpenRouter model '{or_model}' connection error: {e}")
                last_err = e
                if attempt < 2:
                    wait_seconds = min(2 ** (attempt + 1), 8)
                    print(f"[OpenRouter] {wait_seconds} 秒後重試 ({attempt + 1}/2)。")
                    time.sleep(wait_seconds)
                    continue
                break
            except (ValueError, KeyError, IndexError, json.JSONDecodeError) as e:
                print(f"OpenRouter model '{or_model}' 回應格式無效：{e}")
                last_err = e
                break
            except Exception as e:
                print(f"Error calling OpenRouter model '{or_model}': {e}")
                last_err = e
                break

    if last_err:
        raise RuntimeError(f"Gemini 與 OpenRouter 備援模型皆未能產生有效文字；最後錯誤：{last_err}") from last_err
    raise RuntimeError("Gemini 與 OpenRouter 備援模型皆未能產生有效文字。")


def call_gemini(prompt_txt, max_output_tokens=8192, timeout=240, json_mode=False, models=None):
    if models:
        models = list(models)
    else:
        models = list(TEST_MODELS if is_test_mode() else PRODUCTION_MODELS)
    custom_model = os.environ.get("GEMINI_MODEL", "").strip()
    if custom_model:
        models = [custom_model] + [m for m in models if m != custom_model]

    last_err = None
    generation_config = {"maxOutputTokens": max_output_tokens}
    if json_mode:
        generation_config = {
            "maxOutputTokens": max_output_tokens,
            "responseMimeType": "application/json",
        }
    for model in models:
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={os.environ['GEMINI_API_KEY'].strip()}"
        body = json.dumps({
            "contents": [{"parts": [{"text": prompt_txt}]}],
            "generationConfig": generation_config,
        }).encode("utf-8")
        # A 503/429 is often a short-lived capacity spike. Retry once before
        # abandoning this model; keep the retry bounded so CI cannot hang.
        for attempt in range(2):
            req = urllib.request.Request(g_url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            try:
                res = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8"))
                text = res["candidates"][0]["content"]["parts"][0]["text"]
                if isinstance(text, str) and text.strip():
                    return text.strip()
                raise ValueError(f"Gemini model '{model}' returned empty content")
            except urllib.error.HTTPError as e:
                err_msg = e.read().decode("utf-8", errors="ignore")
                print(f"Gemini API Error ({e.code}) for model '{model}': {err_msg}")
                last_err = e
                transient = e.code in (408, 425, 429, 500, 502, 503, 504)
                if transient and attempt == 0:
                    retry_after = e.headers.get("Retry-After") if e.headers else None
                    try:
                        wait_seconds = min(max(float(retry_after), 1), 20) if retry_after else 2
                    except (TypeError, ValueError):
                        wait_seconds = 2
                    print(f"[Gemini] 暫時性 HTTP {e.code}，{wait_seconds:.0f} 秒後重試模型 {model}。")
                    time.sleep(wait_seconds)
                    continue
                print(f"Gemini model '{model}' failed; switching to next model.")
                break
            except (TimeoutError, urllib.error.URLError, ConnectionError) as e:
                print(f"Gemini model '{model}' timed out or lost connection: {e}")
                last_err = e
                if attempt == 0:
                    time.sleep(2)
                    continue
                break
            except Exception as e:
                print(f"Error calling Gemini model '{model}': {e}")
                last_err = e
                break

    # Gemini 全線失敗（503/429/連線異常），自動切換 OpenRouter 免費模型第二備援。
    # 必須明確驗證回傳內容，避免空值或無效結果被誤判為成功，
    # 也避免 OpenRouter 已成功時仍落入下方 raise last_err。
    try:
        fallback = _call_openrouter_fallback(
            prompt_txt,
            max_output_tokens=max_output_tokens,
            timeout=timeout,
        )
    except Exception as fallback_err:
        print(f"[AI 備援失敗] OpenRouter 無法完成請求：{fallback_err}")
        if last_err:
            raise RuntimeError(
                f"Gemini 模型全部失敗，OpenRouter 備援也失敗。"
                f"Gemini 最後錯誤：{last_err}；OpenRouter 錯誤：{fallback_err}"
            ) from fallback_err
        raise

    if isinstance(fallback, str) and fallback.strip():
        print("[AI 備援] 已取得有效文字，回傳 OpenRouter 結果。")
        return fallback.strip()

    if last_err:
        raise RuntimeError(
            f"Gemini 模型全部失敗，OpenRouter 未回傳有效內容。最後 Gemini 錯誤：{last_err}"
        ) from last_err
    raise RuntimeError("No Gemini models available; OpenRouter returned no usable content.")
