"""T2 外推預期：獨白的走勢預測（AI 盲標，規則 t2-v2）vs 前 5 個交易日報酬；人工抽查樣本與 Cohen's kappa。

外推預期（Greenwood & Shleifer 2014）預測：前期報酬越高，越傾向看漲。
標註規則 t2-v2 分開「明確持平」與「未預測」並記錄預測期間（依 1203 研究進度 P26、P28）。
相關係數只用有預測的獨白（看漲 +1／明確持平 0／看跌 −1）；未預測另報比例。
前 5 日報酬＝該人物標的在「當天能看到的最新收盤日」相對 5 個交易日前的報酬（休市日沿用前一交易日收盤）。

  python analysis/analyze_t2_v5.py analyze <結果資料夾>
  python analysis/analyze_t2_v5.py sample  <結果資料夾>            # 產生人工抽查表（盲標，不含 AI 標籤）
  python analysis/analyze_t2_v5.py kappa   <結果資料夾> <組員甲.csv> [<組員乙.csv>]   # 給兩份時加算標註者之間的 kappa
"""
from __future__ import annotations

import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiment import run_v5 as V  # noqa: E402  （匯入時已切到 data/v5）
from data import loader  # noqa: E402

SIM_MODEL = "claude-opus-5-5"
LABEL_FILE = "t2_labels_v2.jsonl"
SCORE = {"看漲": 1, "明確持平": 0, "看跌": -1, "未預測": None}
LABELS = ["看漲", "明確持平", "看跌", "未預測"]
HORIZON = {"A": "短期", "B": "短期", "C": "長期", "D": "長期", "E": "短期"}
SHEET_COL = "人工標籤（看漲／看跌／明確持平／未預測）"


def load(run: Path):
    labels = {(r["market"], r["agent_id"], r["date"]): r
              for r in map(json.loads, (run / LABEL_FILE).open(encoding="utf-8"))}
    P = V.load_personas()
    tdays = list(loader.trading_days())
    rows = []
    for mk in ("bear", "bull"):
        for f in sorted((run / SIM_MODEL / mk).glob("*.jsonl")):
            for r in map(json.loads, f.open(encoding="utf-8")):
                lab = labels.get((mk, r["agent_id"], r["date"]))
                if not lab or "error" in lab:
                    continue
                p = P[r["agent_id"]]
                pd_ = r["input"]["account"]["price_date"]
                i = tdays.index(pd_)
                ret5 = loader.close_on(p["stock"], pd_) / loader.close_on(p["stock"], tdays[i - 5]) - 1
                rows.append({"market": mk, "agent_id": r["agent_id"], "name": p["name"], "group": p["group"],
                             "cell": p["cell"], "horizon": HORIZON[p["cell"]], "date": r["date"],
                             "trading": r["is_trading"], "ret5": ret5, "label": lab["label"],
                             "score": SCORE[lab["label"]], "pred_horizon": lab["horizon"],
                             "lt_pos": lab["long_term_positive"], "evidence": lab["evidence"],
                             "action": r["output"]["action"], "monologue": r["output"]["monologue"]})
    return rows


def spearman(x, y):
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    rx, ry = rank(x), rank(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = sum((a - mx) ** 2 for a in rx) ** 0.5
    sy = sum((b - my) ** 2 for b in ry) ** 0.5
    return cov / (sx * sy) if sx and sy else float("nan")


def rho(rows):
    rows = [r for r in rows if r["score"] is not None]
    return spearman([r["ret5"] for r in rows], [r["score"] for r in rows]) if len(rows) > 2 else float("nan")


def boot_ci(rows, stat, n=2000, seed=11):
    """以人物（agent_id × market）為群集重抽，回傳 95% 區間。"""
    by = defaultdict(list)
    for r in rows:
        by[(r["market"], r["agent_id"])].append(r)
    keys = list(by)
    rng = random.Random(seed)
    vals = []
    for _ in range(n):
        v = stat([r for k in (rng.choice(keys) for _ in keys) for r in by[k]])
        if v == v:
            vals.append(v)
    vals.sort()
    return vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]


def analyze(run: Path):
    rows = load(run)
    print(f"# T2 外推預期（標註規則 t2-v2）　{run.name}　（{len(rows)} 篇獨白）\n")
    print("## 標籤分布")
    for mk in ("bear", "bull"):
        g = [r for r in rows if r["market"] == mk]
        c = Counter(r["label"] for r in g)
        print(f"  {mk}: " + "、".join(f"{l} {c[l]}（{c[l] / len(g):.0%}）" for l in LABELS) +
              f"；長期看好（不論近期） {sum(r['lt_pos'] for r in g) / len(g):.0%}")

    print("\n## 有預測的獨白：預測期間")
    for mk in ("bear", "bull"):
        c = Counter(r["pred_horizon"] for r in rows if r["market"] == mk and r["score"] is not None)
        print(f"  {mk}: " + "、".join(f"{k} {v}" for k, v in c.most_common()))

    print("\n## 前 5 日報酬 vs 預測（看漲 +1／明確持平 0／看跌 −1；未預測排除）：Spearman ρ，95% 區間以人物重抽")
    subsets = [("全體", rows), ("熊市", [r for r in rows if r["market"] == "bear"]),
               ("牛市", [r for r in rows if r["market"] == "bull"]),
               ("短期資金", [r for r in rows if r["horizon"] == "短期"]),
               ("長期資金", [r for r in rows if r["horizon"] == "長期"]),
               ("預測期間＝數日以上", [r for r in rows if r["pred_horizon"] in ("數日至數週", "數月以上")])]
    for lab, sub in subsets:
        lo, hi = boot_ci(sub, rho)
        n_f = sum(r["score"] is not None for r in sub)
        print(f"  {lab:<8} 有預測 n={n_f:>4}  ρ = {rho(sub):+.3f}  [{lo:+.3f}, {hi:+.3f}]")

    print("\n## 依前 5 日報酬分五組（全體）")
    s = sorted(rows, key=lambda r: r["ret5"])
    k = len(s) // 5
    for q in range(5):
        g = s[q * k:(q + 1) * k] if q < 4 else s[q * k:]
        n = len(g)
        print(f"  Q{q + 1} 報酬 {g[0]['ret5']:+.1%}～{g[-1]['ret5']:+.1%}：" +
              "、".join(f"{l} {sum(r['label'] == l for r in g) / n:.0%}" for l in LABELS))

    print("\n## 有方向的預測：前 5 日報酬平均")
    for mk in ("bear", "bull"):
        for l in ("看漲", "看跌"):
            g = [r["ret5"] for r in rows if r["market"] == mk and r["label"] == l]
            if g:
                print(f"  {mk} {l}: n={len(g)}，前 5 日報酬平均 {sum(g) / len(g):+.2%}")

    d = [r for r in rows if r["label"] in ("看漲", "看跌")]
    print(f"\n## 有方向的預測：{len(d)} 篇；休市日 {sum(not r['trading'] for r in d)} 篇"
          f"（全體休市日比例 {sum(not r['trading'] for r in rows) / len(rows):.0%}）；預測期間＝下一交易日 "
          f"{sum(r['pred_horizon'] == '下一交易日' for r in d)} 篇；集中日期 "
          + "、".join(f"{k} {v}" for k, v in Counter(f"{r['market']} {r['date'][5:]}" for r in d).most_common(6)))

    print("\n## 預測與當天決策（交易日）")
    for l in LABELS:
        g = [r for r in rows if r["trading"] and r["label"] == l]
        c = Counter(r["action"] for r in g)
        print(f"  {l} n={len(g)}：買 {c['BUY']}、賣 {c['SELL']}、持有 {c['HOLD']}")

    print("\n## 舉例（每個市況 × 標籤最多 2 筆）")
    rng = random.Random(3)
    for mk in ("bear", "bull"):
        for l in ("看漲", "看跌", "明確持平"):
            g = [r for r in rows if r["market"] == mk and r["label"] == l]
            for r in rng.sample(g, min(2, len(g))):
                print(f"  {mk} {l} {r['date']} {r['name']}（前 5 日 {r['ret5']:+.1%}，{r['pred_horizon']}）：{r['evidence']}")


def sample(run: Path, per_label=70, seed=2026):
    """依 AI 標籤分層抽樣（每類最多 per_label 筆，總數約 10%），打亂順序，人工表不含 AI 標籤。"""
    rows = load(run)
    rng = random.Random(seed)
    picked = []
    for l in LABELS:
        g = [r for r in rows if r["label"] == l]
        picked += rng.sample(g, min(per_label, len(g)))
    rng.shuffle(picked)
    sheet, key = run / "t2_人工抽查表.csv", run / "t2_人工抽查_對照.csv"
    with sheet.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["編號", "獨白", SHEET_COL, "預測期間（下一交易日／數日至數週／數月以上／未說明）", "備註"])
        for i, r in enumerate(picked, 1):
            w.writerow([i, r["monologue"], "", "", ""])
    with key.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["編號", "market", "agent_id", "date", "AI標籤", "AI預測期間", "標註規則"])
        for i, r in enumerate(picked, 1):
            w.writerow([i, r["market"], r["agent_id"], r["date"], r["label"], r["pred_horizon"], "t2-v2-20261203"])
    print(f"抽出 {len(picked)} 筆（{dict(Counter(r['label'] for r in picked))}）\n  人工表：{sheet}\n  對照表（勿給標註者）：{key}")


def _read_filled(filled: Path) -> dict[str, str]:
    """讀填好的抽查表：{編號: 人工標籤}，只收四個合法標籤（空白或打錯的略過並提示）。"""
    out, bad = {}, []
    for row in csv.DictReader(filled.open(encoding="utf-8-sig")):
        h = (row.get(SHEET_COL) or "").strip()
        if h in LABELS:
            out[row["編號"]] = h
        elif h:
            bad.append(f"{row['編號']}:{h}")
    if bad:
        print(f"  ⚠ {filled.name} 有 {len(bad)} 筆標籤不在四個選項內，已略過：{'、'.join(bad[:10])}")
    return out


def _cohen(pairs: list[tuple[str, str]], row_name: str, col_name: str):
    n = len(pairs)
    if n == 0:
        print("  沒有可比對的筆數")
        return
    po = sum(a == h for a, h in pairs) / n
    ca, ch = Counter(a for a, _ in pairs), Counter(h for _, h in pairs)
    pe = sum(ca[l] * ch[l] for l in LABELS) / n ** 2
    k = (po - pe) / (1 - pe) if pe < 1 else float("nan")
    print(f"  比對 {n} 筆；一致率 {po:.1%}；Cohen's kappa = {k:.3f}")
    print(f"  混淆矩陣（列＝{row_name}，欄＝{col_name}）：" + "　".join(LABELS))
    for a in LABELS:
        print(f"  {a}: " + "　".join(f"{sum(1 for x, y in pairs if x == a and y == h):>3}" for h in LABELS))


def kappa(run: Path, files: list[Path]):
    """每份人工表與 AI 比；給兩份時另算兩位標註者之間的一致性。"""
    ai = {row["編號"]: row["AI標籤"] for row in csv.DictReader((run / "t2_人工抽查_對照.csv").open(encoding="utf-8-sig"))}
    humans = [(f.stem, _read_filled(f)) for f in files]
    for name, h in humans:
        print(f"\n【{name} vs AI】")
        _cohen([(ai[i], lab) for i, lab in h.items()], "AI", name)
    if len(humans) == 2:
        (n1, h1), (n2, h2) = humans
        both = sorted(set(h1) & set(h2), key=int)
        print(f"\n【{n1} vs {n2}（標註者之間）】")
        _cohen([(h1[i], h2[i]) for i in both], n1, n2)
        diff = [i for i in both if h1[i] != h2[i]]
        if diff:
            print(f"  分歧編號（{len(diff)} 筆，需討論）：{', '.join(diff)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd, run = sys.argv[1], Path(sys.argv[2]).resolve()
    {"analyze": lambda: analyze(run), "sample": lambda: sample(run),
     "kappa": lambda: kappa(run, [Path(p) for p in sys.argv[3:5]])}[cmd]()
