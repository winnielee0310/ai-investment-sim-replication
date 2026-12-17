"""組合每次 API 呼叫的 prompt（README 第六節）與記憶文字（README 第十節）。

只使用 T 日（含）以前的資料：今日新聞來自 loader.events_on(T)，
記憶只含 T 日以前已發生的新聞與已結案的交易。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data import loader  # noqa: E402

TONE = {"positive": "正面", "negative": "負面", "neutral": "中性"}
LEVEL = {1: "輕", 2: "中", 3: "強"}

TEMPLATE = """你是一位台灣的青壯年投資人，以下是你的個人設定：

【個人背景】
{agent_profile}

【今日帳戶狀況】（{date}）
現金：{cash:,} 元
持股：{stock_name} {holdings:,} 股（每股成本 {cost:,} 元）
今日股價：{current_price:,} 元
目前淨值：{net_value:,} 元（較實驗開始 {pnl_pct:+.2f}%）{dividend_line}

【今日新聞】
{event_cards}
{memory_block}
---
請依照你的個人背景與當下情境：

① 先用第一人稱，2–3 句描述你現在的感受與主要考量（上限 120 字）。
   只根據上方可見資料，不補充任何未提供的個人經歷。
   你只知道到今天（{date}）為止的資訊，不要使用你對之後市場走勢或新聞的任何知識。
   個人背景以上方設定為準（例如職業），不要改寫或延伸。

② 再輸出以下格式：
ACTION: BUY / SELL / HOLD
QUANTITY: 整數（若 HOLD 則填 0）
TARGET_HOLD: 決策後預計持有股數
CONFIDENCE: 1–100
REASON: 一句話說明主要依據

請用純文字回答，不要使用 markdown 標題、分隔線或程式碼區塊。"""


def _num(x: float) -> int | float:
    """整數價格不顯示小數（1030.0 → 1030），ETF 保留小數（23.13）。"""
    return int(x) if float(x).is_integer() else round(float(x), 2)


class Memory:
    """記憶：近 N 筆事件卡 + 近 N 筆交易紀錄。"""

    def __init__(self, limit: int):
        self.limit = limit
        self.events: list[str] = []
        self.trades: list[str] = []

    def add_events(self, date: str, cards: list[dict]):
        for c in cards:
            self.events.append(f"{date}：{c['headline']}（{TONE[c['type']]}/{LEVEL[c['intensity']]}）")

    def add_trade(self, date: str, output: dict, settlement: dict, stock_name: str):
        hold = next(iter(settlement["holdings_after"].values()))
        act, qty = output.get("action"), output.get("quantity")
        if settlement["executed"]:
            verb = "買進" if act == "BUY" else "賣出"
            text = (f"{verb} {qty:,} 股（{settlement['exec_date']} 以 "
                    f"{_num(settlement['executed_price']):,} 元成交），現持 {hold:,} 股")
        elif settlement["rejected"]:
            text = f"下單未成交（{settlement['reject_reason']}），現持 {hold:,} 股"
        else:
            text = f"持有 {hold:,} 股"
        self.trades.append(f"{date}：{text}")

    def render(self) -> tuple[str, int]:
        ev, tr = self.events[-self.limit:], self.trades[-self.limit:]
        if not ev and not tr:
            return "（尚無記憶，這是第一天）", 0
        parts = []
        if ev:
            parts.append("近期新聞：\n" + "\n".join(f"- {x}" for x in ev))
        if tr:
            parts.append("近期交易：\n" + "\n".join(f"- {x}" for x in tr))
        return "\n".join(parts), len(tr)


MEMORY_BLOCK = "\n【過去記憶】（近期 {memory_count} 筆）\n{memory_context}\n"


def build_prompt(profile: dict, snapshot: dict, cards: list[dict], memory: Memory | None) -> tuple[str, int]:
    """memory=None → 無記憶組：整段【過去記憶】不出現，帳戶狀況（現金、持股、成本）照常提供。"""
    if memory is None:
        memory_block, memory_count = "", 0
    else:
        memory_text, memory_count = memory.render()
        memory_block = MEMORY_BLOCK.format(memory_count=memory_count, memory_context=memory_text)
    events = "\n\n".join(loader.format_event_card(c) for c in cards) or "（今日無重大新聞）"
    dividend_line = ""
    if snapshot["dividend_today"]:
        dividend_line = f"\n今日除息：已入帳現金股利 {snapshot['dividend_today']:,} 元"
    prompt = TEMPLATE.format(
        agent_profile=profile["profile_text"],
        date=snapshot["date"],
        cash=snapshot["cash"],
        stock_name=profile["stock_name"],
        holdings=snapshot["holdings"][profile["stock"]],
        cost=_num(snapshot["cost_per_share"]),
        current_price=_num(snapshot["current_price"]),
        net_value=snapshot["net_value"],
        pnl_pct=snapshot["return_since_start_pct"],
        dividend_line=dividend_line,
        event_cards=events,
        memory_block=memory_block,
    )
    return prompt, memory_count
