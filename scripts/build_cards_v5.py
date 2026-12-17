"""實驗 5 事件卡：依預先固定的規則挑新聞，再由模型盲標（不給股價）摘要、語氣、強度。

挑選規則（不看股價，只看新聞本身）：
- 大盤卡：每個台北日曆日 2 張。候選＝extract_news_v5.py 判為大盤的新聞，依大盤關鍵字分數高到低，
  分數相同取較早發布；與「當天已選」或「前 3 天已選」的大盤卡標題相似（字元雙連組 Jaccard ≥ 0.5）者跳過。
- 個股卡：每檔標的、每個 7 天區塊（自各期間第一天起算）最多 2 張、每天最多 1 張。
  取該區塊內「標題提到該標的的新聞則數」最多的 2 天（同數取較早）；當天依財經詞分數（FIN_KW 出現在
  標題或內文前 600 字的個數，高者優先）、標的名稱在標題中的位置（前者優先）、發布時間（早者優先）決定。
  已被選為大盤卡的新聞、與同一標的先前已選卡標題相似者、財經詞分數 < MIN_FIN（公關、活動類新聞）不使用。
- 來源欄位去掉抓取時附帶的相對時間（例如「• 2 小時前」）。
- 牛熊市兩段各自獨立套用上述規則。

標記：claude-opus-5-5（effort low）只讀標題與原文，輸出 JSON：body（60–110 字摘要）、type、intensity。

用法：
  python -I scripts/build_cards_v5.py select      # 只挑選，寫 data/v5/_candidates/selected.json
  python -I scripts/build_cards_v5.py label --mock   # 離線測試（不呼叫 API）
  python -I scripts/build_cards_v5.py label       # 呼叫 API 標記（會先顯示費用並詢問）
  python -I scripts/build_cards_v5.py build       # 合併輸出 data/v5/events_daily/YYYY-MM-DD.json
  python -I scripts/build_cards_v5.py build --mock   # 用離線標記輸出（label_model 為 mock，正式實驗前必須重建）
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from extract_news_v5 import TICKERS  # noqa: E402

CAND = ROOT / "data" / "v5" / "_candidates"
SEL = CAND / "selected.json"
LABELS = CAND / "labels.jsonl"
LABELS_MOCK = CAND / "labels_mock.jsonl"   # 離線測試用，不與正式標記混用
OUT = ROOT / "data" / "v5" / "events_daily"
PERIODS = {"bear": ("2025-02-21", "2025-04-08"), "bull": ("2025-04-09", "2025-05-21")}
MARKET_PER_DAY = 2
TICKER_PER_BLOCK = 2
BLOCK_DAYS = 7
SIM_THRESHOLD = 0.5
LOOKBACK_DAYS = 3
MIN_FIN = 1
MODEL = "claude-opus-5-5"
TICKER_NAMES = {"00878": "國泰永續高股息（00878）", "2330": "台積電（2330）", "2317": "鴻海（2317）",
                "0056": "元大高股息（0056）", "2882": "國泰金（2882）"}

csv.field_size_limit(100_000_000)


def days_of(a: str, b: str) -> list[str]:
    d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
    return [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]


def load_day(d: str) -> list[dict]:
    with (CAND / f"{d}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def bigrams(s: str) -> set:
    s = re.sub(r"[\s\W_]", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def similar(a: str, b: str) -> bool:
    x, y = bigrams(a), bigrams(b)
    return bool(x and y) and len(x & y) / len(x | y) >= SIM_THRESHOLD


FIN_KW = ["股價", "營收", "獲利", "EPS", "財報", "配息", "除息", "股利", "殖利率", "外資", "法人", "投信",
          "買超", "賣超", "漲停", "跌停", "大漲", "大跌", "重挫", "反彈", "目標價", "股東", "成交", "申購",
          "淨值", "折價", "溢價", "季報", "月增", "年增", "訂單", "出貨", "產能", "關稅"]


def fin_score(r: dict) -> int:
    txt = r["title"] + r["content"][:600]
    return sum(k in txt for k in FIN_KW)


def clean_source(s: str) -> str:
    return re.split(r"\s*[•·]\s*", s)[0].strip()


def first_pos(title: str, code: str) -> int:
    pos = [m.start() for p in TICKERS[code] for m in re.finditer(p, title)]
    return min(pos) if pos else 999


# ---------------------------------------------------------------- 挑選
def select() -> list[dict]:
    picked = []
    for period, (a, b) in PERIODS.items():
        days = days_of(a, b)
        rows = {d: load_day(d) for d in days}
        market_by_day: dict[str, list[dict]] = {}
        used = set()
        for i, d in enumerate(days):
            recent = [r["title"] for k in days[max(0, i - LOOKBACK_DAYS):i] for r in market_by_day.get(k, [])]
            cands = sorted((r for r in rows[d] if r["is_market"] == "1"),
                           key=lambda r: (-int(r["market_score"]), r["publish_taipei"]))
            chosen = []
            for r in cands:
                if len(chosen) == MARKET_PER_DAY:
                    break
                if any(similar(r["title"], t) for t in recent + [c["title"] for c in chosen]):
                    continue
                chosen.append(r)
            market_by_day[d] = chosen
            for r in chosen:
                used.add(r["uid"])
                picked.append({**r, "date": d, "period": period, "related_stock": "market"})
        for code in TICKERS:
            for s in range(0, len(days), BLOCK_DAYS):
                block = days[s:s + BLOCK_DAYS]
                prev = [p["title"] for p in picked if p["period"] == period and p["related_stock"] == code]
                cnt = {d: [r for r in rows[d] if code in r["tickers"].split() and r["uid"] not in used
                           and fin_score(r) >= MIN_FIN and not any(similar(r["title"], t) for t in prev)]
                       for d in block}
                top = sorted((d for d in block if cnt[d]), key=lambda d: (-len(cnt[d]), d))[:TICKER_PER_BLOCK]
                for d in sorted(top):
                    ok = [r for r in cnt[d] if not any(similar(r["title"], t) for t in prev)]
                    if not ok:   # 當天候選都與本區塊稍早已選的卡重複
                        continue
                    r = sorted(ok, key=lambda r: (-fin_score(r), first_pos(r["title"], code),
                                                  r["publish_taipei"]))[0]
                    prev.append(r["title"])
                    used.add(r["uid"])
                    picked.append({**r, "date": d, "period": period, "related_stock": code})
    picked.sort(key=lambda r: (r["date"], r["related_stock"] != "market", r["publish_taipei"]))
    for i, r in enumerate(picked, 1):
        r["event_id"] = f"V5-{i:04d}"
    SEL.write_text(json.dumps(picked, ensure_ascii=False, indent=1), encoding="utf-8")
    stat = defaultdict(lambda: defaultdict(int))
    for r in picked:
        stat[r["period"]][r["related_stock"]] += 1
    print("挑選完成：", {p: dict(v) for p, v in stat.items()}, "共", len(picked), "張")
    return picked


# ---------------------------------------------------------------- 標記
LABEL_PROMPT = """你是財經新聞編輯，要把一則新聞整理成投資模擬實驗用的「事件卡」。只能根據下方新聞內容，不要加入任何新聞以外的資訊、數字或後續發展。

【這張卡的對象】{target}
【新聞來源】{source}
【發布時間（台北）】{published}
【標題】{title}
【內文】
{content}

請只輸出一個 JSON 物件，不要其他文字：
{{"body": "...", "type": "...", "intensity": ...}}

- body：繁體中文 60–110 字的客觀摘要，保留新聞中的關鍵事實與數字；不要寫評論、預測或投資建議。
- type：這則新聞對「{target}」的訊息方向，從投資人角度判斷：positive（利多）、negative（利空）、neutral（中性或多空並陳）。
- intensity：訊息強度，1＝輕微（例行或局部消息）、2＝中等（明顯影響當日市場情緒）、3＝重大（罕見的大事件，例如單日大幅崩跌、重大政策突變）。"""


def label_prompt(r: dict) -> str:
    target = "台股大盤" if r["related_stock"] == "market" else TICKER_NAMES[r["related_stock"]]
    return LABEL_PROMPT.format(target=target, source=clean_source(r["source"]), published=r["publish_taipei"],
                               title=r["title"], content=r["content"][:2000])


def parse_label(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    obj = json.loads(m.group(0))
    assert obj["type"] in ("positive", "negative", "neutral"), obj
    obj["intensity"] = int(obj["intensity"])
    assert obj["intensity"] in (1, 2, 3), obj
    assert obj["body"].strip(), obj
    return {"body": obj["body"].strip(), "type": obj["type"], "intensity": obj["intensity"]}


def call_api(client, prompt: str) -> tuple[str, dict]:
    msg = client.beta.messages.create(
        model=MODEL, max_tokens=4000, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        output_config={"effort": "low"}, messages=[{"role": "user", "content": prompt}])
    if msg.stop_reason == "refusal":
        raise RuntimeError(f"refusal: {msg.stop_details}")
    text = "".join(b.text for b in msg.content if b.type == "text")
    return text, {"model": msg.model, "request_id": msg._request_id, "input_tokens": msg.usage.input_tokens,
                  "output_tokens": msg.usage.output_tokens}


def label(mock: bool, yes: bool):
    picked = json.loads(SEL.read_text(encoding="utf-8"))
    path = LABELS_MOCK if mock else LABELS
    done = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            o = json.loads(line)
            done[o["event_id"]] = o
    todo = [r for r in picked if r["event_id"] not in done]
    est = sum(len(label_prompt(r)) for r in todo) * 1.2 / 1e6 * 4 + len(todo) * 400 / 1e6 * 20
    print(f"待標記 {len(todo)} 張（已完成 {len(done)}）；粗估 US${est:.2f}（{MODEL}, effort low）")
    if not todo:
        return
    if mock:
        client = None
    else:
        import anthropic
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        if not yes and input("確定要開始嗎？(y/N) ").strip().lower() != "y":
            sys.exit("已取消")
        client = anthropic.Anthropic(max_retries=5, timeout=300)

    def work(r):
        if mock:
            return {"event_id": r["event_id"], "body": r["title"][:60], "type": "neutral", "intensity": 1,
                    "meta": {"model": "mock"}}
        for attempt in range(3):
            text, meta = call_api(client, label_prompt(r))
            try:
                return {"event_id": r["event_id"], **parse_label(text), "meta": meta, "raw": text}
            except Exception:  # noqa: BLE001
                if attempt == 2:
                    raise
    with path.open("a", encoding="utf-8") as f, ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(work, r): r["event_id"] for r in todo}
        for i, fu in enumerate(as_completed(futs), 1):
            try:
                f.write(json.dumps(fu.result(), ensure_ascii=False) + "\n")
                f.flush()
            except Exception as e:  # noqa: BLE001
                print("失敗", futs[fu], e)
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}", flush=True)
    print("標記完成")


# ---------------------------------------------------------------- 輸出
def build(mock: bool):
    picked = json.loads(SEL.read_text(encoding="utf-8"))
    labels = {}
    for line in (LABELS_MOCK if mock else LABELS).read_text(encoding="utf-8").splitlines():
        o = json.loads(line)
        labels[o["event_id"]] = o
    missing = [r["event_id"] for r in picked if r["event_id"] not in labels]
    if missing:
        sys.exit(f"尚有 {len(missing)} 張未標記：{missing[:5]}…")
    OUT.mkdir(parents=True, exist_ok=True)
    per_day = defaultdict(list)
    for r in picked:
        lb = labels[r["event_id"]]
        assert r["publish_taipei"][:10] == r["date"], r["event_id"]
        per_day[r["date"]].append({
            "event_id": r["event_id"], "date": r["date"], "headline": r["title"], "body": lb["body"],
            "source": clean_source(r["source"]), "type": lb["type"], "intensity": lb["intensity"],
            "related_stock": r["related_stock"],
            "source_ref": {"uid": r["uid"], "url": r["url"], "publish_time_taipei": r["publish_taipei"]},
            "label_model": lb["meta"].get("model")})
    for period, (a, b) in PERIODS.items():
        for d in days_of(a, b):
            cards = sorted(per_day.get(d, []), key=lambda c: c["source_ref"]["publish_time_taipei"])
            (OUT / f"{d}.json").write_text(json.dumps(cards, ensure_ascii=False, indent=2), encoding="utf-8")
    stat = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for r in picked:
        lb = labels[r["event_id"]]
        stat[r["period"]][r["related_stock"]][lb["type"]] += 1
    print(json.dumps(stat, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1]
    if cmd == "select":
        select()
    elif cmd == "label":
        label("--mock" in sys.argv, "--yes" in sys.argv)
    elif cmd == "build":
        build("--mock" in sys.argv)
