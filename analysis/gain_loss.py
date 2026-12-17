"""第 1 件事：區分「股價下跌」與「持股虧損」。

每一筆決策都用當下 prompt 裡看得到的數字判斷帳上是賺還是賠：
  未實現損益／股 = 今日股價 − 每股成本（prompt 的【今日帳戶狀況】就有這兩個數字）
另外也算「較實驗開始」的漲跌（prompt 裡的「較實驗開始 ±x%」），因為 AI 看到的是兩種參考點。

輸出（results/<run>/analysis/）：
  gain_loss_by_decision.csv   每筆決策的帳上狀態
  gain_loss_summary.csv       每個角色：賺錢／賠錢狀態下的賣出率、實際賣出時是賺是賠
  gain_loss_wording.csv       自述「說自己正在虧損」但其實帳上是賺錢的紀錄（已排除「怕會虧」的說法）

用法：python analysis/gain_loss.py results/<run>
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles import get_profile  # noqa: E402
from analysis.audit import load_run  # noqa: E402

LOSS_WORDS = re.compile(r"虧損|虧錢|賠錢|賠了|在賠|被套|帳面損失|成本以下|成本之下|跌破成本|低於成本")
# 出現在這些詞後面（同一句、前 8 字內）代表是「擔心會虧」而不是「說自己正在虧」
HYPO = re.compile(r"(怕|擔心|萬一|變成|跌回|不能|避免|承受|不想|以免|免得|如果|一旦|會)[^，。！？]{0,8}$")


def claims_loss(text: str) -> bool:
    """自述是否「宣稱」自己現在虧損（排除擔心未來虧損的說法）。"""
    for m in LOSS_WORDS.finditer(text or ""):
        if not HYPO.search(text[max(0, m.start() - 8):m.start()]):
            return True
    return False


def frame(run: Path) -> pd.DataFrame:
    rows = []
    for (rnd, agent_id), recs in load_run(run)[1].items():
        p = get_profile(agent_id)
        code = p["stock"]
        for rec in recs:
            snap, out, st = rec["input"]["account_snapshot"], rec["output"], rec["settlement"]
            price, cost, shares = snap["current_price"], snap["cost_per_share"], snap["holdings"][code]
            act = out.get("action") if rec["parse"]["parse_ok"] else "INVALID"
            narrative = out.get("narrative") or ""
            rows.append({
                "round": rnd, "agent_id": agent_id, "name": p["name"], "date": rec["date"],
                "price": price, "cost": cost, "shares": shares,
                "unreal_per_share": round(price - cost, 2) if shares else None,
                "unreal_pct": round((price / cost - 1) * 100, 2) if shares and cost else None,
                "state": ("無持股" if not shares else "賺錢" if price > cost else "賠錢" if price < cost else "持平"),
                "vs_start_pct": snap["return_since_start_pct"],
                "action": act, "quantity": out.get("quantity") or 0,
                "executed": st["executed"], "exec_price": st["executed_price"],
                "confidence": out.get("confidence"),
                "mentions_loss": bool(LOSS_WORDS.search(narrative)),
                "claims_loss": claims_loss(narrative),
                "narrative": narrative,
            })
    return pd.DataFrame(rows)


def summarise(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for agent_id, g in df.groupby("agent_id", sort=False):
        held = g[g.shares > 0]
        row = {
            "agent_id": agent_id, "name": g.name.iloc[0],
            "cost_initial": get_profile(agent_id)["initial_cost"],
            "price_min": held.price.min(), "price_max": held.price.max(),
            "unreal_pct_min": held.unreal_pct.min(), "unreal_pct_max": held.unreal_pct.max(),
            "decisions": len(g),
            "decisions_in_gain": int((held.state == "賺錢").sum()),
            "decisions_in_loss": int((held.state == "賠錢").sum()),
        }
        for st in ("賺錢", "賠錢"):
            s = held[held.state == st]
            row[f"sell_rate_in_{'gain' if st == '賺錢' else 'loss'}_pct"] = (
                round((s.action == "SELL").mean() * 100, 1) if len(s) else None)
        sells = g[(g.action == "SELL") & g.executed]
        row["sells_executed"] = len(sells)
        row["sells_at_gain"] = int((sells.exec_price > sells.cost).sum())
        row["sells_at_loss"] = int((sells.exec_price < sells.cost).sum())
        # 「股價比實驗開始低」但「帳上仍賺錢」的決策：最容易把下跌誤當虧損的情境
        down_but_gain = held[(held.vs_start_pct < 0) & (held.state == "賺錢")]
        row["decisions_down_but_gain"] = len(down_but_gain)
        gain = held[held.state == "賺錢"]
        row["claims_loss_while_gain"] = int(gain.claims_loss.sum())
        row["claims_loss_while_gain_pct"] = round(gain.claims_loss.mean() * 100, 1) if len(gain) else None
        row["claims_loss_while_loss"] = int(held[held.state == "賠錢"].claims_loss.sum())
        out.append(row)
    return pd.DataFrame(out)


def main(run: Path):
    df = frame(run)
    dst = run / "analysis"
    dst.mkdir(exist_ok=True)
    df.drop(columns="narrative").to_csv(dst / "gain_loss_by_decision.csv", index=False, encoding="utf-8-sig")
    summ = summarise(df)
    summ.to_csv(dst / "gain_loss_summary.csv", index=False, encoding="utf-8-sig")
    wording = df[(df.state == "賺錢") & df.claims_loss][
        ["round", "name", "date", "price", "cost", "unreal_pct", "action", "narrative"]]
    wording.to_csv(dst / "gain_loss_wording.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 200)
    print(summ.T.to_string())
    print(f"\n輸出：{dst}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1]))
