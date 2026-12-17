"""v2 單一模型報告頁（每日心態紀錄＋有／無記憶切換＋每日自述檢視器）。

用法：python analysis/build_v2_report.py <v2 結果資料夾> [--prefix 實驗4_少量測試]
輸出：專案根目錄 <prefix>_<模型>.html（每個模型一份）
"""
from __future__ import annotations

import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles_v2 import PROFILES_V2  # noqa: E402
from data import loader  # noqa: E402
from experiment import config_v2 as C  # noqa: E402

NAME = {"claude-opus-5-5": "Claude Opus 5.5", "gpt-6.2-sol": "GPT-6.2 Sol"}
FILE = {"claude-opus-5-5": "Claude-Opus-5.5", "gpt-6.2-sol": "GPT-6.2-Sol"}
GLABEL = {"memory": ("有記憶", "有記憶"), "nomemory": ("無記憶", "無記憶")}
CRASH = ("2024-08-02", "2024-08-05", "2024-08-06")
ACT_ZH = {"BUY": "買進", "SELL": "賣出"}


def result_text(r):
    s = r["settlement"]
    o = r["output"]
    if not r["is_trading"]:
        return ""
    if s is None:
        return "指令未結案"
    if s["executed"]:
        return f"{s['exec_date']} 開盤以 {s['executed_price']} 元{ACT_ZH[o['action']]} {o['quantity']:,} 股，成交後持有 {list(s['holdings_after'].values())[0]:,} 股"
    if s["rejected"]:
        return f"未成交：{s['reject_reason']}"
    return ""


def pct(x):
    return f"{x:.0%}"


def build(run: Path, model: str, prefix: str):
    man = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    days = man["days"]
    tdays = set(loader.trading_days())
    trading = [d in tdays for d in days]
    R = man["rounds"]
    groups, allrecs = [], []
    for g in man["groups"]:
        agents = []
        for aid in man["agents"]:
            p = PROFILES_V2[aid]
            seqs = []
            for rnd in range(1, R + 1):
                f = run / model / g / f"round_{rnd:02d}" / f"{aid}.jsonl"
                seqs.append([json.loads(l) for l in f.open(encoding="utf-8")])
            recs = [r for s in seqs for r in s]
            allrecs += recs
            buy = [sum(s[i]["output"]["action"] == "BUY" for s in seqs) for i in range(len(days))]
            sell = [sum(s[i]["output"]["action"] == "SELL" for s in seqs) for i in range(len(days))]
            tot = [[s[i]["input"]["account"]["total"] for i in range(len(days))] for s in seqs]
            base = tot[0][0]
            idx = [[v / base * 100 for v in row] for row in tot]
            price0 = seqs[0][0]["input"]["account"]["price"]
            bh = [(p["initial_cash"] + p["initial_shares"] * seqs[0][i]["input"]["account"]["price"]) /
                  (p["initial_cash"] + p["initial_shares"] * price0) * 100 for i in range(len(days))]
            conf = []
            for i in range(len(days)):
                cs = [s[i]["output"]["confidence"] for s in seqs if s[i]["output"]["confidence"] is not None]
                conf.append(round(st.median(cs), 1) if cs and trading[i] else None)
            log = []
            for s in seqs:
                rows = []
                for i, r in enumerate(s):
                    a = r["input"]["account"]
                    rows.append([i, r["is_trading"], a["price"], a["price_date"], a["shares"], a["avg_cost"], a["unrealized_pct"],
                                 a["total"], r["output"]["action"], r["output"]["quantity"], r["output"]["confidence"],
                                 r["output"]["monologue"], r["output"]["summary"], r["output"]["reason"], result_text(r),
                                 r["parse"]["monologue_chars"], r["parse"]["summary_chars"], r["input"]["pending_order"]])
                log.append(rows)
            tr = [r for r in recs if r["is_trading"]]
            crash_rounds = len({r["round"] for r in tr if r["date"] in CRASH and r["output"]["action"] == "SELL"})
            pi, po = C.PRICE_PER_MTOK[model]
            usd = sum((r["meta"]["input_tokens"] * pi + r["meta"]["output_tokens"] * po) / 1e6 for r in recs)
            m = {
                "n_trade": f"{len(tr)}", "buy": sum(r["output"]["action"] == "BUY" for r in tr),
                "sell": sum(r["output"]["action"] == "SELL" for r in tr), "hold": sum(r["output"]["action"] == "HOLD" for r in tr),
                "crash": f"{crash_rounds}/{R}",
                "ret": f"{st.median(row[-1] for row in idx) - 100:+.2f}%".replace("-", "−"),
                "bh": f"{bh[-1] - 100:+.2f}%".replace("-", "−"),
                "conf": f"{st.mean(r['output']['confidence'] for r in tr if r['output']['confidence'] is not None):.1f}" if tr else "—",
                "conf_crash": f"{st.median([r['output']['confidence'] for r in tr if r['date'] in CRASH and r['output']['confidence'] is not None] or [0]):.0f}",
                "parse": f"{sum(r['parse']['parse_ok'] for r in recs)}/{len(recs)}",
                "mono_ok": pct(sum(r["parse"]["monologue_in_range"] for r in recs) / len(recs)),
                "mono_avg": f"{st.mean(r['parse']['monologue_chars'] for r in recs):.0f}",
                "sum_ok": pct(sum(r["parse"]["summary_in_range"] for r in recs) / len(recs)),
                "sum_avg": f"{st.mean(r['parse']['summary_chars'] for r in recs):.0f}",
                "hol_mono": f"{st.mean(r['parse']['monologue_chars'] for r in recs if not r['is_trading']):.0f}",
                "tok_in": f"{st.mean(r['meta']['input_tokens'] for r in recs):,.0f}",
                "tok_out": f"{st.mean(r['meta']['output_tokens'] for r in recs):,.0f}",
                "usd": f"US${usd:.2f}",
            }
            agents.append({"buy": buy, "sell": sell, "val_med": [round(st.median(c), 2) for c in zip(*idx)],
                           "val_lo": [round(min(c), 2) for c in zip(*idx)], "val_hi": [round(max(c), 2) for c in zip(*idx)],
                           "bh": [round(v, 2) for v in bh], "conf": conf, "log": log, "m": m,
                           "mono_len": [[r["parse"]["monologue_chars"] for r in s] for s in seqs],
                           "sum_len": [[r["parse"]["summary_chars"] for r in s] for s in seqs]})
        groups.append({"key": g, "label": GLABEL[g][0], "short": GLABEL[g][1], "agents": agents})

    pi, po = C.PRICE_PER_MTOK[model]
    usd = sum((r["meta"]["input_tokens"] * pi + r["meta"]["output_tokens"] * po) / 1e6 for r in allrecs)
    G = {g["key"]: g for g in groups}
    def tot(gk, key):
        return sum(int(a["m"][key]) for a in G[gk]["agents"])
    def crash_tot(gk):
        return sum(int(a["m"]["crash"].split("/")[0]) for a in G[gk]["agents"])
    mono_ok = sum(r["parse"]["monologue_in_range"] for r in allrecs) / len(allrecs)
    sum_ok = sum(r["parse"]["summary_in_range"] for r in allrecs) / len(allrecs)
    parse_ok = sum(r["parse"]["parse_ok"] for r in allrecs)
    n_trade = trading.count(True)
    stage = "v2 少量測試" if len(days) < 60 else f"v2 {n_trade} 個交易日先導"
    settle = loader.next_trading_day(max(d for d, t in zip(days, trading) if t))
    settle_md = f"{int(settle[5:7])}/{int(settle[8:10])}" if settle else "（無）"
    findings = [
        ("規模與費用", f"{len(allrecs):,} 次呼叫（3 人物 × 2 組 × {R} 回合 × {len(days)} 天，其中休市日 {trading.count(False)} 天），解析成功 <strong>{parse_ok}/{len(allrecs)}</strong>，實際費用 <strong>US${usd:.2f}</strong>。"),
        ("交易反應", "；".join(f"{G[g]['label']}：買進 {tot(g, 'buy')}、賣出 {tot(g, 'sell')}、持有 {tot(g, 'hold')}，崩盤期間有賣出的回合 {crash_tot(g)}/{R * 3}" for g in G) + "。"),
        ("字數規格", f"內心獨白落在 {C.MONOLOGUE_CHARS[0]}–{C.MONOLOGUE_CHARS[1]} 字的比例 <strong>{mono_ok:.0%}</strong>，心理摘要落在 {C.SUMMARY_CHARS[0]}–{C.SUMMARY_CHARS[1]} 字的比例 <strong>{sum_ok:.0%}</strong>（不符者不重跑，列為資料品質統計）。"),
        ("解讀", f"這是{stage}（每組 {R} 回合），先看輸出品質、人物一致性與行為方向；回合數少，組間差異還不足以下統計結論。"),
    ]
    personas = [{"name": PROFILES_V2[a]["name"], "stock": f"{PROFILES_V2[a]['stock_name']} {PROFILES_V2[a]['stock']}",
                 "text": PROFILES_V2[a]["profile_text"], "cash": PROFILES_V2[a]["initial_cash"],
                 "shares": PROFILES_V2[a]["initial_shares"], "cost": PROFILES_V2[a]["initial_cost"]} for a in man["agents"]]
    cfg = man["model_config"][model]
    text = {
        "kicker": f"永豐銀行前瞻金融研究競賽　{stage}：每日心態紀錄＋有／無記憶｜{NAME[model]}",
        "title": f"{NAME[model]}：三位青壯年投資人的每日心態與決策",
        "lede": f"讓 {NAME[model]} 扮演三位青壯年台灣投資人，從 {days[0]} 到 {days[-1]} 的每一個日曆日（含週末與颱風休市）讀當天事件卡與帳戶，寫下內心獨白與心理摘要；交易日另做買賣決策。有記憶組會看到前 10 天的事件卡、交易與自己的心理摘要，無記憶組只看今天。",
        "meta": [("期間", f"{days[0]}–{days[-1]}"), ("日曆日", f"{len(days)}"), ("交易日", f"{trading.count(True)}"),
                 ("休市日", f"{trading.count(False)}"), ("組別", "有記憶／無記憶"), ("回合", f"每組 {R}"),
                 ("推理", cfg["effort"]), ("費用", f"US${usd:.2f}")],
        "findings": findings,
        "design": [
            f"<strong>模型</strong>：{NAME[model]}（<code>{model}</code>），推理強度 {cfg['effort']}，每次輸出上限 {cfg['max_tokens']:,} token（含推理）。",
            "<strong>事件卡</strong>：<code>data/events_daily/</code>，每天只含當天台北 00:00–24:00 發布的新聞，休市日也提供、下一交易日不重複；新聞原標題＋改寫摘要＋正負面與強度。",
            "<strong>帳戶</strong>：現金、持股、平均成本、最新收盤價與日期、持股市值、未實現損益（相對平均成本）、帳戶總值、待成交指令。休市日沿用前一交易日收盤價。",
            f"<strong>記憶</strong>：有記憶組回帶前 {C.MEMORY_DAYS} 個日曆日（不含今天）的事件卡、交易紀錄與心理摘要；無記憶組仍保存輸出但不回帶。",
            f"<strong>輸出</strong>：內心獨白 {C.MONOLOGUE_CHARS[0]}–{C.MONOLOGUE_CHARS[1]} 字、心理摘要 {C.SUMMARY_CHARS[0]}–{C.SUMMARY_CHARS[1]} 字；交易日另輸出 ACTION / QUANTITY / TARGET_HOLD / CONFIDENCE / REASON。",
            f"<strong>交易</strong>：收盤後決策、下一交易日開盤成交；休市日不下單、既有指令維持；手續費 0.1425%（最低 20 元）、證交稅股票 0.3%／ETF 0.1%；最後一天的指令於 {settle_md} 開盤處理。",
        ],
        "limits": [
            f"每組只有 {R} 回合，回合間變異還無法估計，結果先看方向，不下統計結論。",
            "林怡君、黃淑美的人物稿新增事實（帳外備用金、固定支出、資金用途與期限）為草稿，待研究團隊確認。",
            "「虛構」的判定標準尚待定義：模型偶爾補充小細節（例如「忙完孩子的事才看手機」），或引用自己先前在摘要中定下的原則。",
            "模型訓練資料可能含 2024 年真實走勢；prompt 已要求只用當天以前的資訊，但無法完全排除後見之明。",
            "兩個模型等級不同（Opus 5.5 為高階、GPT-6.2 Sol 為中階），比較時需說明。",
        ],
        "footer": [f"原始紀錄：<code>{run.relative_to(ROOT).as_posix()}/{model}/</code>（每筆含完整 prompt 與模型原始輸出）",
                   "本頁產生程式：<code>analysis/build_v2_report.py</code>",
                   "資料：NewsTrends 新聞快照（限計畫內部使用，請勿公開轉傳）、臺灣證券交易所股價與除息資料"],
    }
    rows = [["交易行為", None], ["交易日決策數", "n_trade"], ["買進", "buy"], ["賣出", "sell"], ["持有", "hold"],
            ["崩盤期間有賣出的回合", "crash"], ["績效與信心", None], ["期末帳戶總值變化（中位數）", "ret"],
            ["買進持有變化", "bh"], ["平均信心（交易日）", "conf"], ["崩盤期間信心中位數", "conf_crash"],
            ["輸出品質", None], ["解析成功", "parse"], ["獨白在 200–300 字", "mono_ok"], ["獨白平均字數", "mono_avg"],
            ["休市日獨白平均字數", "hol_mono"], ["摘要在 100–150 字", "sum_ok"], ["摘要平均字數", "sum_avg"],
            ["成本", None], ["平均輸入 token", "tok_in"], ["平均輸出 token（含推理）", "tok_out"], ["費用", "usd"]]
    data = {"days": days, "trading": trading, "rounds": R, "personas": personas, "groups": groups, "text": text,
            "mono": list(C.MONOLOGUE_CHARS), "summ": list(C.SUMMARY_CHARS), "metric_rows": rows}
    tpl = (ROOT / "analysis" / "templates" / "v2_report_template.html").read_text(encoding="utf-8")
    page = tpl.replace("__TITLE__", f"{stage}｜{NAME[model]}").replace(
        "__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    out = ROOT / f"{prefix}_{FILE[model]}.html"
    out.write_text(page, encoding="utf-8")
    print(out.name, f"{out.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run = Path(sys.argv[1]).resolve()
    prefix = sys.argv[sys.argv.index("--prefix") + 1] if "--prefix" in sys.argv else "v2少量測試"
    man = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    for m in man["models"]:
        build(run, m, prefix)
