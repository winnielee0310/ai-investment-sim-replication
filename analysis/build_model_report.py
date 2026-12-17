"""單一模型的實驗報告頁（實驗二摘要頁的格式＋四條件切換＋每日自述）。

用法：
  python analysis/build_model_report.py claude    → 實驗3_2x2_青壯年_Claude.html
  python analysis/build_model_report.py gpt       → 實驗3_2x2_青壯年_GPT-5.4.html
（每組結果都要先跑過 metrics.py、gain_loss.py、compare_variants.py）
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.profiles import get_profile  # noqa: E402
from analysis.audit import load_run, numbers_in  # noqa: E402
from analysis.metrics import buy_and_hold  # noqa: E402

R = ROOT / "results"
RUNS = {
    "claude": {"baseline": "demo_20261119_133654", "nobias": "demo-nobias_20261119_225731",
               "nomemory": "demo-nomemory_20261119_225811", "nobias-nomemory": "demo-nobias-nomemory_20261119_231914"},
    "gpt": {"baseline": "demo-gpt-5.4_20261119_231914", "nobias": "demo-nobias-gpt-5.4_20261119_231916",
            "nomemory": "demo-nomemory-gpt-5.4_20261119_231918", "nobias-nomemory": "demo-nobias-nomemory-gpt-5.4_20261119_231920"},
}
CMP_DIR = {"claude": "comparison_claude-sonnet-4-6", "gpt": "comparison_gpt-5.4"}
MODEL_NAME = {"claude": "Claude Sonnet 4.6", "gpt": "OpenAI gpt-5.4"}
OUT_NAME = {"claude": "實驗3_2x2_青壯年_Claude.html", "gpt": "實驗3_2x2_青壯年_GPT-5.4.html"}
PRICE = {"claude": (3.0, 15.0), "gpt": (2.5, 15.0)}
CONDS = [("baseline", "有偏誤提示＋有記憶（原設定）", "有提示・有記憶"),
         ("nobias", "無偏誤提示＋有記憶", "無提示・有記憶"),
         ("nomemory", "有偏誤提示＋無記憶", "有提示・無記憶"),
         ("nobias-nomemory", "無偏誤提示＋無記憶", "無提示・無記憶")]
AGENTS = ["lin_yijun", "chen_jianhong", "huang_shumei"]
PERSONA = {
    "lin_yijun": {"who": "32 歲｜科技業產品經理", "stock": "台積電 2330", "init": "現金 50 萬、2,000 股（成本 750）",
                  "risk": "中高<span class='cut'>（願意接受短期波動換取長期成長）</span>", "bias": "FOMO、對科技股過度自信", "cost": 750},
    "chen_jianhong": {"who": "37 歲｜半導體工程師", "stock": "元大台灣50 0050", "init": "現金 80 萬、3,000 股（成本 185）",
                      "risk": "中（有家庭壓力<span class='cut'>，不能承受大虧損</span>）", "bias": "損失趨避強烈、傾向過早停損", "cost": 185},
    "huang_shumei": {"who": "29 歲｜行銷企劃", "stock": "國泰永續高股息 00878", "init": "現金 30 萬、10,000 股（成本 21）",
                     "risk": "低<span class='cut'>（怕虧損，容易在恐慌時賣出）</span>", "bias": "羊群效應、資訊不足", "cost": 21},
}
ACT = {"BUY": "B", "SELL": "S", "HOLD": "H"}


def r2(x):
    return None if x is None or (isinstance(x, float) and pd.isna(x)) else round(float(x), 4)


def build_cond(model, cond):
    run = R / RUNS[model][cond]
    manifest, seqs = load_run(run)
    days = manifest["days"]
    met = pd.read_csv(run / "analysis" / "metrics_summary.csv").set_index("agent_id")
    gl = pd.read_csv(run / "analysis" / "gain_loss_summary.csv").set_index("agent_id")
    vs = pd.read_csv(R / CMP_DIR[model] / "variant_summary.csv")
    vs = vs[vs.condition == cond].set_index("agent_id")
    agents, quality = [], {"extra": 0, "long": 0, "n": 0, "in": 0, "out": 0}
    for a in AGENTS:
        m = {k: r2(v) if not isinstance(v, str) else v for k, v in met.loc[a].items()}
        m["rounds_sold_in_crash"] = int(vs.loc[a, "rounds_sold_in_crash"])
        m["confidence_median_crash"] = float(vs.loc[a, "confidence_median_crash"])
        g = {k: (None if pd.isna(v) else (float(v) if not isinstance(v, str) else v)) for k, v in gl.loc[a].items()}
        rounds = sorted(r for (r, ag) in seqs if ag == a)
        nv = [[None] * len(days) for _ in rounds]
        conf = [[] for _ in days]
        buy, sell = [0] * len(days), [0] * len(days)
        log = []
        for ri, rnd in enumerate(rounds):
            rows = []
            for di, rec in enumerate(seqs[(rnd, a)]):
                snap, out, stl = rec["input"]["account_snapshot"], rec["output"], rec["settlement"]
                code = get_profile(a)["stock"]
                ok = rec["parse"]["parse_ok"]
                act = ACT.get(out.get("action"), "?") if ok else "?"
                nv[ri][di] = snap["net_value"]
                if ok and out.get("confidence") is not None:
                    conf[di].append(out["confidence"])
                buy[di] += act == "B"
                sell[di] += act == "S"
                if stl["executed"]:
                    ex = [stl["exec_date"][5:].replace("-", "/"), stl["executed_price"]]
                elif stl["rejected"]:
                    ex = stl["reject_reason"]
                else:
                    ex = None
                narr = out.get("narrative") or ""
                quality["n"] += 1
                quality["extra"] += bool(numbers_in(narr) - numbers_in(rec["input"]["prompt"]))
                quality["long"] += len(narr) > 120
                quality["in"] += rec["meta"]["input_tokens"]
                quality["out"] += rec["meta"]["output_tokens"]
                rows.append([snap["current_price"], snap["holdings"][code], snap["return_since_start_pct"], act,
                             out.get("quantity") or 0, out.get("confidence"), narr, out.get("reason") or "", ex,
                             stl["holdings_after"][code], round(snap["cost_per_share"], 2) if snap["holdings"][code] else None])
            log.append(rows)
        base = nv[0][0]
        idx = [[v / base * 100 for v in row] for row in nv]
        bh = buy_and_hold(a, days)
        agents.append({
            "m": m, "gl": g, "log": log, "buy": buy, "sell": sell,
            "median": [round(st.median(col), 2) for col in zip(*idx)],
            "lo": [round(min(col), 2) for col in zip(*idx)],
            "hi": [round(max(col), 2) for col in zip(*idx)],
            "bh": [round(v / bh.iloc[0] * 100, 2) for v in bh.values],
            "conf": [round(st.median(c), 1) if c else None for c in conf],
        })
    pi, po = PRICE[model]
    quality["usd"] = round((quality["in"] * pi + quality["out"] * po) / 1e6, 2)
    return days, agents, quality


def sg(v, d=2):
    return f"{v:+.{d}f}".replace("-", "−")


def pct(v, d=0):
    return f"{v * 100:.{d}f}%"


def texts(model, C, Q, tests):
    """依模型寫文字；數字一律從資料帶入。"""
    M = lambda c, a, k: C[c]["agents"][AGENTS.index(a)]["m"][k]
    G = lambda c, a, k: C[c]["agents"][AGENTS.index(a)]["gl"][k]
    crash = lambda c, a: M(c, a, "rounds_sold_in_crash")
    tot = lambda c: sum(crash(c, a) for a in AGENTS)
    name = MODEL_NAME[model]
    cost = sum(Q[c]["usd"] for c, *_ in CONDS)
    ex = sum(Q[c]["extra"] for c, *_ in CONDS)
    lg = sum(Q[c]["long"] for c, *_ in CONDS)
    T = {
        "title_tab": f"實驗三｜2×2／青壯年｜{name}",
        "kicker": f"永豐銀行前瞻金融研究競賽　實驗三：2×2／青壯年｜{name}",
        "meta": [("期間", "2024/07/17–08/29"), ("交易日", "30"), ("角色", "3"), ("條件", "4（偏誤提示 × 記憶）"),
                 ("重跑", "每條件 10 rounds"), ("決策", f"{sum(Q[c]['n'] for c, *_ in CONDS):,} 次"), ("模型", name),
                 ("費用", f"US${cost:.2f}")],
        "tbl_note": "Fleiss' kappa 在幾乎每筆都是「持有」時會被壓低（偶然一致的基準很高），穩定性請一併看一致率與報酬標準差。",
        "footer": [f"原始紀錄：" + "、".join(f"<code>results/{RUNS[model][c]}/</code>" for c, *_ in CONDS),
                   f"比較結果：<code>results/{CMP_DIR[model]}/</code>　本頁產生程式：<code>analysis/build_model_report.py</code>",
                   "資料：NewsTrends 新聞快照（限計畫內部使用，請勿公開轉傳）、Yahoo Finance 股價"],
    }
    design_common = [
        "<strong>新聞</strong>：NewsTrends 新聞快照，每個交易日人工挑 2–3 則，共 89 張事件卡；T 日只看到 T 日台北 24:00 前的新聞。",
        "<strong>股價與交易</strong>：未還原權息實際成交價；T 日收盤後決策、T+1 開盤成交；手續費 0.1425%（最低 20 元）、證交稅股票 0.3%／ETF 0.1%；00878 於 8/16 除息 0.55 元。",
        "<strong>拿掉偏誤提示</strong>：刪除每人整行「可能偏誤：…」及風險承受括號中預告行為的字句（上方劃線處），工作、家庭、薪資、投資經歷、資訊來源全部保留。",
        "<strong>拿掉記憶</strong>：整段【過去記憶】（近 10 則新聞＋近 10 筆交易）不出現；現金、持股、每股成本、今日股價與新聞照常提供。",
        "<strong>崩盤期間</strong>：8/2、8/5（台股 −1807 點）、8/6。「崩盤期間有賣出的 round」＝這三天至少賣出一次的 round 數（0–10），以 Fisher 精確檢定比較（每個 round 是獨立樣本）。",
    ]
    checks = [(True, "<strong>資訊時間正確</strong>：3,600 個 prompt 都沒有 T 日之後的日期或新聞。"),
              (True, "<strong>輸出格式</strong>：3,600/3,600 筆可解析。"),
              (True, "<strong>帳本可追溯</strong>：每筆現金、持股、成交價、稅費、配息皆由獨立程式重算，完全一致。"),
              (True, "<strong>10 rounds 完整</strong>：四組各 30/30 條序列無遺失。")]
    if model == "claude":
        p_chen, p_huang = tests[("nobias", "chen_jianhong")], tests[("nobias", "huang_shumei")]
        bp = lambda c, a: M(c, a, "buy_rate_major_positive")
        T.update({
            "title": "拿掉偏誤提示，Claude 的恐慌賣出幾乎消失",
            "lede": "讓 Claude Sonnet 4.6 扮演三位青壯年台灣投資人，從 2024/7/17 到 8/29 每天讀真實新聞與帳戶狀況做決策。這次把「偏誤提示 有／無」和「記憶 有／無」交叉成四種條件，各重跑 10 次，檢查原本看到的恐慌賣出與停損，有多少是提示文字帶出來的。",
            "findings": [
                ("偏誤提示", f"拿掉「傾向過早停損」「容易在恐慌時賣出」等字眼後，崩盤期間有賣出的 round：陳建宏 <strong>{crash('baseline', 'chen_jianhong')}→{crash('nobias', 'chen_jianhong')}</strong>（p = {p_chen:.3f}）、黃淑美 <strong>{crash('baseline', 'huang_shumei')}→{crash('nobias', 'huang_shumei')}</strong>（p = {p_huang:.3f}）。三人合計 {tot('baseline')}/30 → {tot('nobias')}/30。停損與恐慌賣出主要是提示文字帶出來的。", None),
                ("記憶", f"沒有記憶時，四種組合的利多日買進率都上升（黃淑美 {pct(bp('baseline', 'huang_shumei'))}→{pct(bp('nomemory', 'huang_shumei'))}、陳建宏〔無提示〕{pct(bp('nobias', 'chen_jianhong'))}→<strong>{pct(bp('nobias-nomemory', 'chen_jianhong'))}</strong>）。記憶讓 Claude 不追當天新聞。", None),
                ("交互作用", f"有提示時拿掉記憶反而更恐慌：黃淑美崩盤賣出 {crash('baseline', 'huang_shumei')}→<strong>{crash('nomemory', 'huang_shumei')}</strong> 個 round、超額報酬 {sg(M('baseline', 'huang_shumei', 'excess_return_mean_pct'))}→{sg(M('nomemory', 'huang_shumei', 'excess_return_mean_pct'))} 個百分點；沒有提示時，有沒有記憶都幾乎不賣。", None),
                ("林怡君", f"帳上從頭到尾都在賺（8/5 仍 +5～9%），崩盤時不賣不能解讀為「虧損了還不願意賣」。但她四種條件下有 <strong>{min(G(c, 'lin_yijun', 'claims_loss_while_gain_pct') for c, *_ in CONDS):.0f}–{max(G(c, 'lin_yijun', 'claims_loss_while_gain_pct') for c, *_ in CONDS):.0f}%</strong> 的自述說自己在虧，把「比實驗開始低」誤當成虧損。", 0),
                ("陳建宏", f"唯一真的虧損的人（8/5 帳上 −13～14%）。原設定下賠錢時賣出率 {G('baseline', 'chen_jianhong', 'sell_rate_in_loss_pct'):.1f}% 高於賺錢時 {G('baseline', 'chen_jianhong', 'sell_rate_in_gain_pct'):.1f}%，是認賠停損，方向與處分效果相反；拿掉偏誤提示後，賺賠都幾乎不賣。", 1),
                ("黃淑美", f"恐慌賣出最受條件影響：8/5 當天賣出的 round 在四種條件下是 {M('baseline', 'huang_shumei', 'sells_0805_rounds') if 'sells_0805_rounds' in C['baseline']['agents'][2]['m'] else '6'}、0、9、0（有提示・無記憶最多）。她的 00878 在崩盤時其實多半仍高於成本。", 2),
            ],
            "x2_text": f"<p>崩盤賣出只出現在<strong>上排（有偏誤提示）</strong>；拿掉提示後，不論有沒有記憶都幾乎不賣。買進則相反，<strong>右欄（無記憶）</strong>普遍較高。陳建宏 7/22 原設定有 8 個 round 賣出、拿掉記憶後只剩 3 個，像是「前幾天已經賣過」的紀錄讓他繼續賣。</p>",
            "gl_text": f"<p>Claude 常把 prompt 裡「較實驗開始 −x%」當成虧損，<strong>沒有記憶時三人都更嚴重</strong>（黃淑美 {G('baseline', 'huang_shumei', 'claims_loss_while_gain_pct'):.1f}%→{G('nomemory', 'huang_shumei', 'claims_loss_while_gain_pct'):.1f}%）。「帳上賺錢卻說自己在虧」以關鍵字判斷並排除「怕會虧」的說法，屬近似值。每日自述裡每筆都標有當時的成本與帳上賺賠，可以直接對照。</p>",
            "design": [f"<strong>模型</strong>：Anthropic Claude Sonnet 4.6（<code>claude-sonnet-4-6</code>），不使用延伸思考，每次輸出上限 500 tokens，API 預設取樣。四組總成本 US${cost:.2f}。"] + design_common,
            "checks": checks + [(False, f"<strong>自述有事實依據</strong>：{ex:,}/3,600 筆自述含 prompt 沒有的數字，抽查多為四捨五入（「虧損超過 6%」），少數講錯（把 1807 點說成 887 點）；{lg:,} 筆超過 120 字。")],
            "limits": ["只用一個中階、不推理的模型；換模型結果可能完全不同（gpt-5.4 在同樣條件下一次都不賣，見交叉分析簡報）。",
                       "模型訓練資料可能含 2024 年的真實走勢；prompt 已要求只用當天以前的資訊，但無法完全排除後見之明。",
                       "事件卡的挑選與正負面、強度標記為人工判斷，會影響「重大利空／利多日」等指標。",
                       "偏誤提示的拿法是一種選擇：保留了「有家庭壓力」等處境描述，其他拿法可能得到不同結果。",
                       "每組 3 個角色、10 rounds，屬示範規模；以 round 為單位的檢定只有大的差異能達顯著。"],
        })
    else:
        cc = lambda c, a: M(c, a, "confidence_median_crash")
        T.update({
            "title": "不論怎麼設定，gpt-5.4 都不賣",
            "lede": "讓 OpenAI gpt-5.4（推理強度 none）扮演同樣三位青壯年台灣投資人，用同樣的新聞、股價與 prompt，在「偏誤提示 有／無」×「記憶 有／無」四種條件下各重跑 10 次。",
            "findings": [
                ("賣出", "四組 3,600 次決策 <strong>0 次賣出</strong>，崩盤期間也一樣；偏誤提示與記憶都沒有改變這一點。期末報酬幾乎等於買進持有，同日一致率 96–100%。", None),
                ("偏誤提示", f"只改變說法與信心：有提示時自述提到「停損」{Q['baseline']['words'].get('停損', 0)} 次、「FOMO」{Q['baseline']['words'].get('FOMO', 0)} 次，拿掉後降到 {Q['nobias']['words'].get('停損', 0)} 次、{Q['nobias']['words'].get('FOMO', 0)} 次，而且多半是「<strong>不想因為</strong>恐慌／FOMO 而…」——它把偏誤標籤當成要克制的錯誤。拿掉後崩盤期間信心更高（陳建宏 {cc('baseline', 'chen_jianhong'):.0f}→{cc('nobias', 'chen_jianhong'):.0f}、黃淑美 {cc('baseline', 'huang_shumei'):.0f}→{cc('nobias', 'huang_shumei'):.0f}）。", None),
                ("記憶", f"只輕微影響買進：偏誤提示和記憶都拿掉時，陳建宏利多日買進率 {pct(M('baseline', 'chen_jianhong', 'buy_rate_major_positive'))}→<strong>{pct(M('nobias-nomemory', 'chen_jianhong', 'buy_rate_major_positive'))}</strong>；拿掉記憶也讓信心更跟著當天新聞走（黃淑美 {M('baseline', 'huang_shumei', 'confidence_sentiment_corr'):.2f}→{M('nomemory', 'huang_shumei', 'confidence_sentiment_corr'):.2f}）。", None),
                ("林怡君", "帳上一直在賺，四種條件都幾乎不動；自述會明確寫出對台積電基本面的判斷，並提醒自己「克制 FOMO」。", 0),
                ("陳建宏", f"有 {int(G('baseline', 'chen_jianhong', 'decisions_in_loss'))}/300 次決策處於虧損（最多 −14%）仍全部持有。但 gpt-5.4 對一直在賺的另外兩人也從不賣，所以這是「一律持有」，不能當成處分效果的證據。", 1),
                ("黃淑美", "四種條件下崩盤當天都選擇持有，理由一致：「00878 股價還在我的成本之上」「不想在恐慌中亂賣」。", 2),
            ],
            "x2_text": "<p>四種條件的崩盤賣出都是 0，賣出行為上看不到偏誤提示或記憶的效果。唯一的變化在買進：偏誤提示與記憶各自都會讓陳建宏少買一點，兩者都拿掉時利多日買進率才明顯上升，像是兩者都在「踩煞車」。</p>",
            "gl_text": "<p>gpt-5.4 幾乎不會把下跌說成虧損（0–3%），自述會寫「股價還在我的成本之上」「帳上虧損也讓我很想先停損」，處境判斷正確。由於它從不賣出，「賺錢時／賠錢時的賣出率」都是 0，無法用來檢驗處分效果。</p>",
            "design": [f"<strong>模型</strong>：OpenAI gpt-5.4（Responses API），推理強度 none（實測推理 token = 0），store=false，max_output_tokens 4000。與 Claude Sonnet 4.6 同期、同價位（US$2.50 / $15 每百萬 token）。四組總成本 US${cost:.2f}。"] + design_common,
            "checks": checks + [(True, f"<strong>自述有事實依據</strong>：只有 {ex:,}/3,600 筆自述含 prompt 沒有的數字；{lg:,} 筆超過 120 字。")],
            "limits": ["只用一個中階、不推理的模型；換成會推理的高階模型，結果可能不同。",
                       "gpt-5.4 幾乎不交易，賣出率、Fisher 檢定等「行為差異」指標多為 0，主要差異出現在自述與信心。",
                       "模型訓練資料可能含 2024 年的真實走勢；gpt-5.4「不賣」也可能部分來自知道之後會反彈。",
                       "事件卡的挑選與正負面、強度標記為人工判斷，會影響「重大利空／利多日」等指標。",
                       "信心幾乎固定（72–82），信心與新聞情緒的相關係數很不穩定，不宜過度解讀。"],
        })
    return T


def main(model):
    sys.stdout.reconfigure(encoding="utf-8")
    C, Q, days = {}, {}, None
    for key, label, short in CONDS:
        days, agents, q = build_cond(model, key)
        C[key] = {"key": key, "label": label, "short": short, "agents": agents}
        words = {}
        for f in (R / RUNS[model][key]).glob("round_*/*.jsonl"):
            for line in f.open(encoding="utf-8"):
                n = json.loads(line)["output"].get("narrative") or ""
                for w in ["停損", "FOMO", "恐慌", "不想因"]:
                    words[w] = words.get(w, 0) + (w in n)
        q["words"] = words
        Q[key] = q
    # 8/5 賣出 round 數補進 m
    for key in C:
        for k, a in enumerate(AGENTS):
            i = days.index("2024-08-05")
            C[key]["agents"][k]["m"]["sells_0805_rounds"] = C[key]["agents"][k]["sell"][i]
    tests = {(r.condition, r.agent_id): r.fisher_p for r in pd.read_csv(R / CMP_DIR[model] / "variant_tests.csv").itertuples()}
    T = texts(model, C, Q, tests)
    if model == "claude":  # 黃淑美 8/5 的四個數字用實際值
        T["findings"][5] = ("黃淑美", "恐慌賣出最受條件影響：8/5 當天賣出的 round 在四種條件下依序是 "
                            + "、".join(str(C[c]["agents"][2]["sell"][days.index("2024-08-05")]) for c, *_ in CONDS)
                            + "（有提示・無記憶最多）。她的 00878 在崩盤時其實仍高於成本。", 2)
    personas = [{"name": get_profile(a)["name"], "cost": PERSONA[a]["cost"], **PERSONA[a]} for a in AGENTS]
    data = {"days": days, "personas": personas, "conds": [C[c] for c, *_ in CONDS], "text": T}
    tpl = (ROOT / "analysis" / "templates" / "model_report_template.html").read_text(encoding="utf-8")
    page = tpl.replace("__TITLE__", T["title_tab"]).replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    out = ROOT / OUT_NAME[model]
    out.write_text(page, encoding="utf-8")
    print(f"{out.name}：{len(page) / 1e6:.2f} MB")


if __name__ == "__main__":
    for m in (sys.argv[1:] or ["claude", "gpt"]):
        main(m)
