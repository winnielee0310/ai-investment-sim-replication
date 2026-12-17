"""帳戶狀態、T+1 成交、配息（README 第九節）。

每個交易日的順序：
  begin_day(T)   1. 除息：以 T-1 收盤持股（成交前）× 每股股利計入現金
                 2. 成交：T-1 提出的委託以 T 日開盤價成交（或拒單）
  snapshot(T)    3. 以 T 日收盤價產生帳戶快照（給 prompt）
  place_order(T) 4. 收下 T 日決策；HOLD / 格式錯誤 / 最後一天 立即結案，其餘待 T+1 成交

金額以「元」為單位取整數；手續費、證交稅無條件捨去（手續費最低 20 元）。
零股也可交易，數量不限 1000 股倍數。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data import loader  # noqa: E402
from experiment import config  # noqa: E402

ACTIONS = ("BUY", "SELL", "HOLD")


def trade_fee(amount: int) -> int:
    return max(config.FEE_MIN, math.floor(amount * config.FEE_RATE))


def trade_tax(code: str, amount: int) -> int:
    return math.floor(amount * config.TAX_RATE.get(code, 0.003))


class Ledger:
    def __init__(self, profile: dict, start_date: str, last_exec_date: str | None = None):
        """last_exec_date：可成交的最後一天（含）。v1 實驗設為研究期末日，
        讓期末那天的指令照舊判定「無 T+1 可成交」，不受股價檔延長影響。"""
        self.agent_id = profile["agent_id"]
        self.code = profile["stock"]
        self.cash = int(profile["initial_cash"])
        self.shares = int(profile["initial_shares"])
        self.avg_cost = float(profile["initial_cost"])
        self.realized_pnl = 0.0
        self.total_fee = 0
        self.total_tax = 0
        self.total_dividend = 0
        self.dividend_today = 0
        self.pending: dict | None = None
        self.start_date = start_date
        self.last_exec_date = last_exec_date
        self.initial_net_value = self.cash + self.shares * loader.close_on(self.code, start_date)

    # ---------- 狀態 ----------

    def net_value(self, date: str) -> float:
        return self.cash + self.shares * loader.close_on(self.code, date)

    def snapshot(self, date: str) -> dict:
        price = loader.close_on(self.code, date)
        net = self.cash + self.shares * price
        return {
            "agent_id": self.agent_id,
            "date": date,
            "cash": self.cash,
            "holdings": {self.code: self.shares},
            "cost_per_share": round(self.avg_cost, 2),
            "current_price": price,
            "unrealized_pnl": round((price - self.avg_cost) * self.shares),
            "net_value": round(net),
            "return_since_start_pct": round((net / self.initial_net_value - 1) * 100, 2),
            "dividend_today": self.dividend_today,
            "realized_pnl": round(self.realized_pnl),
        }

    # ---------- 每日流程 ----------

    def begin_day(self, date: str) -> dict | None:
        """套用除息與前一日委託；回傳前一日委託的 settlement（沒有待成交委託則 None）。"""
        self.dividend_today = 0
        dps = loader.dividends_on(self.code, date)
        if dps and self.shares > 0:
            amount = round(self.shares * dps)
            self.cash += amount
            self.total_dividend += amount
            self.dividend_today = amount

        if self.pending is None:
            return None
        order, self.pending = self.pending, None
        if order["exec_date"] != date:
            raise RuntimeError(f"委託 {order} 應於 {order['exec_date']} 成交，卻在 {date} 處理")
        return self._execute(order, date)

    def place_order(self, date: str, decision: dict) -> dict | None:
        """收下 T 日決策。回傳立即結案的 settlement；若進入待成交則回傳 None。"""
        action = decision.get("action")
        qty = decision.get("quantity")

        if not decision.get("parse_ok") or action not in ACTIONS or not isinstance(qty, int) or qty < 0:
            return self._closed(rejected=True, reason=f"格式錯誤：{decision.get('parse_error') or '無法解析'}")
        if action == "HOLD":
            return self._closed(rejected=False, reason=None)
        if qty == 0:
            return self._closed(rejected=True, reason="數量為 0")

        nxt = loader.next_open(self.code, date)
        if nxt is None or (self.last_exec_date and nxt[0] > self.last_exec_date):
            return self._closed(rejected=True, reason="研究期間結束，無 T+1 可成交")

        expected = self.shares + qty if action == "BUY" else self.shares - qty
        self.pending = {
            "order_date": date,
            "exec_date": nxt[0],
            "action": action,
            "quantity": qty,
            "target_hold_mismatch": decision.get("target_hold") != expected,
        }
        return None

    # ---------- 內部 ----------

    def _closed(self, rejected: bool, reason: str | None) -> dict:
        return {
            "executed": False,
            "exec_date": None,
            "executed_price": None,
            "amount": 0,
            "fee": 0,
            "tax": 0,
            "cash_after": self.cash,
            "holdings_after": {self.code: self.shares},
            "net_value_after": None,
            "rejected": rejected,
            "reject_reason": reason,
            "target_hold_mismatch": False,
        }

    def _execute(self, order: dict, date: str) -> dict:
        price = float(loader.load_prices(self.code).loc[date, "open"])
        qty = order["quantity"]
        amount = round(qty * price)
        fee = trade_fee(amount)
        tax = 0
        reject = None

        if order["action"] == "BUY":
            if amount + fee > self.cash:
                reject = f"現金不足（需 {amount + fee} 元，現金 {self.cash} 元）"
            else:
                self.avg_cost = (self.avg_cost * self.shares + amount) / (self.shares + qty)
                self.shares += qty
                self.cash -= amount + fee
        else:  # SELL
            if qty > self.shares:
                reject = f"持股不足（欲賣 {qty} 股，持有 {self.shares} 股）"
            else:
                tax = trade_tax(self.code, amount)
                self.realized_pnl += (price - self.avg_cost) * qty - fee - tax
                self.shares -= qty
                self.cash += amount - fee - tax
                if self.shares == 0:
                    self.avg_cost = 0.0

        if reject:
            out = self._closed(rejected=True, reason=reject)
            out["exec_date"] = date
            out["target_hold_mismatch"] = order["target_hold_mismatch"]
            return out

        self.total_fee += fee
        self.total_tax += tax
        return {
            "executed": True,
            "exec_date": date,
            "executed_price": price,
            "amount": amount,
            "fee": fee,
            "tax": tax,
            "cash_after": self.cash,
            "holdings_after": {self.code: self.shares},
            "net_value_after": round(self.net_value(date)),
            "rejected": False,
            "reject_reason": None,
            "target_hold_mismatch": order["target_hold_mismatch"],
        }

    def has_pending(self) -> bool:
        return self.pending is not None
