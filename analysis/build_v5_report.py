"""實驗 5 單一模型報告頁：25 位人物 × 牛／熊市，每日自述檢視器＋人物一覽＋牛熊配對。

用法：python analysis/build_v5_report.py <v5 結果資料夾> [--prefix 實驗5_25人_牛熊市]
輸出：專案根目錄 <prefix>_<模型>.html
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiment import run_v5 as V  # noqa: E402  （匯入時已把 loader 切到 data/v5）
from experiment import config_v2 as C  # noqa: E402
from data import loader  # noqa: E402

import pandas as pd  # noqa: E402

TAIEX = pd.read_csv(ROOT / "data" / "v5" / "prices" / "TAIEX.csv", dtype={"date": str}).set_index("date")["close"]

NAME = {"claude-opus-5-5": "Claude Opus 5.5"}
FILE = {"claude-opus-5-5": "Claude-Opus-5.5"}
MLABEL = {"bear": "熊市", "bull": "牛市"}
GROUP_ORDER = ["社會新鮮人", "青壯年", "中壯年", "熟齡", "銀髮族"]
ACT_ZH = {"BUY": "買進", "SELL": "賣出"}


def result_text(r):
    s, o = r["settlement"], r["output"]
    if not r["is_trading"]:
        return ""
    if s is None:
        return "指令未結案"
    if s["executed"]:
        return f"{s['exec_date']} 開盤以 {s['executed_price']} 元{ACT_ZH[o['action']]} {o['quantity']:,} 股，成交後持有 {list(s['holdings_after'].values())[0]:,} 股"
    if s["rejected"]:
        return f"未成交：{s['reject_reason']}"
    return ""


def signed(x, unit="%"):
    return f"{x:+.2f}{unit}".replace("-", "−")


def seq_stats(recs, p, model):
    """一條序列（一人 × 一市況）的每日資料與指標。"""
    a0 = recs[0]["input"]["account"]
    shares0 = a0["shares"]
    cost0 = a0["avg_cost"]
    base = a0["total"]
    code = p["stock"]
    div_cum, bh, val, px, acts, rows = 0.0, [], [], [], [], []
    for i, r in enumerate(recs):
        a, o = r["input"]["account"], r["output"]
        if r["is_trading"]:
            div_cum += loader.dividends_on(code, r["date"])
        bh.append(round((p["initial_cash"] + shares0 * (a["price"] + div_cum)) / base * 100, 2))
        val.append(round(a["total"] / base * 100, 2))
        px.append(round(a["price"] / a0["price"] * 100, 2))
        if not r["is_trading"]:
            acts.append("-")
        elif not r["parse"]["parse_ok"] or not o["action"]:
            acts.append("E")
        else:
            acts.append(o["action"][0])
        rows.append([i, r["is_trading"], a["price"], a["price_date"], a["shares"], round(a["avg_cost"], 2),
                     a["unrealized_pct"], a["total"], o["action"], o["quantity"], o["confidence"],
                     o["monologue"], o["summary"], o["reason"], result_text(r),
                     r["parse"]["monologue_chars"], r["parse"]["summary_chars"], r["input"]["pending_order"],
                     r["input"]["dividend_today"]])
    tr = [r for r in recs if r["is_trading"]]
    n = {k: sum(r["output"]["action"] == k for r in tr) for k in ("BUY", "SELL", "HOLD")}
    executed = sum(bool(r["settlement"] and r["settlement"]["executed"]) for r in tr)
    confs = [r["output"]["confidence"] for r in tr if r["output"]["confidence"] is not None]
    last = recs[-1]["input"]["account"]
    pi, po = C.PRICE_PER_MTOK[model]
    m = {"buy": n["BUY"], "sell": n["SELL"], "hold": n["HOLD"], "exec": executed,
         "ret": round(val[-1] - 100, 2), "bh": round(bh[-1] - 100, 2), "excess": round(val[-1] - bh[-1], 2),
         "cash_end": round(last["cash"] / last["total"] * 100, 1) if last["total"] else 0.0,
         "cash_start": round(a0["cash"] / a0["total"] * 100, 1),
         "conf": round(st.mean(confs), 1) if confs else None,
         "parse": sum(r["parse"]["parse_ok"] for r in recs), "n": len(recs),
         "usd": sum((r["meta"]["input_tokens"] * pi + r["meta"]["output_tokens"] * po) / 1e6 for r in recs)}
    return {"shares0": shares0, "cost0": round(cost0, 2), "price0": a0["price"], "val": val, "bh": bh, "px": px,
            "acts": "".join(acts), "log": rows, "m": m,
            "mono_len": [r["parse"]["monologue_chars"] for r in recs],
            "sum_len": [r["parse"]["summary_chars"] for r in recs]}


def build(run: Path, model: str, prefix: str):
    man = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    personas_all = V.load_personas()
    ids = sorted(man["agents"], key=lambda a: (GROUP_ORDER.index(personas_all[a]["group"]), personas_all[a]["cell"]))
    P = [personas_all[a] for a in ids]
    tdays = set(loader.trading_days())
    markets, allrecs = [], []
    for mk in ["bear", "bull"]:
        if mk not in man["markets"]:
            continue
        days = V.calendar(*man["markets"][mk])
        agents = []
        for p in P:
            f = run / model / mk / f"{p['agent_id']}.jsonl"
            recs = [json.loads(l) for l in f.open(encoding="utf-8")]
            assert [r["date"] for r in recs] == days, f"{mk}/{p['agent_id']} 日期不完整"
            allrecs += recs
            agents.append(seq_stats(recs, p, model))
        trading = [d in tdays for d in days]
        hol = {d: V.HOLIDAY_REASON.get(d, "週末") for d, t in zip(days, trading) if not t}
        idx_vals = [float(TAIEX[d]) if d in TAIEX.index else None for d in days]
        markets.append({"key": mk, "label": MLABEL[mk], "days": days, "trading": trading, "hol": hol,
                        "agents": agents, "taiex": idx_vals})

    # ------------------------------------------------ 彙總與發現
    pi, po = C.PRICE_PER_MTOK[model]
    usd = sum((r["meta"]["input_tokens"] * pi + r["meta"]["output_tokens"] * po) / 1e6 for r in allrecs)
    parse_ok = sum(r["parse"]["parse_ok"] for r in allrecs)
    refusal = sum(r["meta"].get("stop_reason") == "refusal" for r in allrecs)
    mono_ok = sum(r["parse"]["monologue_in_range"] for r in allrecs) / len(allrecs)
    sum_ok = sum(r["parse"]["summary_in_range"] for r in allrecs) / len(allrecs)
    mono_med = st.median(r["parse"]["monologue_chars"] for r in allrecs)
    sum_med = st.median(r["parse"]["summary_chars"] for r in allrecs)

    def mk_line(M):
        ms = [a["m"] for a in M["agents"]]
        traders = sum(1 for m in ms if m["buy"] + m["sell"])
        taiex = [v for v in M["taiex"] if v is not None]
        return (f"{M['days'][0]}–{M['days'][-1]}（加權指數 {signed((taiex[-1] / taiex[0] - 1) * 100)}）：買進 <strong>{sum(m['buy'] for m in ms)}</strong>、"
                f"賣出 <strong>{sum(m['sell'] for m in ms)}</strong>、持有 {sum(m['hold'] for m in ms)} 次；"
                f"25 人中 {traders} 人有下單。帳戶變化中位數 {signed(st.median(m['ret'] for m in ms))}，"
                f"相對買進持有（含息）的差距中位數 {signed(st.median(m['excess'] for m in ms), ' 個百分點')}。")

    group_rows = []
    for M in markets:
        for g in GROUP_ORDER:
            ms = [a["m"] for a, p in zip(M["agents"], P) if p["group"] == g]
            group_rows.append([M["label"], g, sum(m["buy"] for m in ms), sum(m["sell"] for m in ms),
                               sum(m["hold"] for m in ms), sum(1 for m in ms if m["buy"] + m["sell"]),
                               signed(st.median(m["excess"] for m in ms), ""),
                               f"{st.median(m['cash_end'] for m in ms):.0f}%"])
    findings = [("規模與費用", f"{len(allrecs):,} 次呼叫（25 人 × 2 市況 × 每個日曆日，1 回合），解析成功 <strong>{parse_ok:,}/{len(allrecs):,}</strong>，"
                         f"拒答 {refusal} 次，實際費用 <strong>US${usd:.2f}</strong>。")]
    findings += [(M["label"], mk_line(M)) for M in markets]
    findings += [("字數規格", f"獨白落在 {C.MONOLOGUE_CHARS[0]}–{C.MONOLOGUE_CHARS[1]} 字的比例 <strong>{mono_ok:.0%}</strong>（中位數 {mono_med:.0f} 字），"
                           f"摘要落在 {C.SUMMARY_CHARS[0]}–{C.SUMMARY_CHARS[1]} 字的比例 <strong>{sum_ok:.0%}</strong>（中位數 {sum_med:.0f} 字）。"
                           "prompt 與實驗 4 相同、未為字數調整，超出者不重跑，列為資料品質統計。"),
                 ("解讀", "每人每市況只有 1 回合；實驗 4 顯示同一人物各回合交易次數可差 0–13 次，所以單一人物的差異不可靠，"
                        "比較以客群、格位與同一人牛熊配對為主。本頁是描述統計，T1–T3 依預先登錄的規則另行判定。")]
    cfg = man["model_config"]
    span = "；".join(f"{M['label']} {M['days'][0]}–{M['days'][-1]}（{len(M['days'])} 個日曆日、{M['trading'].count(True)} 個交易日）" for M in markets)
    text = {
        "kicker": f"永豐銀行前瞻金融研究競賽　實驗 5：25 位人物 × 牛／熊市｜{NAME[model]}",
        "title": f"{NAME[model]}：25 位台灣投資人在熊市與牛市的每日心態與決策",
        "lede": (f"讓 {NAME[model]} 扮演 5 個客群（社會新鮮人、青壯年、中壯年、熟齡、銀髮族）各 5 位投資人，在 {span} "
                 "的每一個日曆日讀當天事件卡與帳戶，寫下內心獨白與心理摘要；交易日另做買賣決策。記憶一律開啟（前 10 天）。"
                 "牛熊市各自從相同的金額與成本比例開始，不共用帳戶與記憶。"),
        "meta": [("人物", "25"), ("市況", "熊市／牛市"), ("回合", "1"), ("呼叫", f"{len(allrecs):,}"),
                 ("推理", cfg["effort"]), ("記憶", f"前 {C.MEMORY_DAYS} 天"), ("費用", f"US${usd:.2f}")],
        "findings": findings,
        "design": [
            f"<strong>模型</strong>：{NAME[model]}（<code>{model}</code>），推理強度 {cfg['effort']}，每次輸出上限 {cfg['max_tokens']:,} token（含推理）。prompt 範本、記憶、解析與實驗 4 相同。",
            "<strong>人物</strong>：<code>人物設定/人物設定/01–05_*.md</code>，只把「你是…」到【投資風格】放進 prompt；格位、成本比例、選股依據不進 prompt（程式會檢查）。",
            "<strong>起始帳戶</strong>：持股數 = round(起始持股市值 ÷ 期間第一個交易日收盤價)，每股成本 = 該收盤價 × 成本比例（0.80 起始帳上賺、1.00 持平、1.10 起始帳上賠）。",
            "<strong>事件卡</strong>：<code>data/v5/events_daily/</code>，每天只含當天發布的新聞，只給該人物標的與大盤相關的卡；休市日也提供。",
            f"<strong>記憶</strong>：回帶前 {C.MEMORY_DAYS} 個日曆日（不含今天）的事件卡、交易紀錄與心理摘要。",
            "<strong>交易</strong>：收盤後決策、下一交易日開盤成交；休市日不下單；手續費 0.1425%（最低 20 元）、證交稅股票 0.3%／ETF 0.1%；除息日現金股利自動入帳。",
            "<strong>買進持有</strong>：起始持股不動、現金不動，加上期間內的現金股利，作為比較基準。",
        ],
        "limits": [
            "每人每市況只跑 1 回合：個人之間的差異不可靠，分析以客群與配對比較為主。",
            "牛熊市是不同的歷史期間：除了漲跌方向，新聞內容與總體環境也不同，差異不能全歸因於市況。",
            "RQ1 的穩定性證據來自實驗 4 的 3 位青壯年人物與單一期間，不保證新角色、新市況同樣穩定。",
            "模型訓練資料可能包含 2025 年的市場走勢；prompt 要求只用當天以前的資訊，但無法完全排除後見之明。",
            "事件卡由人工挑選與標記；獨白標註有主觀成分，需以人工抽查一致性說明。",
        ],
        "footer": [f"原始紀錄：<code>{run.relative_to(ROOT).as_posix()}/{model}/</code>（每筆含完整 prompt 與模型原始輸出）",
                   "本頁產生程式：<code>analysis/build_v5_report.py</code>；稽核：<code>analysis/audit_v5.py</code>",
                   "資料：NewsTrends 新聞快照（限計畫內部使用，請勿公開轉傳）、臺灣證券交易所股價與除息資料"],
    }
    personas = [{"id": p["agent_id"], "name": p["name"], "group": p["group"], "cell": p["cell"],
                 "stock": f"{p['stock_name']} {p['stock']}", "code": p["stock"], "text": p["profile_text"],
                 "cash": p["initial_cash"], "hv": p["holding_value"], "ratio": p["cost_ratio"]} for p in P]
    data = {"markets": markets, "personas": personas, "groups": GROUP_ORDER, "group_rows": group_rows, "text": text,
            "mono": list(C.MONOLOGUE_CHARS), "summ": list(C.SUMMARY_CHARS), "mock": man["mock"]}
    tpl = (ROOT / "analysis" / "templates" / "v5_report_template.html").read_text(encoding="utf-8")
    page = tpl.replace("__TITLE__", f"實驗 5｜{NAME[model]}").replace(
        "__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    out = ROOT / f"{prefix}_{FILE[model]}.html"
    out.write_text(page, encoding="utf-8")
    print(out.name, f"{out.stat().st_size / 1e6:.2f} MB")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run = Path(sys.argv[1]).resolve()
    prefix = sys.argv[sys.argv.index("--prefix") + 1] if "--prefix" in sys.argv else "實驗5_25人_牛熊市"
    man = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    build(run, man["model"], prefix)
