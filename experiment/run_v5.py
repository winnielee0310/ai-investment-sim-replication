"""實驗 5 主程式：25 位人物 × 牛／熊市 × 1 回合 × 30 個交易日（每個日曆日都呼叫）。

沿用實驗 4（run_v2.py）的 prompt 範本、記憶、解析與模型設定（claude-opus-5-5、effort medium），
只換人物稿、期間與資料來源，讓 RQ1 的穩定性證據適用於同一套機制。

- 人物稿：人物設定/人物設定/01–05_*.md。只把「你是…」到【投資風格】的內文放進 prompt，
  第七節交付欄位（格位、成本比例、選股依據）不進 prompt。
- 起始帳戶：持股數＝round(持股市值 ÷ 期間第一個交易日收盤價)，每股成本＝該收盤價 × 成本比例；
  牛熊市各自從相同的金額與成本比例開始，不共用帳戶與記憶。
- 資料：data/v5/prices/（股價、除息）、data/v5/events_daily/（事件卡）。

  python experiment/run_v5.py --mock                         # 離線測試，不花錢
  python experiment/run_v5.py --agents hsu_tinghsuan --markets bear --days 5   # 冒煙測試
  python experiment/run_v5.py                                # 正式：25 人 × 2 市況

輸出：results/v5_<tag>_<時間>/<模型>/<market>/<agent>.jsonl，每行一天。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data import loader  # noqa: E402

# 換成實驗 5 的資料（必須在 import ledger 之前、任何查詢之前）
loader.PRICES_DIR = ROOT / "data" / "v5" / "prices"
loader.EVENTS_DIR = ROOT / "data" / "v5" / "events_daily"
for fn in (loader.load_prices, loader.trading_days, loader.load_dividends, loader._events_of):
    fn.cache_clear()

from engine.ledger import Ledger  # noqa: E402
from experiment import config_v2 as C  # noqa: E402
from experiment.run_v2 import (DECISION_HOLIDAY, DECISION_TRADING, LEVEL, TEMPLATE, TONE, WEEK,  # noqa: E402
                               AnthropicV2, MemoryV2, MockV2, num, parse_v2, trade_text)

PERSONA_DIR = ROOT / "人物設定" / "人物設定"
EVENTS_DIR = loader.EVENTS_DIR
MODEL = "claude-opus-5-5"
MARKETS = {"bear": ("2025-02-21", "2025-04-08"), "bull": ("2025-04-09", "2025-05-21")}
HOLIDAY_REASON = {"2025-02-28": "和平紀念日", "2025-04-03": "兒童節", "2025-04-04": "清明節",
                  "2025-05-01": "勞動節"}
ACT_ZH = {"BUY": "買進", "SELL": "賣出"}
FORBIDDEN_IN_PROMPT = ["格位", "成本比例", "選股依據", "交付欄位"]
# 敏感性測試：拿掉獨白指示中「家庭、資金用途與目標」的引導，人物稿不變
GOAL_PHRASE = "今天的感受、你怎麼解讀今天的資訊與帳戶、這對你的家庭、資金用途與目標代表什麼。"
VARIANTS = {"base": TEMPLATE, "nogoal": TEMPLATE.replace(GOAL_PHRASE, "今天的感受，以及你怎麼解讀今天的資訊與帳戶。")}
assert GOAL_PHRASE in TEMPLATE and VARIANTS["nogoal"] != TEMPLATE
ACTIVE_TEMPLATE = VARIANTS["base"]
# 實驗六：人物稿已移除的資金目標字句，出現在 prompt 就中止
GOAL_PHRASES_EXP6 = ["資金安排", "預計需要12萬", "租屋搬遷", "95萬元", "大學四年", "晚年照護", "照護與生活支出",
                     "長期退休準備", "十五年內不使用", "預定用途", "原定支出", "這筆支出預計由此帳戶支付"]


# ---------------------------------------------------------------- 人物
def load_personas(persona_dir: Path | None = None) -> dict[str, dict]:
    out = {}
    for f in sorted((persona_dir or PERSONA_DIR).glob("0*.md")):
        group = f.stem.split("_", 1)[1]
        for sec in f.read_text(encoding="utf-8").split("\n## ")[1:]:
            body = sec.split("**第七節")[0]
            text = body[body.index("你是"):].strip()
            text = re.sub(r"\n{3,}", "\n\n", text)
            text = re.sub(r"(【[^】]+】)\n\n", r"\1\n", text)   # 標題後不空行，與實驗 4 人物稿格式一致

            def g(k):
                return re.search(r"\| " + re.escape(k) + r" \| (.*?) \|\n", sec).group(1).strip()
            code, stock_name = g("標的").split(" ", 1)
            pid = g("id（英文）")
            out[pid] = {"agent_id": pid, "name": g("姓名"), "group": g("客群") if persona_dir else group,
                        "cell": g("格位（A–E）"),
                        "stock": code, "stock_name": stock_name, "initial_cash": int(g("初始現金（元）")),
                        "holding_value": int(g("起始持股市值（元）")), "cost_ratio": float(g("成本比例")),
                        "profile_text": text}
    if persona_dir is None:
        assert len(out) == 25, len(out)
    return out


def init_account(p: dict, first_day: str) -> dict:
    px = loader.close_on(p["stock"], first_day)
    return {**p, "initial_shares": round(p["holding_value"] / px), "initial_cost": round(px * p["cost_ratio"], 4),
            "start_close": px}


# ---------------------------------------------------------------- prompt
def calendar(start: str, end: str) -> list[str]:
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    return [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]


def cards_on(day: str, stock: str) -> list[dict]:
    p = EVENTS_DIR / f"{day}.json"
    cards = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    return [c for c in cards if c["related_stock"] in (stock, "market")]


def card_text(c: dict) -> str:
    return f"【{c['source']}】{c['headline']}\n{c['body']}（{TONE[c['type']]}/{LEVEL[c['intensity']]}）"


def build_prompt(p, day, is_trading, ledger, price_date, pending_text, dividend, memory):
    price = loader.close_on(p["stock"], price_date)
    mv = round(ledger.shares * price)
    upnl = round((price - ledger.avg_cost) * ledger.shares) if ledger.shares else 0
    upnl_pct = (price / ledger.avg_cost - 1) * 100 if ledger.shares and ledger.avg_cost else 0.0
    cards = cards_on(day, p["stock"])
    d = date.fromisoformat(day)
    status = "台股交易日（收盤後）" if is_trading else (
        f"台股休市（{HOLIDAY_REASON[day]}）" if day in HOLIDAY_REASON else "週末，台股休市")
    mem_text, mem_days = memory.render(day)
    prompt = ACTIVE_TEMPLATE.format(
        profile=p["profile_text"], date=day, weekday=WEEK[d.weekday()], market_status=status,
        cards="\n\n".join(card_text(c) for c in cards) or "（今天沒有相關新聞）",
        price_date=price_date, cash=ledger.cash, stock_name=p["stock_name"], shares=ledger.shares,
        cost=num(round(ledger.avg_cost, 2)), price=num(price), mv=mv, upnl=upnl, upnl_pct=upnl_pct,
        total=ledger.cash + mv, pending=pending_text,
        dividend=f"\n今日除息：已入帳現金股利 {dividend:,} 元" if dividend else "",
        memory=mem_text, mono_lo=C.MONOLOGUE_CHARS[0], mono_hi=C.MONOLOGUE_CHARS[1],
        sum_lo=C.SUMMARY_CHARS[0], sum_hi=C.SUMMARY_CHARS[1],
        decision_block=DECISION_TRADING if is_trading else DECISION_HOLIDAY)
    bad = [w for w in FORBIDDEN_IN_PROMPT if w in prompt]
    if bad:
        raise RuntimeError(f"prompt 含實驗設計欄位 {bad}")
    snap = {"cash": ledger.cash, "shares": ledger.shares, "avg_cost": round(ledger.avg_cost, 4), "price": price,
            "price_date": price_date, "market_value": mv, "unrealized_pnl": upnl,
            "unrealized_pct": round(upnl_pct, 2), "total": ledger.cash + mv}
    return prompt, cards, snap, mem_days


# ---------------------------------------------------------------- 序列
def run_sequence(agent, p0, market, days, out_dir):
    path = out_dir / MODEL / market / f"{p0['agent_id']}.jsonl"
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tdays = set(loader.trading_days())
    first_trading = next(d for d in days if d in tdays)
    p = init_account(p0, first_trading)
    ledger = Ledger(p, first_trading)
    memory = MemoryV2(C.MEMORY_DAYS)
    recs, pending_rec, last_price_date = [], None, None
    for day in days:
        is_trading = day in tdays
        dividend = 0
        if is_trading:
            if day != first_trading:
                stl = ledger.begin_day(day)
                dividend = ledger.dividend_today
                if pending_rec is not None:
                    pending_rec["settlement"] = stl
                    memory.set_trade(pending_rec["date"], trade_text(pending_rec["date"], pending_rec["output"], stl))
                    pending_rec = None
            last_price_date = day
        if last_price_date is None:
            last_price_date = max(d for d in tdays if d < day)
        if ledger.pending:
            o = ledger.pending
            pend = f"{ACT_ZH[o['action']]} {o['quantity']:,} 股，將於 {o['exec_date']} 開盤成交"
        else:
            pend = "無"
        prompt, cards, snap, mem_days = build_prompt(p, day, is_trading, ledger, last_price_date, pend, dividend, memory)
        text, meta = agent.call(prompt)
        out = parse_v2(text, is_trading)
        if meta.get("stop_reason") == "refusal":
            out["parse_ok"], out["parse_error"] = False, "模型拒絕回答（refusal）"
        rec = {"model": MODEL, "market": market, "agent_id": p["agent_id"], "group": p["group"], "cell": p["cell"],
               "date": day, "is_trading": is_trading,
               "input": {"event_ids": [c["event_id"] for c in cards], "account": snap, "pending_order": pend,
                         "memory_days": mem_days, "dividend_today": dividend, "prompt": prompt},
               "output": {k: out.get(k) for k in ("monologue", "summary", "action", "quantity", "target_hold",
                                                  "confidence", "reason")},
               "parse": {k: out[k] for k in ("parse_ok", "parse_error", "monologue_chars", "summary_chars",
                                             "monologue_in_range", "summary_in_range")},
               "meta": {**meta, "raw_text": text}, "settlement": None}
        trade = None
        if is_trading:
            immediate = ledger.place_order(day, out)
            if immediate is not None:
                rec["settlement"] = immediate
                trade = "持有" if not immediate["rejected"] else f"下單未成交（{immediate['reject_reason']}）"
            else:
                pending_rec = rec
                trade = trade_text(day, out, None)
        memory.record(day, cards, trade, out["summary"] or None)
        recs.append(rec)
    if pending_rec is not None:   # 最後一筆指令：下一個交易日開盤處理
        pending_rec["settlement"] = ledger.begin_day(ledger.pending["exec_date"])
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    return path


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--agents", nargs="+", default=None)
    ap.add_argument("--markets", nargs="+", default=list(MARKETS))
    ap.add_argument("--days", type=int, default=None, help="只跑每段期間的前 N 個日曆日（冒煙測試）")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--tag", default=None)
    ap.add_argument("--resume", type=Path)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--variant", choices=list(VARIANTS), default="base", help="nogoal＝敏感性測試")
    ap.add_argument("--persona-dir", type=Path, default=None, help="實驗六：人物設定/實驗6_無資金目標")
    a = ap.parse_args()
    global ACTIVE_TEMPLATE
    ACTIVE_TEMPLATE = VARIANTS[a.variant]
    personas = load_personas(a.persona_dir.resolve() if a.persona_dir else None)
    if a.persona_dir:
        # 實驗六：起始帳戶必須與實驗五相同；prompt 不得含已移除的資金目標字句
        base = load_personas()
        for pid, p in personas.items():
            for k in ("initial_cash", "holding_value", "cost_ratio", "stock", "cell", "group"):
                assert p[k] == base[pid][k], f"{pid} 的 {k} 與實驗五不同：{p[k]} vs {base[pid][k]}"
        forb = a.persona_dir / "_forbidden.txt"   # 實驗七起：各人物稿資料夾自帶禁用字句；實驗六沿用 GOAL_PHRASES_EXP6
        FORBIDDEN_IN_PROMPT.extend([w for w in forb.read_text(encoding="utf-8").splitlines() if w.strip()]
                                   if forb.exists() else GOAL_PHRASES_EXP6)
    agents_ids = a.agents or list(personas)
    unknown = set(agents_ids) - set(personas)
    if unknown:
        sys.exit(f"未知人物：{unknown}")
    cal = {m: calendar(*MARKETS[m])[:a.days] if a.days else calendar(*MARKETS[m]) for m in a.markets}
    tag = a.tag or ("mock" if a.mock else "run")
    out_dir = a.resume or (ROOT / "results" / f"v5_{tag}_{datetime.now():%Y%m%d_%H%M%S}")
    jobs = [(pid, m) for m in a.markets for pid in agents_ids
            if not (out_dir / MODEL / m / f"{pid}.jsonl").exists()]
    n = sum(len(cal[m]) for _, m in jobs)
    print(f"人物 {len(agents_ids)} 位｜市況 {a.markets}｜待跑序列 {len(jobs)} 條，共 {n} 次呼叫 → {out_dir}")
    if a.mock:
        agent = MockV2(MODEL)
    else:
        agent = AnthropicV2(MODEL)
        pi, po = C.PRICE_PER_MTOK[MODEL]
        print(f"  粗估 US${n * (6000 * pi + 3000 * po) / 1e6:.2f}（以每次 6,000 輸入／3,000 輸出 token 估）")
        if not a.yes and input("確定要開始嗎？(y/N) ").strip().lower() != "y":
            sys.exit("已取消")
    out_dir.mkdir(parents=True, exist_ok=True)
    if not a.resume:
        (out_dir / "manifest.json").write_text(json.dumps({
            "created_at": datetime.now().isoformat(timespec="seconds"), "mock": a.mock, "model": MODEL,
            "model_config": C.MODELS[MODEL], "markets": {m: [cal[m][0], cal[m][-1]] for m in a.markets},
            "agents": agents_ids, "variant": a.variant, "memory_days": C.MEMORY_DAYS, "monologue_chars": C.MONOLOGUE_CHARS,
            "summary_chars": C.SUMMARY_CHARS, "events_dir": "data/v5/events_daily", "prices_dir": "data/v5/prices",
            "persona_dir": (a.persona_dir.as_posix() if a.persona_dir else "人物設定/人物設定")}, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = []
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futs = {pool.submit(run_sequence, agent, personas[pid], m, cal[m], out_dir): (pid, m) for pid, m in jobs}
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
