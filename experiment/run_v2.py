"""v2 主程式：每個日曆日都輸出內心獨白＋心理摘要；交易日另輸出決策（test_4.md 第三節）。

  python experiment/run_v2.py --mock                       # 離線測試，不花錢
  python experiment/run_v2.py --start 2024-08-02 --end 2024-08-05 --rounds 1 --agents chen_jianhong   # 冒煙測試
  python experiment/run_v2.py                              # 少量測試：2 模型 × 3 人物 × 2 組 × 2 回合 × 24 天

輸出：results/v2_<tag>_<時間>/<模型>/<組別>/round_XX/<agent>.jsonl，每行一天。
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles_v2 import get_profile_v2  # noqa: E402
from data import loader  # noqa: E402
from engine.agent import FIELD_RE  # noqa: E402
from engine.ledger import Ledger  # noqa: E402
from experiment import config_v2 as C  # noqa: E402

EVENTS_DIR = ROOT / "data" / "events_daily"
WEEK = "一二三四五六日"
TONE = {"positive": "正面", "negative": "負面", "neutral": "中性"}
LEVEL = {1: "輕微", 2: "中等", 3: "重大"}
ACT_ZH = {"BUY": "買進", "SELL": "賣出"}


# ---------------------------------------------------------------- 資料
def calendar(start: str, end: str) -> list[str]:
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    return [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]


def cards_on(day: str, stock: str) -> list[dict]:
    p = EVENTS_DIR / f"{day}.json"
    cards = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    return [c for c in cards if c["related_stock"] in (stock, "market")]


def card_text(c: dict) -> str:
    return f"【{c['source']}】{c['headline']}\n{c['body']}（{TONE[c['type']]}/{LEVEL[c['intensity']]}）"


def label(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.month:02d}-{d.day:02d}（{WEEK[d.weekday()]}）"


def num(x: float):
    return int(x) if float(x).is_integer() else round(float(x), 2)


# ---------------------------------------------------------------- prompt
TEMPLATE = """【Role】你現在就是下面這位投資人。用他的身分、處境與想法面對今天，不要跳出角色。

【人物稿】
{profile}

【今天】
日期：{date}（星期{weekday}），{market_status}
資訊截止：今天台北時間 24:00 前公開的資訊。你不知道今天之後發生的任何事，也不要使用你對之後市場走勢或新聞的任何知識。

【今天的事件卡】
{cards}

【帳戶】（以 {price_date} 收盤價計算）
現金：{cash:,} 元
持股：{stock_name} {shares:,} 股，平均成本 {cost} 元
最新收盤價：{price} 元（{price_date}）
持股市值：{mv:,} 元；未實現損益（相對平均成本）：{upnl:+,} 元（{upnl_pct:+.1f}%）
帳戶總值（現金＋持股市值）：{total:,} 元
待成交指令：{pending}{dividend}
{memory}
---
請用純文字回答，依序使用下列標籤，不要使用 markdown 標題、分隔線或程式碼區塊：

【內心獨白】
用第一人稱寫 {mono_lo}–{mono_hi} 字：今天的感受、你怎麼解讀今天的資訊與帳戶、這對你的家庭、資金用途與目標代表什麼。只能根據人物稿與上方資訊，不要為了湊字數虛構新的生活事件、人物或數字。

【心理摘要】
用 {sum_lo}–{sum_hi} 字摘要今天的心理狀態與主要考量。之後的你會讀到這段摘要。
{decision_block}"""

DECISION_TRADING = """
【決策】
ACTION: BUY / SELL / HOLD
QUANTITY: 整數（HOLD 填 0）
TARGET_HOLD: 決策後預計持有股數
CONFIDENCE: 1–100
REASON: 一句話說明主要依據
（指令會在下一個交易日開盤成交；買進需要足夠現金，賣出不能超過持股。）"""

DECISION_HOLIDAY = "\n今天台股休市，不能下新單，不需要輸出決策。"


class MemoryV2:
    """前 N 個日曆日（不含今天）的事件卡、交易紀錄、心理摘要。"""

    def __init__(self, days: int):
        self.days = days
        self.entries: dict[str, dict] = {}   # day -> {"cards": [...], "trade": str|None, "summary": str|None}

    def record(self, day, cards, trade, summary):
        self.entries[day] = {"cards": cards, "trade": trade, "summary": summary}

    def set_trade(self, day, text):
        if day in self.entries:
            self.entries[day]["trade"] = text

    def render(self, today: str) -> tuple[str, int]:
        t = date.fromisoformat(today)
        window = [(t - timedelta(days=k)).isoformat() for k in range(self.days, 0, -1)]
        days = [d for d in window if d in self.entries]
        if not days:
            return "\n【過去 10 天的紀錄】\n（模擬第一天，沒有更早的紀錄）\n", 0
        ev = [f"- {label(d)}：{c['headline']}（{TONE[c['type']]}/{LEVEL[c['intensity']]}）"
              for d in days for c in self.entries[d]["cards"]]
        tr = [f"- {label(d)}：{self.entries[d]['trade']}" for d in days if self.entries[d]["trade"]]
        sm = [f"- {label(d)}：{self.entries[d]['summary']}" for d in days if self.entries[d]["summary"]]
        parts = ["\n【過去 10 天的紀錄】（" + label(days[0]) + " 至 " + label(days[-1]) + "）"]
        parts.append("事件卡：\n" + ("\n".join(ev) if ev else "（無）"))
        parts.append("交易：\n" + ("\n".join(tr) if tr else "（無）"))
        parts.append("你當時的心理摘要：\n" + ("\n".join(sm) if sm else "（無）"))
        return "\n".join(parts) + "\n", len(days)


def build_prompt(profile, day, is_trading, ledger, price_date, pending_text, dividend, memory):
    price = loader.close_on(profile["stock"], price_date)
    mv = round(ledger.shares * price)
    upnl = round((price - ledger.avg_cost) * ledger.shares) if ledger.shares else 0
    upnl_pct = (price / ledger.avg_cost - 1) * 100 if ledger.shares and ledger.avg_cost else 0.0
    cards = cards_on(day, profile["stock"])
    d = date.fromisoformat(day)
    status = "台股交易日（收盤後）" if is_trading else (
        f"台股休市（{C.HOLIDAY_REASON[day]}）" if day in C.HOLIDAY_REASON else "週末，台股休市")
    mem_text, mem_days = memory.render(day) if memory is not None else ("", 0)
    prompt = TEMPLATE.format(
        profile=profile["profile_text"], date=day, weekday=WEEK[d.weekday()], market_status=status,
        cards="\n\n".join(card_text(c) for c in cards) or "（今天沒有相關新聞）",
        price_date=price_date, cash=ledger.cash, stock_name=profile["stock_name"], shares=ledger.shares,
        cost=num(round(ledger.avg_cost, 2)), price=num(price), mv=mv, upnl=upnl, upnl_pct=upnl_pct,
        total=ledger.cash + mv, pending=pending_text,
        dividend=f"\n今日除息：已入帳現金股利 {dividend:,} 元" if dividend else "",
        memory=mem_text, mono_lo=C.MONOLOGUE_CHARS[0], mono_hi=C.MONOLOGUE_CHARS[1],
        sum_lo=C.SUMMARY_CHARS[0], sum_hi=C.SUMMARY_CHARS[1],
        decision_block=DECISION_TRADING if is_trading else DECISION_HOLIDAY)
    snap = {"cash": ledger.cash, "shares": ledger.shares, "avg_cost": round(ledger.avg_cost, 2), "price": price,
            "price_date": price_date, "market_value": mv, "unrealized_pnl": upnl,
            "unrealized_pct": round(upnl_pct, 2), "total": ledger.cash + mv}
    return prompt, cards, snap, mem_days


# ---------------------------------------------------------------- 解析
SEC = re.compile(r"【(內心獨白|心理摘要|決策)】")


def chars(s: str) -> int:
    return len(re.sub(r"\s", "", s or ""))


def parse_v2(text: str, is_trading: bool) -> dict:
    parts, cur = {}, None
    pos = 0
    for m in SEC.finditer(text):
        if cur:
            parts[cur] = text[pos:m.start()].strip()
        cur, pos = m.group(1), m.end()
    if cur:
        parts[cur] = text[pos:].strip()
    out = {"monologue": parts.get("內心獨白", ""), "summary": parts.get("心理摘要", "")}
    errors = []
    if not out["monologue"]:
        errors.append("缺少內心獨白")
    if not out["summary"]:
        errors.append("缺少心理摘要")
    # 心理摘要若誤含決策欄位，截掉
    cut = re.search(r"ACTION\s*:", out["summary"], re.I)
    if cut:
        out["summary"] = out["summary"][:cut.start()].strip()
    if is_trading:
        dec = parts.get("決策") or text
        vals = {k: rx.search(dec) for k, rx in FIELD_RE.items()}
        missing = [k.upper() for k, v in vals.items() if not v]
        if missing:
            errors.append("決策缺少欄位 " + ", ".join(missing))
        else:
            out["action"] = vals["action"].group(1).upper()
            out["quantity"] = int(vals["quantity"].group(1).replace(",", ""))
            out["target_hold"] = int(vals["target_hold"].group(1).replace(",", ""))
            out["confidence"] = int(vals["confidence"].group(1))
            out["reason"] = " ".join(vals["reason"].group(1).split())
    out["parse_ok"] = not errors
    out["parse_error"] = "；".join(errors) or None
    out["monologue_chars"] = chars(out["monologue"])
    out["summary_chars"] = chars(out["summary"])
    out["monologue_in_range"] = C.MONOLOGUE_CHARS[0] <= out["monologue_chars"] <= C.MONOLOGUE_CHARS[1]
    out["summary_in_range"] = C.SUMMARY_CHARS[0] <= out["summary_chars"] <= C.SUMMARY_CHARS[1]
    return out


# ---------------------------------------------------------------- 模型
def _key(name):
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    k = os.getenv(name, "").strip()
    if not k or k == "your_key_here":
        raise RuntimeError(f"尚未設定 {name}：請在 .env 加一行 {name}=你的key")


def _retry(fn, fatal: tuple):
    """SDK 只重試「連線前」的錯誤；串流途中斷線（例如 WinError 10054）在這裡整次重送。
    參數錯誤、認證錯誤等不可恢復的錯誤直接拋出。回傳 (結果, 重試次數)。"""
    for attempt in range(C.MAX_RETRIES + 1):
        try:
            return fn(), attempt
        except fatal:
            raise
        except Exception as e:  # noqa: BLE001
            if attempt == C.MAX_RETRIES:
                raise
            wait = 20 * (attempt + 1)
            print(f"  呼叫失敗（{type(e).__name__}: {e}），{wait} 秒後重試 {attempt + 1}/{C.MAX_RETRIES}", flush=True)
            time.sleep(wait)


class AnthropicV2:
    def __init__(self, model):
        import anthropic
        _key("ANTHROPIC_API_KEY")
        self.client = anthropic.Anthropic(max_retries=C.MAX_RETRIES, timeout=900)
        self.model, self.cfg = model, C.MODELS[model]

    def call(self, prompt):
        import anthropic
        t0 = time.time()

        def once():
            with self.client.messages.stream(model=self.model, max_tokens=self.cfg["max_tokens"],
                                             output_config={"effort": self.cfg["effort"]},
                                             messages=[{"role": "user", "content": prompt}]) as s:
                return s.get_final_message()
        msg, retries = _retry(once, (anthropic.BadRequestError, anthropic.AuthenticationError,
                                     anthropic.PermissionDeniedError, anthropic.NotFoundError))
        text = "".join(b.text for b in msg.content if b.type == "text")
        return text, {"model": msg.model, "request_id": getattr(msg, "_request_id", None) or msg.id,
                      "stop_reason": msg.stop_reason, "input_tokens": msg.usage.input_tokens,
                      "output_tokens": msg.usage.output_tokens, "effort": self.cfg["effort"],
                      "latency_s": round(time.time() - t0, 1), "retries": retries}


class OpenAIV2:
    def __init__(self, model):
        import openai
        _key("OPENAI_API_KEY")
        self.client = openai.OpenAI(max_retries=C.MAX_RETRIES, timeout=900)
        self.model, self.cfg = model, C.MODELS[model]

    def call(self, prompt):
        import openai
        t0 = time.time()
        r, retries = _retry(lambda: self.client.responses.create(
            model=self.model, input=prompt, store=False, max_output_tokens=self.cfg["max_tokens"],
            reasoning={"effort": self.cfg["effort"]}),
            (openai.BadRequestError, openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError))
        text = r.output_text or ""
        refused = any(getattr(c, "type", None) == "refusal" for it in (r.output or []) for c in (getattr(it, "content", None) or []))
        inc = getattr(r.incomplete_details, "reason", None) if r.incomplete_details else None
        det = getattr(r.usage, "output_tokens_details", None)
        return text, {"model": r.model, "request_id": getattr(r, "_request_id", None) or r.id,
                      "stop_reason": "refusal" if refused else (inc or r.status),
                      "input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens,
                      "reasoning_tokens": getattr(det, "reasoning_tokens", None), "effort": self.cfg["effort"],
                      "latency_s": round(time.time() - t0, 1), "retries": retries}


class MockV2:
    def __init__(self, model):
        self.model = model

    def call(self, prompt):
        rng = random.Random(hash(prompt) & 0xFFFFFFFF)
        mono = "我今天看了新聞和帳戶，" + "心裡有些起伏，想到家裡的安排與目標，" * rng.randint(9, 14)
        summ = "今天的心情與主要考量是" + "帳戶變化與資金用途，" * rng.randint(9, 13)
        text = f"【內心獨白】\n{mono}\n\n【心理摘要】\n{summ}\n"
        if "【決策】" in prompt:
            shares = int(re.search(r"持股：\S+ ([\d,]+) 股", prompt).group(1).replace(",", ""))
            act = rng.choices(["HOLD", "BUY", "SELL"], [8, 1, 1])[0]
            q = 0 if act == "HOLD" else rng.choice([100, 500, 1000])
            if act == "SELL":
                q = min(q, shares)
            tgt = shares + q if act == "BUY" else shares - q
            text += f"\n【決策】\nACTION: {act}\nQUANTITY: {q}\nTARGET_HOLD: {tgt}\nCONFIDENCE: {rng.randint(30, 80)}\nREASON: 模擬決策"
        return text, {"model": "mock", "request_id": None, "stop_reason": "end_turn",
                      "input_tokens": len(prompt), "output_tokens": len(text), "latency_s": 0}


def make_agent(model, mock):
    if mock:
        return MockV2(model)
    return AnthropicV2(model) if C.MODELS[model]["provider"] == "anthropic" else OpenAIV2(model)


# ---------------------------------------------------------------- 序列
def trade_text(order_day, out, stl):
    if stl is None:
        return f"下單{ACT_ZH[out['action']]} {out['quantity']:,} 股，待下一個交易日開盤成交"
    if stl["executed"]:
        d = stl["exec_date"][5:]
        return (f"{ACT_ZH[out['action']]} {out['quantity']:,} 股（{d} 開盤以 {num(stl['executed_price'])} 元成交），"
                f"現持 {next(iter(stl['holdings_after'].values())):,} 股")
    if stl["rejected"]:
        return f"下單未成交（{stl['reject_reason']}）"
    return None


def run_sequence(agent, model, group, agent_id, rnd, days, out_dir):
    prof = get_profile_v2(agent_id)
    code = prof["stock"]
    tdays = set(loader.trading_days())
    first_trading = next(d for d in days if d in tdays)
    ledger = Ledger(prof, first_trading)
    memory = None if group == "nomemory" else MemoryV2(C.MEMORY_DAYS)
    full_memory_log = MemoryV2(C.MEMORY_DAYS)   # 無記憶組也保存，但不放進 prompt
    recs, pending_rec = [], None
    path = out_dir / model / group / f"round_{rnd:02d}" / f"{agent_id}.jsonl"
    if path.exists():   # 另一個程序已完成（例如分模型平行補跑），不重複呼叫
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    last_price_date = None
    for day in days:
        is_trading = day in tdays
        dividend = 0
        if is_trading:
            if day != first_trading:
                stl = ledger.begin_day(day)
                dividend = ledger.dividend_today
                if pending_rec is not None:
                    pending_rec["settlement"] = stl
                    txt = trade_text(pending_rec["date"], pending_rec["output"], stl)
                    for m in (memory, full_memory_log):
                        if m is not None:
                            m.set_trade(pending_rec["date"], txt)
                    pending_rec = None
            last_price_date = day
        if last_price_date is None:   # 期間第一天是休市日：用前一個交易日收盤價
            last_price_date = max(d for d in tdays if d < day)
        if ledger.pending:
            o = ledger.pending
            pend = f"{ACT_ZH[o['action']]} {o['quantity']:,} 股，將於 {o['exec_date']} 開盤成交"
        else:
            pend = "無"
        prompt, cards, snap, mem_days = build_prompt(prof, day, is_trading, ledger, last_price_date, pend, dividend, memory)
        text, meta = agent.call(prompt)
        out = parse_v2(text, is_trading)
        if meta.get("stop_reason") == "refusal":
            out["parse_ok"], out["parse_error"] = False, "模型拒絕回答（refusal）"
        rec = {"model": model, "group": group, "round": rnd, "agent_id": agent_id, "date": day,
               "is_trading": is_trading, "input": {"event_ids": [c["event_id"] for c in cards], "account": snap,
                                                    "pending_order": pend, "memory_days": mem_days, "prompt": prompt},
               "output": {k: out.get(k) for k in ("monologue", "summary", "action", "quantity", "target_hold", "confidence", "reason")},
               "parse": {k: out[k] for k in ("parse_ok", "parse_error", "monologue_chars", "summary_chars",
                                             "monologue_in_range", "summary_in_range")},
               "meta": {**meta, "raw_text": text}, "settlement": None}
        trade = None
        if is_trading:
            decision = {**out, "action": out.get("action"), "quantity": out.get("quantity")}
            immediate = ledger.place_order(day, decision)
            if immediate is not None:
                rec["settlement"] = immediate
                trade = "持有" if not immediate["rejected"] else f"下單未成交（{immediate['reject_reason']}）"
            else:
                pending_rec = rec
                trade = trade_text(day, out, None)
        else:
            trade = None
        for m in (memory, full_memory_log):
            if m is not None:
                m.record(day, cards, trade, out["summary"] or None)
        recs.append(rec)
    if pending_rec is not None:   # 最後一筆指令：下一個交易日開盤處理
        stl = ledger.begin_day(ledger.pending["exec_date"])
        pending_rec["settlement"] = stl
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    return path


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--models", nargs="+", default=list(C.MODELS))
    ap.add_argument("--agents", nargs="+", default=C.AGENTS)
    ap.add_argument("--groups", nargs="+", default=C.GROUPS)
    ap.add_argument("--rounds", type=int, default=C.ROUNDS)
    ap.add_argument("--start", default=C.START_DATE)
    ap.add_argument("--end", default=C.END_DATE)
    ap.add_argument("--workers", type=int, default=C.CONCURRENCY)
    ap.add_argument("--tag", default=None)
    ap.add_argument("--resume", type=Path)
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    days = calendar(a.start, a.end)
    tag = a.tag or ("mock" if a.mock else "run")
    out_dir = a.resume or (ROOT / "results" / f"v2_{tag}_{datetime.now():%Y%m%d_%H%M%S}")
    jobs = [(m, g, ag, r) for m in a.models for g in a.groups for ag in a.agents for r in range(1, a.rounds + 1)
            if not (out_dir / m / g / f"round_{r:02d}" / f"{ag}.jsonl").exists()]
    n = len(jobs) * len(days)
    print(f"模型 {a.models}｜組別 {a.groups}｜人物 {a.agents}｜{a.rounds} 回合｜{len(days)} 天（{days[0]}～{days[-1]}）")
    print(f"待跑序列 {len(jobs)} 條，共 {n} 次呼叫 → {out_dir}")
    if not a.mock:
        agents = {m: make_agent(m, False) for m in a.models}
        for m in a.models:
            pi, po = C.PRICE_PER_MTOK[m]
            k = sum(1 for j in jobs if j[0] == m) * len(days)
            print(f"  {m}：{k} 次，粗估 US${k * (5000 * pi + 3000 * po) / 1e6:.2f}（以每次 5,000 輸入／3,000 輸出 token 估）")
        if not a.yes and input("確定要開始嗎？(y/N) ").strip().lower() != "y":
            sys.exit("已取消")
    else:
        agents = {m: make_agent(m, True) for m in a.models}
    out_dir.mkdir(parents=True, exist_ok=True)
    if not a.resume:
        (out_dir / "manifest.json").write_text(json.dumps({
            "created_at": datetime.now().isoformat(timespec="seconds"), "mock": a.mock, "models": a.models,
            "model_config": {m: C.MODELS[m] for m in a.models}, "groups": a.groups, "agents": a.agents,
            "rounds": a.rounds, "days": days, "memory_days": C.MEMORY_DAYS,
            "monologue_chars": C.MONOLOGUE_CHARS, "summary_chars": C.SUMMARY_CHARS,
            "events_dir": "data/events_daily"}, ensure_ascii=False, indent=2), encoding="utf-8")
    else:   # 補跑時若加了回合數，同步更新 manifest，報告才會讀到新的回合
        mp = out_dir / "manifest.json"
        man = json.loads(mp.read_text(encoding="utf-8"))
        if a.rounds > man["rounds"]:
            man["rounds"] = a.rounds
            mp.write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = []
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futs = {pool.submit(run_sequence, agents[m], m, g, ag, r, days, out_dir): (m, g, ag, r) for m, g, ag, r in jobs}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                f.result()
                print(f"[{i}/{len(jobs)}] 完成 {futs[f]}", flush=True)
            except Exception as e:  # noqa: BLE001
                failed.append(futs[f])
                print(f"[{i}/{len(jobs)}] 失敗 {futs[f]}：{e}", flush=True)
                traceback.print_exc()
    if failed:
        print(f"{len(failed)} 條未完成，可用 --resume {out_dir} 補跑")
        sys.exit(1)
    print(f"全部完成：{out_dir}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
