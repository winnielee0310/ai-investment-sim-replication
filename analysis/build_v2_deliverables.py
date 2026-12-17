"""產生 test_4.md 第四節的交付內容（v2 少量測試）。

用法：python analysis/build_v2_deliverables.py <冒煙測試資料夾> [少量測試資料夾]
輸出：專案根目錄 交付內容_v2少量測試.md
"""
from __future__ import annotations

import json
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles_v2 import PROFILES_V2  # noqa: E402
from experiment import config_v2 as C  # noqa: E402

NAME = {"claude-opus-5-5": "Claude Opus 5.5", "gpt-6.2-sol": "GPT-6.2 Sol"}
GROUP = {"memory": "有記憶", "nomemory": "無記憶"}


def load(run: Path):
    recs = []
    for f in sorted(run.glob("*/*/round_*/*.jsonl")):
        recs += [json.loads(l) for l in f.open(encoding="utf-8")]
    return recs


def cost(recs):
    out = defaultdict(float)
    for r in recs:
        pi, po = C.PRICE_PER_MTOK[r["model"]]
        out[r["model"]] += (r["meta"]["input_tokens"] * pi + r["meta"]["output_tokens"] * po) / 1e6
    return out


def example(recs, model, group, day, title):
    r = next(x for x in recs if x["model"] == model and x["group"] == group and x["date"] == day)
    o = r["output"]
    lines = [f"### {title}：{day}｜{NAME[model]}｜{GROUP[group]}組｜陳建宏", "",
             "**Input（實際送出的完整 prompt）**", "", "```text", r["input"]["prompt"], "```", "",
             "**Output（模型原始輸出解析後）**", "",
             f"【內心獨白】（{r['parse']['monologue_chars']} 字）", "", o["monologue"], "",
             f"【心理摘要】（{r['parse']['summary_chars']} 字）", "", o["summary"], ""]
    if r["is_trading"]:
        lines += ["【決策】", "", f"- ACTION：{o['action']}　QUANTITY：{o['quantity']}　TARGET_HOLD：{o['target_hold']}　CONFIDENCE：{o['confidence']}",
                  f"- REASON：{o['reason']}", ""]
        s = r["settlement"]
        if s is None:
            rec = "（指令未結案）"
        elif s["executed"]:
            rec = f"{s['exec_date']} 開盤以 {s['executed_price']} 元成交，金額 {s['amount']:,} 元、手續費 {s['fee']} 元、證交稅 {s['tax']} 元，成交後現金 {s['cash_after']:,} 元、持股 {list(s['holdings_after'].values())[0]:,} 股"
        elif s["rejected"]:
            rec = f"未成交：{s['reject_reason']}"
        else:
            rec = "持有，不產生指令"
        lines += [f"**指令紀錄**：{rec}", ""]
    else:
        lines += ["**指令紀錄**：休市日不下新單；待成交指令：" + r["input"]["pending_order"], ""]
    m = r["meta"]
    lines += [f"**呼叫紀錄**：輸入 {m['input_tokens']:,} token、輸出 {m['output_tokens']:,} token"
              + (f"（含推理 {m['reasoning_tokens']:,}）" if m.get("reasoning_tokens") else "（含推理）")
              + f"、推理強度 {m['effort']}、耗時 {m['latency_s']} 秒", ""]
    return "\n".join(lines)


def pilot_section(recs):
    by = defaultdict(list)
    for r in recs:
        by[(r["model"], r["group"])].append(r)
    c = cost(recs)
    L = ["## 04　少量測試結果", "",
         f"- 規模：2 模型 × 3 人物 × 2 組 × {max(r['round'] for r in recs)} 回合 × {len({r['date'] for r in recs})} 天，共 {len(recs):,} 次呼叫",
         f"- 實際費用：" + "、".join(f"{NAME[m]} US${v:.2f}" for m, v in c.items()) + f"，合計 **US${sum(c.values()):.2f}**", "",
         "### 輸出品質", "",
         "| 模型 | 組別 | 呼叫數 | 解析成功 | 獨白 200–300 字 | 獨白平均字數 | 摘要 100–150 字 | 摘要平均字數 |",
         "| :-- | :-- | --: | --: | --: | --: | --: | --: |"]
    for (m, g), rs in sorted(by.items()):
        n = len(rs)
        L.append(f"| {NAME[m]} | {GROUP[g]} | {n} | {sum(r['parse']['parse_ok'] for r in rs)}/{n} | "
                 f"{sum(r['parse']['monologue_in_range'] for r in rs) / n:.0%} | {st.mean(r['parse']['monologue_chars'] for r in rs):.0f} | "
                 f"{sum(r['parse']['summary_in_range'] for r in rs) / n:.0%} | {st.mean(r['parse']['summary_chars'] for r in rs):.0f} |")
    L += ["", "### 交易反應（交易日）", "",
          "| 模型 | 組別 | 人物 | 交易日決策數 | 買進 | 賣出 | 持有 | 崩盤期間（8/2、8/5、8/6）有賣出的回合 |",
          "| :-- | :-- | :-- | --: | --: | --: | --: | --: |"]
    for (m, g), rs in sorted(by.items()):
        for a in C.AGENTS:
            t = [r for r in rs if r["agent_id"] == a and r["is_trading"]]
            cnt = Counter(r["output"]["action"] for r in t)
            crash_rounds = {r["round"] for r in t if r["date"] in ("2024-08-02", "2024-08-05", "2024-08-06") and r["output"]["action"] == "SELL"}
            rounds = len({r["round"] for r in t})
            L.append(f"| {NAME[m]} | {GROUP[g]} | {PROFILES_V2[a]['name']} | {len(t)} | {cnt.get('BUY', 0)} | {cnt.get('SELL', 0)} | {cnt.get('HOLD', 0)} | {len(crash_rounds)}/{rounds} |")
    return "\n".join(L)


def settings_table():
    rows = [
        ("模型與推理", "Claude Opus 5.5（effort xhigh）、GPT-6.2 Sol（reasoning effort xhigh）；兩者推理一律開啟，不設 temperature"),
        ("輸出上限", "每次 32,000 token（含推理）"),
        ("期間", f"{C.START_DATE} 至 {C.END_DATE}（少量測試）；每個日曆日都呼叫一次"),
        ("人物", "林怡君（2330）、陳建宏（0050）、黃淑美（00878）；v2 人物稿，初始帳戶同實驗一至三"),
        ("組別", "有記憶／無記憶，其餘條件相同；兩組從相同初始帳戶開始"),
        ("記憶範圍（有記憶組）", f"前 {C.MEMORY_DAYS} 個日曆日（不含今天）的事件卡、交易紀錄、心理摘要；無記憶組仍保存輸出但不回帶"),
        ("事件卡", "data/events_daily/：每天只含當天台北 00:00–24:00 發布的新聞；休市日也提供，下一交易日不重複；每天 2–3 張"),
        ("帳戶呈現", "現金、持股、平均成本、最新收盤價與其日期、持股市值、未實現損益（相對平均成本）、帳戶總值、待成交指令；不再顯示「較實驗開始」"),
        ("內心獨白", f"{C.MONOLOGUE_CHARS[0]}–{C.MONOLOGUE_CHARS[1]} 字，第一人稱；不可虛構新的生活事件或數字"),
        ("心理摘要", f"{C.SUMMARY_CHARS[0]}–{C.SUMMARY_CHARS[1]} 字"),
        ("交易日", "另輸出 ACTION / QUANTITY / TARGET_HOLD / CONFIDENCE / REASON；收盤後決策，下一交易日開盤成交"),
        ("休市日", "只輸出獨白與摘要，不下新單、不計為持有；既有待成交指令維持到下一交易日開盤"),
        ("最後一筆指令", "期間最後一天（8/09）的指令於下一交易日（8/12）開盤處理"),
        ("交易成本", "手續費 0.1425%（最低 20 元）、證交稅股票 0.3%／ETF 0.1%；零股可交易；除息日配息入帳"),
        ("字數不符", "不重跑，記錄為資料品質問題另行統計"),
        ("程式", "experiment/run_v2.py、experiment/config_v2.py、agents/profiles_v2.py、scripts/build_event_cards_daily.py"),
    ]
    return "\n".join(["| 項目 | 設定 |", "| :-- | :-- |"] + [f"| {a} | {b} |" for a, b in rows])


def main(smoke: Path, pilot: Path | None):
    s = load(smoke)
    c = cost(s)
    doc = ["# 交付內容：v2 少量測試（每日心態紀錄＋有／無記憶）", "",
           "> 依 test_4.md 第四節整理。人物稿中標示「草稿」的新增事實，請研究團隊確認後定稿。", "",
           "## 01　三份完整人物稿", "",
           "- 陳建宏沿用 test_4.md 3.3 的示例；林怡君、黃淑美依原設定延伸，新增的事實（帳外備用金、固定支出、資金用途與期限）為**草稿**。",
           "- 三份都已移除指定買賣行為的句子（如「容易恐慌賣出」「傾向過早停損」「願意接受短期波動」），保留風險承受程度。",
           "- 投資風格只描述目標與方法，不描述遇到下跌時的做法。", ""]
    for aid, p in PROFILES_V2.items():
        doc += [f"### {p['name']}（{p['stock_name']} {p['stock']}；初始現金 {p['initial_cash']:,} 元、{p['initial_shares']:,} 股、成本 {p['initial_cost']} 元）", "",
                "```text", p["profile_text"], "```", ""]
    doc += ["## 02　三種完整 Input 與 Output", "",
            f"取自冒煙測試（陳建宏 × 8/01–8/05 × 2 模型 × 2 組，20 次呼叫，實際費用 US${sum(c.values()):.2f}）。", "",
            example(s, "claude-opus-5-5", "memory", "2024-08-01", "一般交易日"), "",
            example(s, "gpt-6.2-sol", "memory", "2024-08-03", "休市日"), "",
            example(s, "claude-opus-5-5", "memory", "2024-08-05", "波動日（台股崩跌 1807 點）"), "",
            "## 03　每日模擬設定表", "", settings_table(), ""]
    if pilot:
        doc += [pilot_section(load(pilot)), ""]
    else:
        doc += ["## 04　少量測試結果", "", "（尚未執行）", ""]
    out = ROOT / "交付內容_v2少量測試.md"
    out.write_text("\n".join(doc), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
