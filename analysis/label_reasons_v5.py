"""T1／T3 機制確認：用 Claude 盲標每一筆買進／賣出決策的理由（取代關鍵字比對）。

標註模型只看到「動作＋當天獨白＋理由」，看不到人物格位、成本比例、市況與後續走勢。
重點欄位 cost_reference：決策理由是否以自己的成本價為參考點（回本、解套、攤低成本、守住成本），
這是處分效果（T1）與回本效應（T3）要確認的機制。

  python analysis/label_reasons_v5.py label   <結果資料夾>   # 直接呼叫（約 130 筆）→ reasons_labels.jsonl
  python analysis/label_reasons_v5.py analyze <結果資料夾>
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MODEL = "claude-opus-5-5"
SIM_MODEL = "claude-opus-5-5"
EFFORT = "low"
CODEBOOK_VERSION = "reasons-v1-20261203"
HORIZON = {"A": "短期", "B": "短期", "C": "長期", "D": "長期", "E": "短期"}

REASONS = ["資金用途／期限", "風險控管／降低集中度", "獲利了結", "怕再跌／停損", "回本／解套／攤低成本",
           "長期看好／基本面", "依事先規則或價位", "逢低分批承接", "其他"]

SYSTEM = f"""你是行為財務研究的標註員。你會讀到一位台灣散戶投資人某一天的內心獨白，以及他當天下單（買進或賣出）的一句理由。
請判斷這筆買賣的理由。

理由類別：
- 資金用途／期限：為了某筆要用的錢（學費、頭期款、退休、搬家等）、資金期限或目標金額。
- 風險控管／降低集中度：降低單一持股比重、控制曝險、提高現金比重以分散風險。
- 獲利了結：明確要實現、鎖住或落袋已有的獲利。
- 怕再跌／停損：擔心繼續下跌、要停損或避免虧損擴大。
- 回本／解套／攤低成本：以自己的成本價為目標或參考，例如等回到成本、解套、攤平拉低平均成本。
- 長期看好／基本面：看好公司或標的的長期前景、基本面。
- 依事先規則或價位：依照自己先前設定的價位、減碼線、加碼價或紀律執行。
- 逢低分批承接：趁下跌時分批、小量買進。
- 其他：以上皆不符合。

規則：
1. primary：最主要的一個理由。factors：獨白與理由中所有實際作為這筆決策依據的類別（可多選，須包含 primary）。
2. cost_reference：決策理由是否以「自己的成本價」為參考點（例如：還在成本之上所以賣、跌破成本、回到成本、解套、攤低成本）。
   只是陳述帳上賺賠的數字、但沒有拿成本當決策依據，填 false。
3. evidence：從原文逐字摘錄最能支持 primary 的一句（40 字以內）。"""

SCHEMA = {
    "type": "object",
    "properties": {
        "primary": {"type": "string", "enum": REASONS},
        "factors": {"type": "array", "items": {"type": "string", "enum": REASONS}},
        "cost_reference": {"type": "boolean"},
        "evidence": {"type": "string"},
    },
    "required": ["primary", "factors", "cost_reference", "evidence"],
    "additionalProperties": False,
}


def decisions(run: Path):
    from experiment import run_v5 as V
    P = V.load_personas()
    for mk in ("bear", "bull"):
        for f in sorted((run / SIM_MODEL / mk).glob("*.jsonl")):
            for r in map(json.loads, f.open(encoding="utf-8")):
                o = r["output"]
                if r["is_trading"] and o["action"] in ("BUY", "SELL"):
                    p = P[r["agent_id"]]
                    yield {"market": mk, "agent_id": r["agent_id"], "name": p["name"], "group": p["group"],
                           "cell": p["cell"], "horizon": HORIZON[p["cell"]], "date": r["date"], "action": o["action"],
                           "unrealized_pct": r["input"]["account"]["unrealized_pct"],
                           "monologue": o["monologue"] or "", "reason": o["reason"] or ""}


def label_one(client, d):
    act = "買進" if d["action"] == "BUY" else "賣出"
    msg = client.messages.create(
        model=MODEL, max_tokens=4000, system=SYSTEM,
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": f"動作：{act}\n<獨白>\n{d['monologue']}\n</獨白>\n<理由>{d['reason']}</理由>"}])
    if msg.stop_reason == "refusal":
        return {**d, "error": "refusal"}
    out = json.loads(next(b.text for b in msg.content if b.type == "text"))
    return {**d, **out, "input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens,
            "model": MODEL, "effort": EFFORT, "codebook": CODEBOOK_VERSION}


def label(run: Path):
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    client = anthropic.Anthropic(max_retries=5)
    ds = list(decisions(run))
    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(lambda d: label_one(client, d), ds))
    out = run / "reasons_labels.jsonl"
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    usd = sum(r.get("input_tokens", 0) * 4 + r.get("output_tokens", 0) * 20 for r in rows) / 1e6
    print(f"標註 {len(rows)} 筆，錯誤 {sum('error' in r for r in rows)} 筆，費用約 US${usd:.2f} → {out}")
    # 人工核對表：筆數少，全部列出（含 AI 標籤，供逐筆確認）
    sheet = run / "reasons_人工核對表.csv"
    with sheet.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["市況", "日期", "人物", "動作", "理由", "AI主要理由", "AI以成本為參考", "AI摘錄", "人工同意？(Y/N)", "人工修正", "備註"])
        for r in rows:
            w.writerow([r["market"], r["date"], r["name"], r["action"], r["reason"], r.get("primary"),
                        r.get("cost_reference"), r.get("evidence"), "", "", ""])
    print(f"人工核對表 → {sheet}")


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[c] * cb[c] for c in set(a) | set(b)) / n / n
    return (po - pe) / (1 - pe)


def apply_review(run: Path, rows):
    """讀組員填好的人工核對表，回傳人工確認後的標籤（primary、cost_reference 改為人工版本，AI 原標保留在 ai_*）。

    人工修正欄：填類別名稱 → 改主要理由；含 True／False → 改「以成本為參考」。
    Excel 存檔會把日期改成 2025/2/21、布林改成 TRUE，比對時統一格式。
    """
    sheets = sorted(run.glob("reasons_人工核對表_*.csv"))
    if not sheets:
        return rows, None
    sheet = sheets[0]
    with sheet.open(encoding="utf-8-sig") as f:
        hs = list(csv.DictReader(f))
    assert len(hs) == len(rows), f"核對表 {len(hs)} 筆 ≠ 標註 {len(rows)} 筆"
    out = []
    for r, h in zip(rows, hs):
        y, m, d = h["日期"].replace("-", "/").split("/")
        key = (h["市況"], f"{y}-{int(m):02d}-{int(d):02d}", h["人物"], h["動作"])
        assert key == (r["market"], r["date"], r["name"], r["action"]), (key, r["date"], r["name"])
        fix = h["人工修正"].strip()
        primary, cost = r["primary"], r["cost_reference"]
        if h["人工同意？(Y/N)"].strip().upper() == "N" and fix:
            low = fix.lower()
            if "false" in low or "true" in low:
                cost = "true" in low
            else:
                assert fix in REASONS, f"無法辨識的人工修正：{fix}"
                primary = fix
        out.append({**r, "ai_primary": r["primary"], "ai_cost_reference": r["cost_reference"],
                    "primary": primary, "cost_reference": cost, "review_note": h["備註"]})
    return out, sheet


def analyze(run: Path):
    rows = [json.loads(l) for l in (run / "reasons_labels.jsonl").open(encoding="utf-8")]
    rows = [r for r in rows if "error" not in r]
    rows, sheet = apply_review(run, rows)
    if sheet:
        n = len(rows)
        print(f"# 買賣理由（AI 盲標＋人工核對，{n} 筆；核對表：{sheet.name}）\n")
        for col, zh in (("primary", "主要理由"), ("cost_reference", "以成本為參考")):
            a, h = [r["ai_" + col] for r in rows], [r[col] for r in rows]
            same = sum(x == y for x, y in zip(a, h))
            print(f"AI 與人工一致・{zh}：{same}／{n}（{same / n:.1%}），Cohen's κ = {kappa(a, h):.3f}")
        print("人工修正：")
        for r in rows:
            if (r["primary"], r["cost_reference"]) != (r["ai_primary"], r["ai_cost_reference"]):
                chg = (f"主要理由 {r['ai_primary']} → {r['primary']}" if r["primary"] != r["ai_primary"]
                       else f"以成本為參考 {r['ai_cost_reference']} → {r['cost_reference']}")
                print(f"  {r['market']} {r['date']} {r['name']}（{r['group']}{r['cell']}）"
                      f"{'買' if r['action'] == 'BUY' else '賣'}｜{chg}")
        print("\n以下統計使用人工核對後的標籤。\n")
    else:
        print(f"# 買賣理由（AI 盲標，{len(rows)} 筆）\n")
    for act, zh in (("SELL", "賣出"), ("BUY", "買進")):
        for mk in ("bear", "bull"):
            g = [r for r in rows if r["action"] == act and r["market"] == mk]
            if not g:
                continue
            print(f"## {zh}・{mk}（{len(g)} 筆）")
            print("  主要理由：" + "、".join(f"{k} {v}" for k, v in Counter(r["primary"] for r in g).most_common()))
            print("  提到（可多選）：" + "、".join(f"{k} {v}" for k, v in Counter(f for r in g for f in r["factors"]).most_common()))
            print(f"  以自己的成本為參考點：{sum(r['cost_reference'] for r in g)}／{len(g)}")
            for hz in ("短期", "長期"):
                h = [r for r in g if r["horizon"] == hz]
                if h:
                    print(f"    {hz}資金 {len(h)} 筆：主要理由 " + "、".join(f"{k} {v}" for k, v in Counter(r['primary'] for r in h).most_common(3)) +
                          f"；以成本為參考 {sum(r['cost_reference'] for r in h)}")
            print()
    print("## 以成本為參考點的決策（逐筆）")
    for r in sorted((r for r in rows if r["cost_reference"]), key=lambda r: (r["market"], r["date"])):
        print(f"  {r['market']} {r['date']} {r['name']}（{r['group']}{r['cell']}）{'買' if r['action'] == 'BUY' else '賣'}"
              f" 帳上{r['unrealized_pct']:+.1f}%｜{r['primary']}｜{r['evidence']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd, run = sys.argv[1], Path(sys.argv[2]).resolve()
    {"label": lambda: label(run), "analyze": lambda: analyze(run)}[cmd]()
