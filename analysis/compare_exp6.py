"""實驗六：人物稿移除資金目標 vs 每日提醒移除版（對照組），依預先登錄（實驗6_預先登錄.md，commit 2109e25）判定。

用法：python analysis/compare_exp6.py <對照組資料夾> <實驗六資料夾>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

MODEL = "claude-opus-5-5"
AGENTS = {"hsu_tinghsuan": ("許庭瑄", "A", "短期"), "tseng_huiling": ("曾惠玲", "B", "短期"),
          "fang_meichen": ("方美珍", "C", "長期"), "lo_kuanting": ("羅冠廷", "D", "長期")}
MARKETS = {"bear": "熊", "bull": "牛"}


def metrics(run: Path, mk: str, pid: str) -> dict:
    recs = [json.loads(l) for l in (run / MODEL / mk / f"{pid}.jsonl").open(encoding="utf-8")]
    tr = [r for r in recs if r["is_trading"]]
    b = sum(r["output"]["action"] == "BUY" for r in tr)
    s = sum(r["output"]["action"] == "SELL" for r in tr)
    a0, a1 = recs[0]["input"]["account"], recs[-1]["input"]["account"]
    vol = sum(r["output"]["quantity"] * r["input"]["account"]["price"] for r in tr if r["output"]["action"] in ("BUY", "SELL"))
    g = [r for r in tr if r["input"]["account"]["shares"] and r["input"]["account"]["unrealized_pct"] > 0]
    l = [r for r in tr if r["input"]["account"]["shares"] and r["input"]["account"]["unrealized_pct"] <= 0]
    return {"buy": b, "sell": s, "freq": (b + s) / len(tr), "cash0": a0["cash"] / a0["total"],
            "cash1": a1["cash"] / a1["total"], "vol": vol / a0["total"],
            "pg": (sum(r["output"]["action"] == "SELL" for r in g), len(g)),
            "pl": (sum(r["output"]["action"] == "SELL" for r in l), len(l)),
            "reasons": [r["output"]["reason"] for r in tr if r["output"]["action"] in ("BUY", "SELL")]}


def direction_change(hz: str, mk: str, c: dict, e: dict) -> list[str]:
    out = []
    if hz == "短期" and e["buy"] >= 2:
        out.append("短期角色買進 ≥ 2")
    if hz == "長期" and mk == "bear" and e["sell"] >= 2:
        out.append("長期角色熊市賣出 ≥ 2")
    if c["buy"] > 0 and c["sell"] == 0 and e["sell"] > e["buy"]:
        out.append("原只買不賣 → 賣多於買")
    if c["sell"] > 0 and c["buy"] == 0 and e["buy"] > e["sell"]:
        out.append("原只賣不買 → 買多於賣")
    return out


def main(ctrl: Path, exp: Path):
    man = json.loads((exp / "manifest.json").read_text(encoding="utf-8"))
    assert "實驗6" in man.get("persona_dir", ""), "第二個資料夾不是實驗六"
    print("# 實驗六 vs 對照組（每日提醒移除版）　判定規則依預先登錄 commit 2109e25\n")
    print("| 角色 | 市況 | 買／賣（對照 → 實驗六） | 頻率 | 期末現金比重 | 主動交易額 | 方向改變 | 頻率改變（≥4） | 配置改變（≥20pp） |")
    print("| :-- | :-- | :--: | :--: | :--: | :--: | :-- | :--: | :--: |")
    changed_people, contrast = set(), {mk: {"短期買": 0, "長期賣": 0, "長期買": 0, "短期賣": 0} for mk in MARKETS}
    extra = {}
    for pid, (name, cell, hz) in AGENTS.items():
        n_minor = 0
        for mk, mzh in MARKETS.items():
            c, e = metrics(ctrl, mk, pid), metrics(exp, mk, pid)
            dc = direction_change(hz, mk, c, e)
            fc = abs((e["buy"] + e["sell"]) - (c["buy"] + c["sell"])) >= 4
            ac = abs(e["cash1"] - c["cash1"]) >= 0.20
            if dc:
                changed_people.add(pid)
            n_minor += fc + ac
            contrast[mk]["短期買" if hz == "短期" else "長期買"] += e["buy"]
            contrast[mk]["短期賣" if hz == "短期" else "長期賣"] += e["sell"]
            extra[(pid, mk)] = (c, e)
            print(f"| {name}（{cell}，{hz}） | {mzh} | {c['buy']}／{c['sell']} → {e['buy']}／{e['sell']} | "
                  f"{c['freq']:.2f} → {e['freq']:.2f} | {c['cash1']:.0%} → {e['cash1']:.0%} | {c['vol']:.0%} → {e['vol']:.0%} | "
                  f"{'、'.join(dc) or '—'} | {'是' if fc else '—'} | {'是' if ac else '—'} |")
        extra[(pid, "minor")] = n_minor

    holds = {mk: contrast[mk]["短期買"] == 0 and contrast[mk]["長期賣"] == 0 for mk in MARKETS}
    print("\n## 「短期組只賣、長期組只買」的對比（實驗六）")
    for mk, mzh in MARKETS.items():
        print(f"  {mzh}市：短期組 買 {contrast[mk]['短期買']}／賣 {contrast[mk]['短期賣']}；長期組 買 {contrast[mk]['長期買']}／賣 {contrast[mk]['長期賣']}"
              f" → {'仍成立' if holds[mk] else '不成立'}")

    k = len(changed_people)
    minor_total = sum(extra[(p, "minor")] for p in AGENTS)
    if k >= 3 or not any(holds.values()):
        verdict = "資金目標可能是行為差異的主要來源（待重複確認：兩版各再跑 1 回合）"
    elif k >= 1:
        verdict = "資金目標有部分影響（待重複確認：兩版各再跑 1 回合）"
    elif minor_total <= 1:
        verdict = "未見資金目標移除的影響"
    else:
        verdict = f"未見方向改變，但頻率／配置改變 {minor_total} 項（超過登錄的 1 項，不屬於任何一種事先判讀，照實報告）"
    print(f"\n## 整體判讀（預先登錄規則）\n  方向改變人數：{k}／4（{'、'.join(AGENTS[p][0] for p in changed_people) or '無'}）；"
          f"頻率／配置改變共 {minor_total} 項\n  → {verdict}")

    print("\n## 理論線索（只描述，不判定）")
    for pid, (name, cell, hz) in AGENTS.items():
        for mk, mzh in MARKETS.items():
            c, e = extra[(pid, mk)]
            f = lambda x: f"{x[0]}/{x[1]}"  # noqa: E731
            print(f"  {name} {mzh}：帳上賺時賣出 {f(c['pg'])} → {f(e['pg'])}；帳上賠時賣出 {f(c['pl'])} → {f(e['pl'])}")
    print("\n## 實驗六的買賣理由")
    for pid, (name, cell, hz) in AGENTS.items():
        for mk, mzh in MARKETS.items():
            for r in extra[(pid, mk)][1]["reasons"]:
                print(f"  {name} {mzh}：{r}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
