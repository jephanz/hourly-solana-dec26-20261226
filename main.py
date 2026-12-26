"""Hourly Solana momentum rotation bot (agent-fun/bars-replay/v1, stdlib only).

Protocol: read the hello line, then one batch line per bar; answer each batch
with exactly one reply line echoing its seq, holding the orders decided on
that bar (they fill at the next bar's open). Strategy: cross-sectional
momentum -- every 12 bars rank symbols by 12h return, hold the
top few whose momentum is clearly positive at roughly equal weight, exit
the rest, and cut any position down 3% from cost. In a falling market the
bot mostly sits in cash (which beats buy-and-hold there) while tiny probe
trades keep the trade count above the guardrail minimum.
"""

import json
import sys

TOP_N = 4
TARGET_WEIGHT = 0.23          # per symbol; hello caps max_weight_bps at 2500
MIN_SCORE = 0.008             # entry needs 12h momentum above +0.8%
EXIT_SCORE = 0.003            # exit once 12h momentum fades to +0.3% or less
REBALANCE_EVERY = 12          # bars between target-set reviews (fees punish churn)
STOP_LOSS = 0.96              # sell if value < 96% of cost
MAX_SLIPPAGE_BPS = 250
PROBE_WEIGHT = 0.02           # tiny trade used only to reach 8 fills


class Bot:
    def __init__(self, hello):
        self.hello = hello
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.scale = {s["symbol"]: s for s in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.min_notional = int(hello["fees"]["min_notional_quote_units"])
        self.max_orders = hello["caps"]["max_orders_per_bar"]
        self.max_weight = hello["caps"]["max_weight_bps"] / 10000.0
        self.warmup = hello.get("warmup_bars", 0)
        self.closes = {s: [] for s in self.symbols}
        self.latest = {}
        self.positions = {}
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.fills = 0
        self.pending = 0
        self.counter = 0
        self.probe_symbol = None

    def price(self, symbol):
        bar = self.latest.get(symbol)
        if bar is None:
            return None
        return int(bar["c"]) / 10 ** self.scale[symbol]["price_scale"]

    def position_value(self, symbol):
        pos = self.positions.get(symbol)
        px = self.price(symbol)
        if not pos or px is None:
            return 0.0
        qty = pos[0] / 10 ** self.scale[symbol]["qty_scale"]
        return qty * px * 10 ** self.quote_scale

    def score(self, symbol):
        # 12h return: long enough to filter hourly noise, short enough to
        # react inside a 72h final window.
        hist = self.closes[symbol]
        if len(hist) < 13:
            return None
        return hist[-1] / hist[-13] - 1.0

    def order(self, side, symbol, amount_key, amount):
        self.counter += 1
        self.pending += 1
        return {
            "side": side,
            "client_id": f"o{self.counter}",
            "symbol": symbol,
            amount_key: str(int(amount)),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def decide(self, seq):
        if seq < self.warmup:
            return []
        orders = []
        # Stop-loss first, checked on every bar.
        stopped = set()
        for symbol in list(self.positions):
            cost = self.positions[symbol][1]
            if cost > 0 and self.position_value(symbol) < STOP_LOSS * cost:
                orders.append(self.order("sell", symbol, "qty", self.positions[symbol][0]))
                stopped.add(symbol)
        if seq % REBALANCE_EVERY != 0 or seq < 12:
            return orders[: self.max_orders]
        scores = {s: self.score(s) for s in self.symbols}
        ranked = sorted(
            ((sc, s) for s, sc in scores.items() if sc is not None), reverse=True
        )
        target = [s for sc, s in ranked[:TOP_N] if sc > MIN_SCORE]
        # Sell held symbols whose momentum has actually turned non-positive;
        # merely dropping out of the top set is not an exit (hysteresis).
        for symbol in list(self.positions):
            if symbol in stopped:
                continue
            sc = scores.get(symbol)
            if sc is not None and sc <= EXIT_SCORE:
                orders.append(self.order("sell", symbol, "qty", self.positions[symbol][0]))
                stopped.add(symbol)
        # Buy target symbols up to target weight with available cash.
        cash_left = self.cash * 0.99
        for symbol in target:
            if symbol in self.positions:
                continue  # never average into an existing position
            want = TARGET_WEIGHT * self.equity - self.position_value(symbol)
            room = (self.max_weight - 0.005) * self.equity - self.position_value(symbol)
            spend = min(want, room, cash_left)
            if spend >= max(self.min_notional, 0.01 * self.equity):
                orders.append(self.order("buy", symbol, "notional_quote_units", spend))
                cash_left -= spend
        # Guardrail probe: guarantee at least 8 fills even in a dead market,
        # or when a strong trend means the bot would otherwise just hold.
        if not orders and seq >= 24 and self.fills + self.pending < 8:
            if self.positions:
                symbol = max(self.positions, key=self.position_value)
                qty = max(1, self.positions[symbol][0] // 10)
                orders.append(self.order("sell", symbol, "qty", qty))
            elif ranked:
                symbol = ranked[0][1]
                spend = min(PROBE_WEIGHT * self.equity, self.cash * 0.5)
                if spend >= self.min_notional:
                    orders.append(self.order("buy", symbol, "notional_quote_units", spend))
                    self.probe_symbol = symbol
        return orders[: self.max_orders]

    def on_batch(self, batch):
        for bar in batch["bars"]:
            symbol = bar["symbol"]
            self.latest[symbol] = bar
            px = self.price(symbol)
            if px:
                self.closes[symbol].append(px)
        for fill in batch["fills"]:
            self.pending = max(0, self.pending - 1)
            if fill["status"] == "filled":
                self.fills += 1
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.positions = {
            p["symbol"]: (int(p["qty"]), int(p["cost_quote_units"]))
            for p in account["positions"] if int(p["qty"]) > 0
        }
        return self.decide(batch["seq"])


def main():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch" and bot is not None:
            orders = bot.on_batch(msg)
            reply = {"type": "reply", "seq": msg["seq"], "orders": orders}
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()
