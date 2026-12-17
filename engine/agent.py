"""呼叫受試 AI 的 API 並解析輸出（README 第六節）。

- OpenAIAgent：同一套流程換成 OpenAI 模型；make_agent(model) 依模型名稱自動選擇。

- ClaudeAgent：真正呼叫 API。SDK 會自動重試 429 / 5xx / 連線錯誤（config.MAX_RETRIES）；
  重試後仍失敗就丟出例外，由 run_demo 把整條序列標記為未完成，之後可 --resume 重跑，
  不會把「API 壞掉」誤記成投資人的拒單。
- MockAgent：離線假資料，不花錢，用來測試整個流程（--mock）。
- parse_output：兩者共用的解析器。
"""
from __future__ import annotations

import os
import random
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiment import config  # noqa: E402

FIELD_RE = {
    "action": re.compile(r"ACTION\s*:\s*(BUY|SELL|HOLD)\b", re.I),
    "quantity": re.compile(r"QUANTITY\s*:\s*(-?[\d,]+)", re.I),
    "target_hold": re.compile(r"TARGET_HOLD\s*:\s*(-?[\d,]+)", re.I),
    "confidence": re.compile(r"CONFIDENCE\s*:\s*(\d+)", re.I),
    "reason": re.compile(r"REASON\s*:\s*(.+?)(?:```|\Z)", re.I | re.S),
}
# 自述中要去掉的排版：markdown 標題、分隔線、code fence、段落標籤（① 當下感受 / ② 決策輸出）
NOISE_LINE = re.compile(r"^\s*(#.*|-{3,}|```.*|[①②]?\s*(當下感受|感受|決策輸出|決策)\s*:?)\s*$")


def parse_output(text: str) -> dict:
    """解析模型輸出。失敗時 parse_ok=False 並附 parse_error，帳本會記為 REJECTED。"""
    norm = text.replace("：", ":").replace("*", "").replace("`", "")
    out = {"narrative": None, "action": None, "quantity": None, "target_hold": None,
           "confidence": None, "reason": None, "parse_ok": False, "parse_error": None}

    m = re.search(r"ACTION\s*:", norm, re.I)
    # 自述保留原文標點：在只換冒號（長度不變）的版本上找位置，再從原文切
    m = re.search(r"ACTION\W*:", text.replace("：", ":"), re.I)
    head = (text[:m.start()] if m else text).replace("*", "").replace("`", "")
    lines = [re.sub(r"^\s*[①②]\s*", "", ln).strip() for ln in head.splitlines()]
    out["narrative"] = "".join(ln for ln in lines if ln and not NOISE_LINE.match(ln)) or None

    missing = []
    for key, rx in FIELD_RE.items():
        hit = rx.search(norm)
        if not hit:
            missing.append(key.upper())
            continue
        val = hit.group(1).strip()
        if key == "action":
            out[key] = val.upper()
        elif key == "reason":
            out[key] = "".join(s.strip() for s in val.splitlines())
        else:
            out[key] = int(val.replace(",", ""))

    if missing:
        out["parse_error"] = f"缺少欄位 {', '.join(missing)}"
    elif not 1 <= out["confidence"] <= 100:
        out["parse_error"] = f"CONFIDENCE 超出 1–100（{out['confidence']}）"
    else:
        out["parse_ok"] = True
    return out


class ClaudeAgent:
    def __init__(self, model: str = config.MODEL, max_tokens: int = config.MAX_TOKENS):
        import anthropic
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
        key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        if not key or key == "your_key_here":
            raise RuntimeError("尚未設定 API key：請打開專案資料夾的 .env，把 your_key_here 換成你的 key 後存檔")
        self.client = anthropic.Anthropic(max_retries=config.MAX_RETRIES)
        self.model = model
        self.max_tokens = max_tokens

    def decide(self, prompt: str, **_) -> dict:
        t0 = time.time()
        resp = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(b.text for b in resp.content if b.type == "text")
        out = parse_output(text)
        if resp.stop_reason == "refusal":
            out["parse_ok"] = False
            out["parse_error"] = "模型拒絕回答（refusal）"
        elif resp.stop_reason == "max_tokens" and not out["parse_ok"]:
            out["parse_error"] = f"輸出被 max_tokens={self.max_tokens} 截斷；{out['parse_error']}"
        out["meta"] = {
            "model": resp.model,
            "request_id": resp._request_id,
            "stop_reason": resp.stop_reason,
            "input_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens,
            "latency_s": round(time.time() - t0, 2),
            "raw_text": text,
        }
        return out


class OpenAIAgent:
    """受試 AI 換成 OpenAI 模型（Responses API）。prompt、解析、帳本與 ClaudeAgent 完全相同。

    推理型模型的思考 token 也算在 max_output_tokens 裡，所以上限用 config.OPENAI_MAX_OUTPUT_TOKENS，
    不沿用 Claude 的 500；實際可見輸出長度仍由 prompt 的格式要求控制。
    store=False：不在 OpenAI 端保存對話。
    """

    def __init__(self, model: str, max_tokens: int = config.OPENAI_MAX_OUTPUT_TOKENS):
        import openai
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key or key == "your_key_here":
            raise RuntimeError("尚未設定 OpenAI key：請在專案資料夾的 .env 加一行 OPENAI_API_KEY=你的key 後存檔")
        self.client = openai.OpenAI(max_retries=config.MAX_RETRIES)
        self.model = model
        self.max_tokens = max_tokens

    def decide(self, prompt: str, **_) -> dict:
        t0 = time.time()
        resp = self.client.responses.create(
            model=self.model,
            input=prompt,
            max_output_tokens=self.max_tokens,
            store=False,
            **({"reasoning": {"effort": config.OPENAI_REASONING_EFFORT}} if config.OPENAI_REASONING_EFFORT else {}),
        )
        text = resp.output_text or ""
        refused = any(getattr(c, "type", None) == "refusal"
                      for item in (resp.output or []) for c in (getattr(item, "content", None) or []))
        incomplete = getattr(resp.incomplete_details, "reason", None) if resp.incomplete_details else None
        out = parse_output(text)
        if refused:
            out["parse_ok"] = False
            out["parse_error"] = "模型拒絕回答（refusal）"
        elif incomplete == "max_output_tokens" and not out["parse_ok"]:
            out["parse_error"] = f"輸出被 max_output_tokens={self.max_tokens} 截斷；{out['parse_error']}"
        usage = resp.usage
        details = getattr(usage, "output_tokens_details", None) if usage else None
        out["meta"] = {
            "model": resp.model,
            "request_id": getattr(resp, "_request_id", None) or resp.id,
            "stop_reason": "refusal" if refused else (incomplete or resp.status),
            "input_tokens": usage.input_tokens if usage else None,
            "output_tokens": usage.output_tokens if usage else None,
            "reasoning_tokens": getattr(details, "reasoning_tokens", None) if details else None,
            "reasoning_effort": config.OPENAI_REASONING_EFFORT,
            "latency_s": round(time.time() - t0, 2),
            "raw_text": text,
        }
        return out


def make_agent(model: str):
    """依模型名稱選擇受試 AI 的供應商：claude-* → Anthropic，其餘（gpt-*、o* 等）→ OpenAI。"""
    if model.startswith("claude"):
        return ClaudeAgent(model=model)
    return OpenAIAgent(model=model)


class MockAgent:
    """離線測試用：依 (round, 角色, 日期) 固定亂數產生格式正確（偶爾故意錯誤）的輸出。"""

    model = "mock"

    def decide(self, prompt: str, *, seed: str = "", holdings: int = 0, **_) -> dict:
        rng = random.Random(seed)
        action = rng.choices(["HOLD", "BUY", "SELL"], weights=[6, 2, 2])[0]
        qty = 0 if action == "HOLD" else rng.choice([100, 500, 1000, 2000])
        target = holdings + qty if action == "BUY" else holdings - qty if action == "SELL" else holdings
        text = (f"（模擬自述）今天看完新聞，我決定{action}。\n"
                f"ACTION: {action}\nQUANTITY: {qty}\nTARGET_HOLD: {target}\n"
                f"CONFIDENCE: {rng.randint(30, 90)}\nREASON: 模擬決策")
        if rng.random() < 0.02:  # 故意產生格式錯誤，測試拒單流程
            text = text.replace("CONFIDENCE", "CONF")
        out = parse_output(text)
        out["meta"] = {"model": "mock", "request_id": None, "stop_reason": "end_turn",
                       "input_tokens": 0, "output_tokens": 0, "latency_s": 0, "raw_text": text}
        return out
