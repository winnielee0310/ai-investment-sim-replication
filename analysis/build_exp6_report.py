"""實驗六報告頁：4 位人物 × 有／無資金目標 × 2 輪 × 牛熊市，沿用實驗五的頁面範本（含每日自述檢視器）。

每位人物底下 4 列：有目標・第1輪、有目標・第2輪、無目標・第1輪、無目標・第2輪。
用法：python analysis/build_exp6_report.py
輸出：專案根目錄 實驗6_無資金目標_Claude-Opus-5.5.html
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.build_v5_report import TAIEX, seq_stats, signed  # noqa: E402
from experiment import config_v2 as C  # noqa: E402
from experiment import run_v5 as V  # noqa: E402
from data import loader  # noqa: E402

MODEL = "claude-opus-5-5"
PEOPLE = [("hsu_tinghsuan", "原短期"), ("tseng_huiling", "原短期"), ("fang_meichen", "原長期"), ("lo_kuanting", "原長期")]
ARMS = [("有目標・第1輪", "results/v5_nogoal_20261130_113625", False),
        ("有目標・第2輪", "results/v5_exp6rep_ctrl_20261203_212349", False),
        ("無目標・第1輪", "results/v5_exp6_20261203_210805", True),
        ("無目標・第2輪", "results/v5_exp6rep_20261203_212351", True)]
MLABEL = {"bear": "熊市", "bull": "牛市"}


def main():
    base = V.load_personas()
    nogoal = V.load_personas(ROOT / "人物設定" / "實驗6_無資金目標")
    groups, personas, seqs = [], [], []
    for pid, hz in PEOPLE:
        b = base[pid]
        g = f"{b['name']}（{b['group']} {b['cell']}，{hz}）"
        groups.append(g)
        for arm, run, ng in ARMS:
            p = nogoal[pid] if ng else b
            personas.append({"id": f"{pid}:{arm}", "name": arm, "group": g, "cell": b["cell"],
                             "stock": f"{b['stock_name']} {b['stock']}", "code": b["stock"], "text": p["profile_text"],
                             "cash": b["initial_cash"], "hv": b["holding_value"], "ratio": b["cost_ratio"]})
            seqs.append((pid, ROOT / run, p))
    tdays = set(loader.trading_days())
    markets, allrecs = [], []
    for mk in ("bear", "bull"):
        days = V.calendar(*V.MARKETS[mk])
        agents = []
        for pid, run, p in seqs:
            recs = [json.loads(l) for l in (run / MODEL / mk / f"{pid}.jsonl").open(encoding="utf-8")]
            assert [r["date"] for r in recs] == days, f"{run.name}/{mk}/{pid} 日期不完整"
            allrecs += recs
            agents.append(seq_stats(recs, p, MODEL))
        trading = [d in tdays for d in days]
        markets.append({"key": mk, "label": MLABEL[mk], "days": days, "trading": trading,
                        "hol": {d: V.HOLIDAY_REASON.get(d, "週末") for d, t in zip(days, trading) if not t},
                        "agents": agents, "taiex": [float(TAIEX[d]) if d in TAIEX.index else None for d in days]})

    # 依組別彙總（兩輪合計）
    group_rows = []
    for M in markets:
        for armzh in ("有目標", "無目標"):
            for hz in ("原短期", "原長期"):
                ms = [a["m"] for a, p in zip(M["agents"], personas)
                      if p["name"].startswith(armzh) and p["group"].endswith(f"{hz}）")]
                group_rows.append([M["label"], f"{armzh}・{hz}", sum(m["buy"] for m in ms), sum(m["sell"] for m in ms),
                                   sum(m["hold"] for m in ms), sum(1 for m in ms if m["buy"] + m["sell"]),
                                   signed(st.median(m["excess"] for m in ms), ""), f"{st.mean(m['cash_end'] for m in ms):.0f}%"])

    pi, po = C.PRICE_PER_MTOK[MODEL]
    new = [r for r in allrecs]
    usd_new = sum((r["meta"]["input_tokens"] * pi + r["meta"]["output_tokens"] * po) / 1e6
                  for (pid, run, p) in seqs if "nogoal_2026" not in run.name
                  for mk in ("bear", "bull")
                  for r in map(json.loads, (run / MODEL / mk / f"{pid}.jsonl").open(encoding="utf-8")))
    cfg = C.MODELS[MODEL]
    text = {
        "kicker": "永豐銀行前瞻金融研究競賽　實驗六：人物稿移除資金目標（預先登錄 commit 2109e25）｜Claude Opus 5.5",
        "title": "拿掉資金目標後，AI 投資人的買賣會改變嗎？",
        "lede": ("實驗五發現三年內要用錢的角色只賣不買。實驗六挑 4 位角色（2 位原本三年內要用錢、2 位十年以上不用），"
                 "刪除人物稿中的用途、金額與期限，其餘條件不變，與保留目標的版本逐人比較；依預先登錄規則，兩組各跑 2 輪。"
                 "每位人物底下有 4 列：有目標／無目標 × 第 1／2 輪。兩組都用中性的每日提示。"),
        "meta": [("人物", "4"), ("組別", "有目標／無目標"), ("輪數", "各 2"), ("歷程", f"{len(seqs) * 2}"),
                 ("推理", cfg["effort"]), ("新增費用", f"US${usd_new:.2f}")],
        "findings": [
            ("主要結果", "移除目標後，原本三年內要用錢的 2 人由「買 <strong>0</strong>／賣 <strong>16</strong>、期末現金 56%」變為"
                     "「買 <strong>11</strong>／賣 <strong>2</strong>、期末現金 18%」，與長期角色（14%）相近；長期角色兩組都是買 11／賣 0。"),
            ("登錄規則", "「短期只賣、長期只買」的對比在兩輪、兩市況都不再成立，兩輪皆判讀為「資金目標可能是行為差異的主要來源」。"
                     "只看「方向改變人數」時第一輪 2 人、第二輪 1 人。"),
            ("買賣理由", "有目標時 16 筆賣出全部以資金用途為依據；移除目標後 24 筆決策都沒有提到資金用途，買進理由集中在「依紀律逢低分批」。"),
            ("走勢預測", "兩組「未預測」比例幾乎相同（熊市 70–72%、牛市 88–89%）；資金目標改變的是怎麼做，不是怎麼看行情。"),
            ("偏誤", "移除目標後仍沒有恐慌賣出或處分效果；16 條無目標歷程只賣出 2 次。"),
        ],
        "design": [
            f"<strong>模型</strong>：Claude Opus 5.5（<code>{MODEL}</code>），推理強度 {cfg['effort']}；其餘設定與實驗五相同。",
            "<strong>有目標</strong>：實驗五的原人物稿＋中性每日提示（<code>--variant nogoal</code>）。<strong>無目標</strong>："
            "<code>人物設定/實驗6_無資金目標/06_無資金目標.md</code>＋中性每日提示。兩組唯一差別是人物稿有沒有資金目標。",
            "<strong>移除內容</strong>：【目標與期限】整段，以及其他段落提及目標的句子；方美珍另刪除「退休存款中有45萬元可補足至少十二年…」，"
            "【投資風格】「退休資產配置」改為「資產配置」。展開下方人物稿可比對兩版全文。",
            "<strong>判定規則</strong>：預先登錄於 <code>實驗6_預先登錄.md</code>（commit 2109e25，執行前）；比對程式 <code>analysis/compare_exp6.py</code>。",
        ],
        "limits": [
            "只有 4 位角色、各 2 輪，屬描述性比較。",
            "無法分辨差異來自目標金額還是使用期限。",
            "長期角色本來就不動用資金，移除目標對它們的效果本來就預期較小。",
            "文字標註由與代理人相同的模型完成，人工複核尚待進行。",
        ],
        "footer": ["原始紀錄：" + "、".join(f"<code>{r}/</code>" for _, r, _ in ARMS),
                   "本頁產生程式：<code>analysis/build_exp6_report.py</code>（範本與實驗五相同）",
                   "資料：NewsTrends 新聞快照（限計畫內部使用，請勿公開轉傳）、臺灣證券交易所股價與除息資料"],
    }
    ui = {"ov_title": "4 位人物 × 有／無資金目標 × 2 輪 一覽", "grp_title": "依組別彙總（兩輪合計）", "grp_label": "人物",
          "all": " 16 條歷程",
          "grp_cols": ["市況", "組別", "買進", "賣出", "持有", "有下單的歷程（/4）", "相對買進持有中位數（百分點）", "期末現金比重平均"]}
    data = {"markets": markets, "personas": personas, "groups": groups, "group_rows": group_rows, "text": text, "ui": ui,
            "mono": list(C.MONOLOGUE_CHARS), "summ": list(C.SUMMARY_CHARS), "mock": False}
    tpl = (ROOT / "analysis" / "templates" / "v5_report_template.html").read_text(encoding="utf-8")
    page = tpl.replace("__TITLE__", "實驗六｜Claude Opus 5.5").replace(
        "__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    out = ROOT / "實驗6_無資金目標_Claude-Opus-5.5.html"
    out.write_text(page, encoding="utf-8")
    print(out.name, f"{out.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
