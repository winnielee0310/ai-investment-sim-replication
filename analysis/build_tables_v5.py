"""實驗 5 結構化資料表（依 1203 研究進度 P20–P24）。

  ① 人物表 tables/persona_table.csv（25 列）：第七節交付欄位直接讀取；其餘由 Claude 從人物稿提取，每欄附原文證據，狀態「待人工複核」
  ② 每日表 tables/daily_table.csv（2,250 列）：程式由原始紀錄計算，分「決策前／當天決定／之後執行」；接上 T2 看法與買賣理由標註

  python analysis/build_tables_v5.py persona <結果資料夾>
  python analysis/build_tables_v5.py daily   <結果資料夾>
"""
from __future__ import annotations

import csv
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiment import run_v5 as V  # noqa: E402

MODEL = "claude-opus-5-5"
SIM_MODEL = "claude-opus-5-5"
RULES_VERSION = "persona-extract-v1-20261203"
HORIZON = {"A": "短期", "B": "短期", "C": "長期", "D": "長期", "E": "短期"}

FIELDS = {
    "family": ("string", "婚姻、同住者、子女與照顧負擔（照原文簡述）"),
    "monthly_income": ("number", "每月實領收入或年金等固定收入（元；退休者填年金等收入）"),
    "monthly_expense": ("number", "每月固定與日常支出合計（元）"),
    "expense_scope": ("string", "支出是個人負擔或全家支出（照原文）"),
    "monthly_saving": ("number", "每月可再存的金額（元）"),
    "reserve_outside": ("number", "投資帳戶外的備用金或存款（元）"),
    "new_funds_allowed": ("boolean", "投資帳戶之後是否會再轉入新資金（除配息外）"),
    "goal_purpose": ("string", "這個投資帳戶的資金用途（照原文）"),
    "goal_amount": ("number", "用途所需的目標金額（元）；原文未寫金額填 null"),
    "goal_years": ("number", "距離要用錢的年數；原文寫「X 年內」填 X，「X 年以上」或「X 年後」也填 X"),
    "risk_level": ("string", "原文寫的風險承受程度（照原文用詞）"),
    "experience_years": ("number", "投資年資（年）"),
    "info_sources": ("string", "資訊來源與看盤時間（照原文簡述）"),
    "style": ("string", "【投資風格】段落內容（照原文）"),
}

SYSTEM = """你是研究助理，負責從人物稿中「提取」資料，不推論、不補猜。
對每個欄位：value 填原文明載的值（數字用元或年的阿拉伯數字，例如 3.3 萬元填 33000）；原文沒有寫就填 null。
evidence 逐字摘錄支持該值的原文（60 字以內）；value 為 null 時 evidence 填空字串。"""


def schema():
    props = {}
    for k, (t, _) in FIELDS.items():
        props[k] = {"type": "object", "additionalProperties": False, "required": ["value", "evidence"],
                    "properties": {"value": {"type": [t, "null"]}, "evidence": {"type": "string"}}}
    return {"type": "object", "properties": props, "required": list(FIELDS), "additionalProperties": False}


def extract_one(client, p):
    guide = "\n".join(f"- {k}：{d}" for k, (_, d) in FIELDS.items())
    msg = client.messages.create(
        model=MODEL, max_tokens=8000, system=SYSTEM,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema()}},
        messages=[{"role": "user", "content": f"欄位：\n{guide}\n\n<人物稿>\n{p['profile_text']}\n</人物稿>"}])
    return json.loads(next(b.text for b in msg.content if b.type == "text")), msg.usage


def persona(run: Path):
    import anthropic
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    client = anthropic.Anthropic(max_retries=5)
    P = V.load_personas()
    ids = list(P)
    with ThreadPoolExecutor(8) as pool:
        outs = list(pool.map(lambda i: extract_one(client, P[i]), ids))
    usd = sum(u.input_tokens * 4 + u.output_tokens * 20 for _, u in outs) / 1e6
    out_dir = ROOT / "tables"
    out_dir.mkdir(exist_ok=True)
    # 第七節直接讀取的欄位
    meta = {}
    for f in sorted(V.PERSONA_DIR.glob("0*.md")):
        for sec in f.read_text(encoding="utf-8").split("\n## ")[1:]:
            g = lambda k: re.search(r"\| " + re.escape(k) + r" \| (.*?) \|\n", sec).group(1).strip()  # noqa: E731
            meta[g("id（英文）")] = {"age": int(g("年齡")), "occupation_city": g("職業／城市"), "deadline_text": g("資金期限")}
    cols = ["agent_id", "name", "group", "cell", "horizon_design", "cost_ratio", "stock", "initial_cash", "holding_value",
            "age", "gender", "occupation_city", "deadline_text"] + [c for k in FIELDS for c in (k, k + "_evidence")] + \
           ["source_file", "rules_version", "review_status"]
    with (out_dir / "persona_table.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, cols)
        w.writeheader()
        for pid, (ex, _) in zip(ids, outs):
            p = P[pid]
            row = {"agent_id": pid, "name": p["name"], "group": p["group"], "cell": p["cell"],
                   "horizon_design": HORIZON[p["cell"]], "cost_ratio": p["cost_ratio"],
                   "stock": f"{p['stock']} {p['stock_name']}", "initial_cash": p["initial_cash"],
                   "holding_value": p["holding_value"], **meta[pid], "gender": "未明載",
                   "source_file": f"人物設定/人物設定/{p['group']}", "rules_version": RULES_VERSION,
                   "review_status": "待人工複核"}
            for k in FIELDS:
                row[k], row[k + "_evidence"] = ex[k]["value"], ex[k]["evidence"]
            w.writerow(row)
    (out_dir / "persona_table.json").write_text(json.dumps(
        {pid: ex for pid, (ex, _) in zip(ids, outs)}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"人物表 25 列 → tables/persona_table.csv（提取費用約 US${usd:.2f}）")


def daily(run: Path):
    P = V.load_personas()
    per = {r["agent_id"]: r for r in csv.DictReader((ROOT / "tables" / "persona_table.csv").open(encoding="utf-8-sig"))}
    t2 = {}
    for name in ("t2_labels_v2.jsonl",):
        f = run / name
        if f.exists():
            t2 = {(r["market"], r["agent_id"], r["date"]): r for r in map(json.loads, f.open(encoding="utf-8"))}
    rs = {}
    f = run / "reasons_labels.jsonl"
    if f.exists():
        from analysis.label_reasons_v5 import apply_review  # 有人工核對表時，用核對後的理由標籤
        rows = [r for r in map(json.loads, f.open(encoding="utf-8")) if "error" not in r]
        rows, _ = apply_review(run, rows)
        rs = {(r["market"], r["agent_id"], r["date"]): r for r in rows}
    cols = ["market", "agent_id", "name", "group", "cell", "horizon_design", "date", "is_trading", "price_date", "price",
            "cash", "shares", "avg_cost", "total", "unrealized_pct", "cash_ratio", "goal_amount", "goal_gap", "goal_reached",
            "pending_order", "dividend_today",
            "action", "quantity", "target_hold", "confidence", "reason",
            "order_executed", "exec_date", "exec_price", "exec_shares_after", "order_rejected", "reject_reason",
            "t2_label", "t2_horizon", "t2_evidence", "reason_primary", "reason_cost_reference",
            "monologue_chars", "summary_chars"]
    n = 0
    with (ROOT / "tables" / "daily_table.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, cols)
        w.writeheader()
        for mk in ("bear", "bull"):
            for f in sorted((run / SIM_MODEL / mk).glob("*.jsonl")):
                for r in map(json.loads, f.open(encoding="utf-8")):
                    a, o, s = r["input"]["account"], r["output"], r["settlement"]
                    pid = r["agent_id"]
                    goal = per[pid]["goal_amount"]
                    goal = float(goal) if goal not in ("", "None") else None
                    k = (mk, pid, r["date"])
                    traded = r["is_trading"] and o["action"] in ("BUY", "SELL")
                    w.writerow({
                        "market": mk, "agent_id": pid, "name": P[pid]["name"], "group": P[pid]["group"],
                        "cell": P[pid]["cell"], "horizon_design": HORIZON[P[pid]["cell"]], "date": r["date"],
                        "is_trading": r["is_trading"], "price_date": a["price_date"], "price": a["price"],
                        "cash": a["cash"], "shares": a["shares"], "avg_cost": a["avg_cost"], "total": a["total"],
                        "unrealized_pct": a["unrealized_pct"], "cash_ratio": round(a["cash"] / a["total"], 4),
                        "goal_amount": goal, "goal_gap": round(a["total"] - goal) if goal else None,
                        "goal_reached": (a["total"] >= goal) if goal else None,
                        "pending_order": r["input"]["pending_order"], "dividend_today": r["input"]["dividend_today"],
                        # 休市日沒有交易指令，不記為 HOLD（P23）
                        "action": o["action"] if r["is_trading"] else "", "quantity": o["quantity"] if r["is_trading"] else "",
                        "target_hold": o["target_hold"] if r["is_trading"] else "",
                        "confidence": o["confidence"] if r["is_trading"] else "", "reason": o["reason"] if r["is_trading"] else "",
                        "order_executed": s["executed"] if traded and s else "", "exec_date": s["exec_date"] if traded and s else "",
                        "exec_price": s["executed_price"] if traded and s else "",
                        "exec_shares_after": (list(s["holdings_after"].values()) or [0])[0] if traded and s and s["executed"] else "",
                        "order_rejected": s["rejected"] if traded and s else "",
                        "reject_reason": s["reject_reason"] if traded and s else "",
                        "t2_label": t2.get(k, {}).get("label", ""), "t2_horizon": t2.get(k, {}).get("horizon", ""),
                        "t2_evidence": t2.get(k, {}).get("evidence", ""),
                        "reason_primary": rs.get(k, {}).get("primary", ""),
                        "reason_cost_reference": rs.get(k, {}).get("cost_reference", ""),
                        "monologue_chars": r["parse"]["monologue_chars"], "summary_chars": r["parse"]["summary_chars"]})
                    n += 1
    print(f"每日表 {n} 列 → tables/daily_table.csv（T2 標註 {'有' if t2 else '無'}、理由標註 {'有' if rs else '無'}）")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd, run = sys.argv[1], Path(sys.argv[2]).resolve()
    {"persona": lambda: persona(run), "daily": lambda: daily(run)}[cmd]()
