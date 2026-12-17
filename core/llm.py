# -*- coding: utf-8 -*-
"""大模型调用：统一 OpenAI 兼容协议

内置 31 家服务商 / 90+ 模型，覆盖国内（DeepSeek、通义、Kimi、豆包、GLM…）
与国际（OpenAI、Claude、Gemini、Grok、Mistral、Groq、Together…）以及本地模型。
每家都带「申请 Key 的官网地址」，界面上可一键打开。
"""
from __future__ import annotations

import json
from typing import Callable

import requests

from .config import CFG, proxy_dict

TIMEOUT_CONNECT = 20
TIMEOUT_READ = 300

REGION_CN = "cn"
REGION_INTL = "intl"
REGION_LOCAL = "local"

REGION_LABELS = {REGION_CN: "国内", REGION_INTL: "国际", REGION_LOCAL: "本地"}

# ---------------------------------------------------------------- 服务商表
PROVIDERS: list[dict] = [
    # ==================== 国内 ====================
    dict(id="deepseek", name="DeepSeek 深度求索", region=REGION_CN,
         base="https://api.deepseek.com/v1",
         key_url="https://platform.deepseek.com/api_keys",
         models=["deepseek-chat", "deepseek-reasoner"],
         note="最便宜的国内旗舰模型，写文案足够用"),

    dict(id="siliconflow", name="硅基流动 SiliconFlow", region=REGION_CN,
         base="https://api.siliconflow.cn/v1",
         key_url="https://cloud.siliconflow.cn/account/ak",
         models=["deepseek-ai/DeepSeek-V3", "deepseek-ai/DeepSeek-R1",
                 "Qwen/Qwen2.5-72B-Instruct", "Qwen/Qwen2.5-7B-Instruct",
                 "THUDM/glm-4-9b-chat"],
         note="一个 Key 通吃几十个模型，还有免费额度"),

    dict(id="dashscope", name="阿里通义千问（百炼）", region=REGION_CN,
         base="https://dashscope.aliyuncs.com/compatible-mode/v1",
         key_url="https://bailian.console.aliyun.com/",
         models=["qwen-max", "qwen-plus", "qwen-turbo", "qwen-long"]),

    dict(id="moonshot", name="月之暗面 Kimi", region=REGION_CN,
         base="https://api.moonshot.cn/v1",
         key_url="https://platform.moonshot.cn/console/api-keys",
         models=["kimi-latest", "moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
         note="长文本强，适合一次写整场直播脚本"),

    dict(id="zhipu", name="智谱 GLM", region=REGION_CN,
         base="https://open.bigmodel.cn/api/paas/v4",
         key_url="https://bigmodel.cn/usercenter/apikeys",
         models=["glm-4-plus", "glm-4-air", "glm-4-flash", "glm-4-long"],
         note="glm-4-flash 有免费额度"),

    dict(id="doubao", name="字节豆包（火山方舟）", region=REGION_CN,
         base="https://ark.cn-beijing.volces.com/api/v3",
         key_url="https://console.volcengine.com/ark",
         models=["doubao-pro-32k", "doubao-pro-128k", "doubao-lite-32k"],
         note="模型名要填控制台里的「接入点 ID」，形如 ep-2024xxxxxx"),

    dict(id="qianfan", name="百度文心（千帆）", region=REGION_CN,
         base="https://qianfan.baidubce.com/v2",
         key_url="https://console.bce.baidu.com/qianfan/ais/console/applicationConsole/application",
         models=["ernie-4.0-8k", "ernie-3.5-8k", "ernie-speed-8k"]),

    dict(id="hunyuan", name="腾讯混元", region=REGION_CN,
         base="https://api.hunyuan.cloud.tencent.com/v1",
         key_url="https://console.cloud.tencent.com/hunyuan/api-key",
         models=["hunyuan-turbo", "hunyuan-pro", "hunyuan-standard"]),

    dict(id="spark", name="讯飞星火", region=REGION_CN,
         base="https://spark-api-open.xf-yun.com/v1",
         key_url="https://console.xfyun.cn/services/cbm",
         models=["generalv3.5", "4.0Ultra", "lite"],
         note="APIKey 形如「APIKey:APISecret」的组合串"),

    dict(id="minimax", name="MiniMax 稀宇", region=REGION_CN,
         base="https://api.minimaxi.com/v1",
         key_url="https://platform.minimaxi.com/user-center/basic-information",
         models=["MiniMax-Text-01", "abab6.5s-chat"]),

    dict(id="yi", name="零一万物 Yi", region=REGION_CN,
         base="https://api.lingyiwanwu.com/v1",
         key_url="https://platform.lingyiwanwu.com/apikeys",
         models=["yi-large", "yi-lightning"]),

    dict(id="stepfun", name="阶跃星辰 StepFun", region=REGION_CN,
         base="https://api.stepfun.com/v1",
         key_url="https://platform.stepfun.com/interface-key",
         models=["step-2-16k", "step-1-8k"]),

    dict(id="baichuan", name="百川智能", region=REGION_CN,
         base="https://api.baichuan-ai.com/v1",
         key_url="https://platform.baichuan-ai.com/console/apikey",
         models=["Baichuan4", "Baichuan3-Turbo"]),

    dict(id="sensenova", name="商汤日日新 SenseNova", region=REGION_CN,
         base="https://api.sensenova.cn/compatible-mode/v1",
         key_url="https://console.sensecore.cn/",
         models=["SenseChat-5", "SenseChat-5-1202"]),

    dict(id="infini", name="无问芯穹 Infini-AI", region=REGION_CN,
         base="https://cloud.infini-ai.com/maas/v1",
         key_url="https://cloud.infini-ai.com/platform/ai",
         models=["deepseek-v3", "qwen2.5-72b-instruct"]),

    # ==================== 国际 ====================
    dict(id="openai", name="OpenAI（ChatGPT）", region=REGION_INTL,
         base="https://api.openai.com/v1",
         key_url="https://platform.openai.com/api-keys",
         models=["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "o3-mini"],
         note="国内直连不通，需要在「设置」里填代理地址"),

    dict(id="anthropic", name="Anthropic Claude", region=REGION_INTL,
         base="https://api.anthropic.com/v1",
         key_url="https://console.anthropic.com/settings/keys",
         models=["claude-sonnet-4-5", "claude-opus-4-1",
                 "claude-3-7-sonnet-latest", "claude-3-5-haiku-latest"],
         note="走官方 OpenAI 兼容层，写中文文案很稳"),

    dict(id="gemini", name="Google Gemini", region=REGION_INTL,
         base="https://generativelanguage.googleapis.com/v1beta/openai",
         key_url="https://aistudio.google.com/app/apikey",
         models=["gemini-3-flash-preview", "gemini-3.1-pro-preview",
                 "gemini-flash-latest", "gemini-pro-latest"],
         note="⚠ 国内必须先在「设置」里配代理，否则会报地区不支持；"
              "模型名常变，连不上就点「刷新」拉当前可用列表"),

    dict(id="xai", name="xAI Grok", region=REGION_INTL,
         base="https://api.x.ai/v1",
         key_url="https://console.x.ai/team/default/api-keys",
         models=["grok-4", "grok-3", "grok-3-mini"]),

    dict(id="mistral", name="Mistral AI", region=REGION_INTL,
         base="https://api.mistral.ai/v1",
         key_url="https://console.mistral.ai/api-keys",
         models=["mistral-large-latest", "mistral-small-latest", "open-mistral-nemo"]),

    dict(id="groq", name="Groq（超快推理）", region=REGION_INTL,
         base="https://api.groq.com/openai/v1",
         key_url="https://console.groq.com/keys",
         models=["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "qwen-2.5-32b"],
         note="免费额度大，出字速度极快"),

    dict(id="openrouter", name="OpenRouter（聚合几百个模型）", region=REGION_INTL,
         base="https://openrouter.ai/api/v1",
         key_url="https://openrouter.ai/keys",
         models=["openai/gpt-4o", "anthropic/claude-sonnet-4.5",
                 "google/gemini-2.5-pro", "deepseek/deepseek-chat", "x-ai/grok-4"],
         note="一个 Key 就能调几乎所有国际模型"),

    dict(id="together", name="Together AI", region=REGION_INTL,
         base="https://api.together.xyz/v1",
         key_url="https://api.together.ai/settings/api-keys",
         models=["meta-llama/Llama-3.3-70B-Instruct-Turbo",
                 "Qwen/Qwen2.5-72B-Instruct-Turbo"]),

    dict(id="fireworks", name="Fireworks AI", region=REGION_INTL,
         base="https://api.fireworks.ai/inference/v1",
         key_url="https://fireworks.ai/account/api-keys",
         models=["accounts/fireworks/models/llama-v3p3-70b-instruct",
                 "accounts/fireworks/models/qwen2p5-72b-instruct"]),

    dict(id="deepinfra", name="DeepInfra", region=REGION_INTL,
         base="https://api.deepinfra.com/v1/openai",
         key_url="https://deepinfra.com/dash/api_keys",
         models=["deepseek-ai/DeepSeek-V3",
                 "meta-llama/Llama-3.3-70B-Instruct"]),

    dict(id="cerebras", name="Cerebras（极速）", region=REGION_INTL,
         base="https://api.cerebras.ai/v1",
         key_url="https://cloud.cerebras.ai/",
         models=["llama-3.3-70b", "llama3.1-8b"]),

    dict(id="perplexity", name="Perplexity（带联网搜索）", region=REGION_INTL,
         base="https://api.perplexity.ai",
         key_url="https://www.perplexity.ai/settings/api",
         models=["sonar", "sonar-pro"],
         note="能联网查实时信息，适合抓热点"),

    dict(id="cohere", name="Cohere", region=REGION_INTL,
         base="https://api.cohere.ai/compatibility/v1",
         key_url="https://dashboard.cohere.com/api-keys",
         models=["command-r-plus-08-2024", "command-r-08-2024"]),

    # ==================== 本地 ====================
    dict(id="ollama", name="本地 Ollama（完全免费）", region=REGION_LOCAL,
         base="http://127.0.0.1:11434/v1", key_url="https://ollama.com/download",
         models=["qwen2.5:7b", "qwen2.5:14b", "deepseek-r1:7b", "llama3.1:8b"],
         note="装好 Ollama 后执行 ollama pull qwen2.5:7b，Key 随便填"),

    dict(id="lmstudio", name="本地 LM Studio", region=REGION_LOCAL,
         base="http://127.0.0.1:1234/v1", key_url="https://lmstudio.ai/",
         models=["local-model"],
         note="在 LM Studio 里开启 Local Server 即可"),

    dict(id="custom", name="自定义 OpenAI 兼容接口", region=REGION_LOCAL,
         base="", key_url="",
         models=[""],
         note="自己填 base_url（要带 /v1）和模型名"),
]

PROVIDER_MAP = {p["id"]: p for p in PROVIDERS}

ALL_MODELS = [(p["id"], m) for p in PROVIDERS for m in p["models"] if m]
MODEL_COUNT = len(ALL_MODELS)


def providers_by_region(region: str | None = None) -> list[dict]:
    if region:
        return [p for p in PROVIDERS if p["region"] == region]
    return PROVIDERS


def provider_label(p: dict) -> str:
    return f"{REGION_LABELS.get(p['region'], '')} · {p['name']}"


# ---------------------------------------------------------------- 取配置

def get_key(provider: str) -> str:
    return (CFG.get(f"llm.keys.{provider}") or "").strip()


def get_base(provider: str) -> str:
    p = PROVIDER_MAP.get(provider, {})
    return (CFG.get(f"llm.base_urls.{provider}") or p.get("base", "") or "").rstrip("/")


def key_url(provider: str) -> str:
    return (PROVIDER_MAP.get(provider, {}) or {}).get("key_url", "") or ""


def _headers(provider: str) -> dict:
    h = {"Content-Type": "application/json"}
    k = get_key(provider)
    if k:
        h["Authorization"] = f"Bearer {k}"
    if provider == "anthropic":
        # Anthropic 的 OpenAI 兼容层需要额外标记
        h["x-api-key"] = k
        h["anthropic-version"] = "2023-06-01"
    if provider == "openrouter":
        h["HTTP-Referer"] = "https://ttsstudio.local"
        h["X-Title"] = "TTSStudio"
    return h


def _payload(model: str, messages: list[dict], temperature: float,
             max_tokens: int, stream: bool) -> dict:
    p = {
        "model": model,
        "messages": messages,
        "temperature": float(temperature),
        "stream": stream,
    }
    if max_tokens:
        p["max_tokens"] = int(max_tokens)
    if model.lower().startswith(("o1", "o3", "o4", "deepseek-reasoner")):
        p.pop("temperature", None)
    return p


def _session():
    """统一的请求会话：代理只用我们自己算出来的那个，忽略环境变量里的"""
    s = requests.Session()
    s.trust_env = False
    pd = proxy_dict()
    if pd:
        s.proxies.update(pd)
    return s


def _post(provider: str, path: str, payload: dict, stream: bool):
    base = get_base(provider)
    return _session().post(
        f"{base}{path}", headers=_headers(provider), json=payload,
        timeout=(TIMEOUT_CONNECT, TIMEOUT_READ), stream=stream,
    )


# ---------------------------------------------------------------- 调用

def _precheck(provider: str, model: str) -> None:
    if not get_base(provider):
        raise RuntimeError("该服务商没有接口地址，请在「设置」里填写 base_url")
    if not model:
        raise RuntimeError("请先选择或填写模型名")
    if not get_key(provider) and provider not in ("ollama", "lmstudio", "custom"):
        url = key_url(provider)
        tail = f"\n申请地址：{url}" if url else ""
        raise RuntimeError(f"还没填该服务商的 API Key，去「设置 → 模型密钥」填一下{tail}")


def chat(provider: str, model: str, messages: list[dict],
         temperature: float | None = None, max_tokens: int | None = None) -> str:
    """非流式调用，返回完整文本"""
    _precheck(provider, model)
    temp = CFG.get("llm.temperature", 0.85) if temperature is None else temperature
    mt = CFG.get("llm.max_tokens", 2048) if max_tokens is None else max_tokens

    r = _post(provider, "/chat/completions", _payload(model, messages, temp, mt, False), False)
    if r.status_code >= 300:
        raise RuntimeError(_http_err(r, provider))
    j = r.json()
    try:
        msg = j["choices"][0]["message"]
    except Exception:
        raise RuntimeError(f"返回格式异常：{json.dumps(j, ensure_ascii=False)[:300]}")
    content = msg.get("content") or ""
    if not content and msg.get("reasoning_content"):
        content = msg["reasoning_content"]
    return content


def chat_stream(provider: str, model: str, messages: list[dict],
                on_delta: Callable[[str], None],
                temperature: float | None = None,
                max_tokens: int | None = None,
                should_stop: Callable[[], bool] | None = None,
                meta: dict | None = None) -> str:
    """流式调用，边收边回调；返回完整文本"""
    _precheck(provider, model)
    temp = CFG.get("llm.temperature", 0.85) if temperature is None else temperature
    mt = CFG.get("llm.max_tokens", 2048) if max_tokens is None else max_tokens

    r = _post(provider, "/chat/completions", _payload(model, messages, temp, mt, True), True)
    if r.status_code >= 300:
        raise RuntimeError(_http_err(r, provider))

    full: list[str] = []
    reasoning: list[str] = []
    for raw in r.iter_lines(decode_unicode=False):
        if should_stop and should_stop():
            break
        if not raw or not raw.startswith(b"data:"):
            continue
        data = raw[5:].strip()
        if data == b"[DONE]":
            break
        try:
            obj = json.loads(data)
            choice = obj["choices"][0]
            delta = choice.get("delta") or {}
            fr = choice.get("finish_reason")
            if fr and meta is not None:
                meta["finish_reason"] = fr
        except Exception:
            continue
        piece = delta.get("content") or ""
        if piece:
            full.append(piece)
            on_delta(piece)
        elif delta.get("reasoning_content"):
            reasoning.append(delta["reasoning_content"])

    out = "".join(full)
    if not out and reasoning:
        out = "".join(reasoning)
        on_delta(out)
    return out


def _http_err(r: requests.Response, provider: str = "") -> str:
    code = r.status_code
    hint = {
        400: "请求参数有问题：模型名不对，或该模型不支持这么长的输出（换个模型，或把字数要求调小）",
        401: "API Key 无效或没填",
        403: "该 Key 没有这个模型的权限，或余额不足",
        404: "模型名或接口地址不对（模型可能已下线，点模型旁的「刷新」拉取当前可用列表）",
        413: "内容太长，超出了模型上限",
        429: "触发限流或额度用尽，稍后再试",
        500: "服务商内部错误",
        502: "网关错误，稍后重试",
        503: "服务商繁忙",
    }.get(code, "")
    body = ""
    try:
        j = r.json()
        # Google 的错误体是数组：[{"error": {"message": "..."}}]
        if isinstance(j, list):
            j = j[0] if j else {}
        if not isinstance(j, dict):
            body = str(j)[:300]
            raise StopIteration
        e = j.get("error")
        if isinstance(e, dict):
            body = e.get("message") or json.dumps(e, ensure_ascii=False)
        elif e:
            body = str(e)
        else:
            body = j.get("message") or j.get("detail") or json.dumps(j, ensure_ascii=False)
    except StopIteration:
        pass
    except Exception:
        body = (r.text or "")[:300]

    extra = ""
    if code in (401, 403, 404) and provider:
        u = key_url(provider)
        if u:
            extra = f"\n去这里核对 Key 与模型权限：{u}"

    # 地区限制：Google 对部分 IP 直接拒绝，必须走代理
    low = str(body).lower()
    if "location is not supported" in low or "user location" in low:
        return ("地区限制：Google 不支持当前 IP 所在地区。\n"
                "请到「设置 → 网络代理」填上代理地址（如 http://127.0.0.1:7897）再试。")
    if code == 429:
        return ("配额用完了（免费层有每分钟/每日上限）。\n"
                "等一会儿或明天再试，也可以在服务商后台开通付费额度、或换一个 Key。\n"
                f"原始信息：{str(body)[:160]}")
    if code == 503:
        return ("该模型当前请求量过大（不是你的问题），稍等几十秒再试，或换个模型。\n"
                f"原始信息：{str(body)[:160]}")
    return f"HTTP {code} {hint}：{str(body)[:300]}{extra}"


def list_models(provider: str, timeout: int = 20) -> list[str]:
    """向服务商拉取当前可用模型（OpenAI 兼容的 /models 接口）"""
    base = get_base(provider)
    if not base:
        raise RuntimeError("该服务商没有接口地址")
    r = _session().get(f"{base}/models", headers=_headers(provider),
                       timeout=(TIMEOUT_CONNECT, timeout))
    if r.status_code >= 300:
        raise RuntimeError(_http_err(r, provider))
    try:
        data = r.json()
    except Exception:
        raise RuntimeError("返回不是 JSON，可能该服务商不支持 /models")

    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise RuntimeError("返回格式不认识（没有 data 数组）")

    out: list[str] = []
    for it in items:
        mid = ""
        if isinstance(it, dict):
            mid = str(it.get("id") or it.get("name") or "")
        elif isinstance(it, str):
            mid = it
        mid = mid.strip()
        if mid.startswith("models/"):
            mid = mid[len("models/"):]
        if mid and mid not in out:
            out.append(mid)
    out.sort()
    return out


def ping(provider: str, model: str) -> str:
    return chat(provider, model, [{"role": "user", "content": "回复两个字：在线"}],
                temperature=0.1, max_tokens=32)
