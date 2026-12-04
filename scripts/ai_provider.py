"""Gemini, OpenRouter and GitHub Copilot text-generation providers.

Provider order is Gemini -> OpenRouter -> Copilot CLI. Copilot is deliberately
last-resort, optional, disabled in TEST_MODE, and limited to one invocation per
Python process. It is used only for text generation; all CLI tools are denied.
"""

import json
import os
import re
from datetime import datetime, timezone
import shutil
import subprocess
import time
import urllib.error
import urllib.request

from scripts.production import is_test_mode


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

# Copilot Free is a scarce, user-shared entitlement. Never loop or retry it.
_copilot_attempted = False


def reuse_script_enabled():
    return os.environ.get("REUSE_SCRIPT", "").strip().lower() == "true"


def _record_provider_metric(provider, outcome, started_at, **details):
    metric = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "provider": provider,
        "outcome": outcome,
        "duration_seconds": round(time.monotonic() - started_at, 3),
        "run_id": os.environ.get("GITHUB_RUN_ID", ""),
        "pipeline": os.environ.get("MODE", "unknown"),
    }
    metric.update(details)
    line = json.dumps(metric, ensure_ascii=False, sort_keys=True)
    print("[AI_PROVIDER_METRIC] " + line)
    try:
        metrics_path = os.environ.get("AI_PROVIDER_METRICS_PATH", "ai_provider_usage.jsonl")
        with open(metrics_path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError as error:
        print(f"[AI Provider] 無法寫入用量紀錄（不影響製片）：{type(error).__name__}")


def _call_copilot_fallback(prompt_txt, max_output_tokens=8192, timeout=240, json_mode=False):
    """Use the user's Copilot entitlement once, only after Gemini/OpenRouter fail."""
    global _copilot_attempted

    token = os.environ.get("COPILOT_GITHUB_TOKEN", "").strip()
    if not token:
        print("[Copilot] 未設定 COPILOT_GITHUB_TOKEN，略過第三層備援。")
        return None
    if is_test_mode():
        print("[Copilot] TEST_MODE 不消耗個人免費額度，略過。")
        return None
    if _copilot_attempted:
        print("[Copilot] 本次 Python 執行已嘗試過一次，依免費額度保護規則略過。")
        return None

    executable = shutil.which("copilot")
    if not executable:
        print("[Copilot] 執行環境未安裝 Copilot CLI，略過備援。")
        return None

    _copilot_attempted = True
    started_at = time.monotonic()
    tc_rule = (
        "請全程使用道地台灣繁體中文（台灣財經習慣用語），嚴禁簡體字。"
        "忠於使用者提供的資料，不得捏造數字、來源或事件。"
    )
    format_rule = (
        "若要求 JSON，請只輸出可解析的純 JSON，不要 Markdown code fence 或解說。"
        if json_mode else
        "只輸出可直接使用的完整內容，不要描述你執行了哪些步驟。"
    )
    full_prompt = (
        f"{prompt_txt}\n\n【語言與資料要求】{tc_rule}\n【輸出格式】{format_rule}"
    )
    env = os.environ.copy()
    env["COPILOT_GITHUB_TOKEN"] = token
    env["COPILOT_AUTO_UPDATE"] = "false"
    env["CI"] = "true"
    # Pipe the prompt through stdin: avoids OS argument-length limits and keeps
    # the full editorial prompt out of the process command line.
    command = [
        executable, "-s", "--no-ask-user",
        "--deny-tool=shell",
        "--deny-tool=write",
        "--deny-tool=read",
        "--deny-tool=url",
        "--deny-tool=memory",
    ]

    try:
        completed = subprocess.run(
            command,
            cwd=os.getcwd(),
            env=env,
            input=full_prompt,
            capture_output=True,
            text=True,
            timeout=max(30, int(timeout)),
            check=False,
        )
        if completed.returncode != 0:
            stderr = (completed.stderr or "").strip()
            # Avoid dumping credentials or huge provider diagnostics into Actions logs.
            safe_error = re.sub(r"github_pat_[A-Za-z0-9_]+", "[REDACTED_TOKEN]", stderr)
            print(f"[Copilot] CLI 失敗（exit={completed.returncode}）：{safe_error[-1200:]}")
            _record_provider_metric("copilot", "error", started_at, exit_code=completed.returncode)
            return None

        content = (completed.stdout or "").strip()
        if not content:
            print("[Copilot] CLI 回傳空內容，視為備援失敗。")
            _record_provider_metric("copilot", "empty", started_at)
            return None

        # Some CLI/model combinations may still wrap JSON in a Markdown fence.
        if json_mode:
            candidate = content
            fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", candidate, flags=re.DOTALL | re.IGNORECASE)
            if fenced:
                candidate = fenced.group(1).strip()
            try:
                json.loads(candidate)
            except (TypeError, ValueError, json.JSONDecodeError):
                print("[Copilot] JSON 模式回應無法解析，拒絕將不完整內容交給製片流程。")
                _record_provider_metric("copilot", "invalid_json", started_at)
                return None
            content = candidate

        print("[Copilot 備援成功] 已取得有效文字；未授予 CLI 任何檔案、Shell 或網路工具權限。")
        _record_provider_metric("copilot", "success", started_at, output_chars=len(content))
        return content
    except subprocess.TimeoutExpired:
        print("[Copilot] CLI 超時，依免費額度保護規則不重試。")
        _record_provider_metric("copilot", "timeout", started_at)
        return None
    except OSError as error:
        print(f"[Copilot] CLI 無法啟動：{type(error).__name__}: {error}")
        _record_provider_metric("copilot", "launch_error", started_at)
        return None


def _extract_openrouter_content(response):
    """Extract usable text and report response shape without logging generated content."""
    if not isinstance(response, dict):
        raise ValueError("OpenRouter 回應不是 JSON object")

    api_error = response.get("error")
    if isinstance(api_error, dict):
        message = str(api_error.get("message") or api_error.get("code") or "unknown error")
        raise ValueError(f"OpenRouter API error: {message[:300]}")

    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        keys = ",".join(sorted(str(key) for key in response.keys())[:20])
        raise ValueError(f"OpenRouter 回應沒有 choices（response_keys={keys or 'none'}）")

    choice = choices[0] if isinstance(choices[0], dict) else {}
    message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
    content = message.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        chunks = []
        for item in content:
            if isinstance(item, str):
                chunks.append(item)
            elif isinstance(item, dict):
                value = item.get("text")
                if isinstance(value, str):
                    chunks.append(value)
        text = "".join(chunks)
    elif isinstance(content, dict):
        text = content.get("text", "") if isinstance(content.get("text"), str) else ""
    else:
        text = ""

    # A few OpenAI-compatible gateways still return legacy completion text.
    if not text.strip() and isinstance(choice.get("text"), str):
        text = choice["text"]

    if not text.strip():
        finish_reason = str(choice.get("finish_reason") or "unknown")
        message_keys = ",".join(sorted(str(key) for key in message.keys())[:20])
        refusal = str(message.get("refusal") or "")[:160]
        detail = (
            f"OpenRouter 無有效文字（choices={len(choices)}, "
            f"finish_reason={finish_reason}, message_keys={message_keys or 'none'}"
        )
        if refusal:
            detail += f", refusal={refusal}"
        raise ValueError(detail + ")")
    return text.strip()


def _call_openrouter_fallback(prompt_txt, max_output_tokens=8192, timeout=240, json_mode=False):
    """Gemini 失敗時使用 OpenRouter；其失敗後才嘗試 Copilot CLI。"""
    started_at = time.monotonic()
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        print("[OpenRouter] 未設定 OPENROUTER_API_KEY，略過第二層備援。")
        _record_provider_metric("openrouter", "skipped", started_at, reason="missing_api_key")
        return _call_copilot_fallback(
            prompt_txt, max_output_tokens=max_output_tokens, timeout=timeout, json_mode=json_mode
        )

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
        # Some free reasoning models spend most of a small token allowance on
        # hidden reasoning and return finish_reason=length with empty content.
        # Retry that specific condition once with a larger output budget before
        # abandoning the model; ordinary transient HTTP retries remain separate.
        token_budgets = [max_output_tokens, max(max_output_tokens * 4, 3600)]

        for budget_index, token_budget in enumerate(token_budgets):
            body = json.dumps({
                "model": or_model,
                "messages": [
                    {"role": "system", "content": tc_rule},
                    {"role": "user", "content": full_prompt},
                ],
                "max_tokens": token_budget,
                "reasoning": {"effort": "low"},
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
                content = _extract_openrouter_content(res)
                if json_mode:
                    try:
                        json.loads(content)
                    except (TypeError, ValueError):
                        raise ValueError("OpenRouter JSON 模式回應無法解析")

                print(f"[OpenRouter 備援成功] 模型：{or_model}")
                _record_provider_metric("openrouter", "success", started_at, model=or_model, output_chars=len(content))
                return content.strip()

            except urllib.error.HTTPError as error:
                err_msg = error.read().decode("utf-8", errors="ignore")
                print(f"OpenRouter API Error ({error.code}) for model '{or_model}': {err_msg[-1200:]}")
                last_err = error
                if error.code in transient_http_codes and attempt < 2:
                    wait_seconds = min(2 ** (attempt + 1), 8)
                    retry_after = error.headers.get("Retry-After") if error.headers else None
                    if retry_after:
                        try:
                            wait_seconds = min(max(float(retry_after), 1), 30)
                        except (TypeError, ValueError):
                            pass
                    print(f"[OpenRouter] 暫時性錯誤，{wait_seconds:.0f} 秒後重試 ({attempt + 1}/2)。")
                    time.sleep(wait_seconds)
                    continue
                break
            except (TimeoutError, urllib.error.URLError, ConnectionError) as error:
                print(f"OpenRouter model '{or_model}' connection error: {error}")
                last_err = error
                if attempt < 2:
                    wait_seconds = min(2 ** (attempt + 1), 8)
                    print(f"[OpenRouter] {wait_seconds} 秒後重試 ({attempt + 1}/2)。")
                    time.sleep(wait_seconds)
                    continue
                break
            except (ValueError, KeyError, IndexError, json.JSONDecodeError) as error:
                print(f"OpenRouter model '{or_model}' 回應格式無效：{error}")
                last_err = error
                is_truncated = "finish_reason=length" in str(error)
                if is_truncated and budget_index == 0:
                    print(
                        f"[OpenRouter] 模型 {or_model} 因輸出長度限制未交付文字；"
                        f"提高 max_tokens 至 {token_budgets[1]} 並降低推理強度重試一次。"
                    )
                    break
                break
            except Exception as error:
                print(f"Error calling OpenRouter model '{or_model}': {error}")
                last_err = error
                break

            # Only retry the same model with a larger budget when the response
            # was truncated. Other failures move directly to the next model.
            if "finish_reason=length" in str(last_err) and budget_index == 0:
                continue
            break

    print(f"[OpenRouter] 所有免費模型皆未能產生有效文字；最後錯誤：{last_err}")
    _record_provider_metric(
        "openrouter", "error", started_at,
        error_type=type(last_err).__name__ if last_err else "NoUsableResponse",
    )
    copilot_result = _call_copilot_fallback(
        prompt_txt, max_output_tokens=max_output_tokens, timeout=timeout, json_mode=json_mode
    )
    if isinstance(copilot_result, str) and copilot_result.strip():
        return copilot_result
    if last_err:
        raise RuntimeError(
            f"Gemini 與 OpenRouter 備援模型皆未能產生有效文字；最後錯誤：{last_err}"
        ) from last_err
    return None


def call_gemini(prompt_txt, max_output_tokens=8192, timeout=240, json_mode=False, models=None):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if models:
        models = list(models)
    else:
        models = list(TEST_MODELS if is_test_mode() else PRODUCTION_MODELS)
    custom_model = os.environ.get("GEMINI_MODEL", "").strip()
    if custom_model:
        models = [custom_model] + [model for model in models if model != custom_model]

    gemini_started_at = time.monotonic()
    last_err = None
    quota_exhausted = False
    generation_config = {"maxOutputTokens": max_output_tokens}
    if json_mode:
        generation_config = {
            "maxOutputTokens": max_output_tokens,
            "responseMimeType": "application/json",
        }

    if not api_key:
        print("[Gemini] 未設定 GEMINI_API_KEY，略過第一層備援。")
        _record_provider_metric("gemini", "skipped", gemini_started_at, reason="missing_api_key")
    else:
        for model in models:
            g_url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={api_key}"
            )
            body = json.dumps({
                "contents": [{"parts": [{"text": prompt_txt}]}],
                "generationConfig": generation_config,
            }).encode("utf-8")
            for attempt in range(2):
                req = urllib.request.Request(
                    g_url, data=body, headers={"Content-Type": "application/json"}, method="POST"
                )
                try:
                    res = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8"))
                    text = res["candidates"][0]["content"]["parts"][0]["text"]
                    if isinstance(text, str) and text.strip():
                        if json_mode:
                            try:
                                json.loads(text)
                            except (TypeError, ValueError):
                                raise ValueError(f"Gemini model '{model}' returned invalid JSON")
                        _record_provider_metric("gemini", "success", gemini_started_at, model=model, output_chars=len(text))
                        return text.strip()
                    raise ValueError(f"Gemini model '{model}' returned empty content")
                except urllib.error.HTTPError as error:
                    err_msg = error.read().decode("utf-8", errors="ignore")
                    print(f"Gemini API Error ({error.code}) for model '{model}': {err_msg[-1200:]}")
                    last_err = error
                    quota_text = err_msg.lower()
                    quota_exhausted = error.code == 429 and any(
                        marker in quota_text for marker in (
                            "requests per day", "perday", "daily limit",
                            "daily quota", "quota exceeded"
                        )
                    )
                    if quota_exhausted:
                        print("[Gemini] 已確認每日額度耗盡；停止嘗試其他 Gemini 型號，立即切換備援。")
                        break
                    transient = error.code in (408, 425, 429, 500, 502, 503, 504)
                    if transient and attempt == 0:
                        retry_after = error.headers.get("Retry-After") if error.headers else None
                        try:
                            wait_seconds = min(max(float(retry_after), 1), 20) if retry_after else 2
                        except (TypeError, ValueError):
                            wait_seconds = 2
                        print(f"[Gemini] 暫時性 HTTP {error.code}，{wait_seconds:.0f} 秒後重試模型 {model}。")
                        time.sleep(wait_seconds)
                        continue
                    print(f"Gemini model '{model}' failed; switching to next model.")
                    break
                except (TimeoutError, urllib.error.URLError, ConnectionError) as error:
                    print(f"Gemini model '{model}' timed out or lost connection: {error}")
                    last_err = error
                    if attempt == 0:
                        time.sleep(2)
                        continue
                    break
                except Exception as error:
                    print(f"Error calling Gemini model '{model}': {error}")
                    last_err = error
                    break
            if quota_exhausted:
                break

    if api_key:
        _record_provider_metric(
            "gemini", "error", gemini_started_at,
            error_type=type(last_err).__name__ if last_err else "NoUsableResponse",
        )

    # Keep the original compatibility facade: OpenRouter is always attempted
    # before Copilot, including when Gemini credentials are absent.
    try:
        fallback = _call_openrouter_fallback(
            prompt_txt,
            max_output_tokens=max_output_tokens,
            timeout=timeout,
            json_mode=json_mode,
        )
    except Exception as fallback_err:
        print(f"[AI 備援失敗] OpenRouter／Copilot 無法完成請求：{fallback_err}")
        if last_err:
            raise RuntimeError(
                f"Gemini 模型全部失敗，後續備援也失敗。"
                f"Gemini 最後錯誤：{last_err}；備援錯誤：{fallback_err}"
            ) from fallback_err
        raise

    if isinstance(fallback, str) and fallback.strip():
        print("[AI 備援] 已取得有效文字，回傳後續備援結果。")
        return fallback.strip()
    if last_err:
        raise RuntimeError(
            f"Gemini 模型全部失敗，後續備援未回傳有效內容。最後 Gemini 錯誤：{last_err}"
        ) from last_err
    raise RuntimeError("No configured AI provider returned usable content.")
