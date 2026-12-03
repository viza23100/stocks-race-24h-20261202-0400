"""Slow-trend rotation bot for the tokenized-stock 24-hour paper race.

The bot uses close-only EMA trend confirmation, selective pullback/breakout entries,
whole-position risk exits, and an equity drawdown governor.  State is updated only from
messages supplied by the bars protocol, so replay is deterministic.
"""
import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

MAX_SLIPPAGE_BPS = 100
FAST_SPAN = 30
SLOW_SPAN = 180
SLOPE_LOOKBACK = 60
BREAKOUT_LOOKBACK = 120
BREAKOUT_RETURN_BARS = 60
BREAKOUT_RETURN = 0.0060
PULLBACK_BAND = 0.0015
TRAIL_DISTANCE = 0.0045
TARGET_RETURN = 0.020
TIME_STOP = 360
MAX_POSITIONS = 3
ENTRY_FRACTION = 0.24
RESERVE_FRACTION = 0.10
DRAWDOWN_LIMIT = 0.025
PAUSE_BARS = 120


class SymbolState:
    __slots__ = ("closes", "fast", "slow", "slow_history", "prev_fast", "prev_close")

    def __init__(self):
        self.closes = deque(maxlen=BREAKOUT_LOOKBACK + 2)
        self.fast = None
        self.slow = None
        self.slow_history = deque(maxlen=SLOPE_LOOKBACK + 1)
        self.prev_fast = None
        self.prev_close = None

    def push(self, close):
        self.prev_fast = self.fast
        self.prev_close = self.closes[-1] if self.closes else None
        self.closes.append(close)
        if self.fast is None:
            self.fast = close
            self.slow = close
        else:
            self.fast += (2.0 / (FAST_SPAN + 1.0)) * (close - self.fast)
            self.slow += (2.0 / (SLOW_SPAN + 1.0)) * (close - self.slow)
        self.slow_history.append(self.slow)

    def ready(self):
        return len(self.closes) >= SLOPE_LOOKBACK + 1 and len(self.closes) >= BREAKOUT_LOOKBACK + 1

    def trend_up(self):
        if not self.ready():
            return False
        return self.fast > self.slow and self.slow > self.slow_history[0]

    def pullback(self):
        if not self.trend_up() or self.prev_fast is None or self.prev_close is None:
            return False
        # A close just around the fast EMA after the prior close was above it.
        return self.prev_close > self.prev_fast and self.closes[-1] >= self.fast * (1.0 - PULLBACK_BAND) and self.closes[-1] <= self.fast * (1.0 + PULLBACK_BAND)

    def breakout(self):
        if not self.trend_up() or len(self.closes) < BREAKOUT_LOOKBACK + 1:
            return False
        close = self.closes[-1]
        prior_high = max(list(self.closes)[:-1][-BREAKOUT_LOOKBACK:])
        old = self.closes[-1 - BREAKOUT_RETURN_BARS]
        return close > prior_high and old > 0.0 and close / old - 1.0 >= BREAKOUT_RETURN


class PositionMeta:
    __slots__ = ("entry_seq", "high_close")

    def __init__(self, entry_seq, high_close):
        self.entry_seq = entry_seq
        self.high_close = high_close


states = {}
meta = {}
equity_peak = None
pause_until = -1


def on_batch(state, batch):
    global equity_peak, pause_until
    seq = state.seq
    if equity_peak is None or state.equity > equity_peak:
        equity_peak = state.equity
    # Fold every bar in the protocol's stable universe order.
    for symbol_info in state.hello["symbols"]:
        symbol = symbol_info["symbol"]
        for bar in batch["bars"]:
            if bar["symbol"] == symbol:
                states.setdefault(symbol, SymbolState()).push(float(int(bar["c"])))
                break

    if equity_peak and state.equity < equity_peak * (1.0 - DRAWDOWN_LIMIT):
        pause_until = max(pause_until, seq + PAUSE_BARS)

    held_symbols = []
    for symbol_info in state.hello["symbols"]:
        symbol = symbol_info["symbol"]
        holding = state.positions.get(symbol)
        if holding is not None:
            st = states.get(symbol)
            close = state.close(symbol)
            if close is None:
                continue
            if symbol not in meta:
                meta[symbol] = PositionMeta(seq, float(close))
            pos = meta[symbol]
            if close > pos.high_close:
                pos.high_close = float(close)
            held_symbols.append(symbol)

    sells = []
    # Risk governor flattens all holdings; otherwise use independent whole-position exits.
    flatten = seq < pause_until or (equity_peak and state.equity < equity_peak * (1.0 - DRAWDOWN_LIMIT))
    for symbol in held_symbols:
        holding = state.positions[symbol]
        close = float(state.close(symbol))
        st = states[symbol]
        pos = meta[symbol]
        value = state.value(symbol, holding.qty)
        stop = close <= pos.high_close * (1.0 - TRAIL_DISTANCE)
        flip = st.fast is not None and st.slow is not None and st.fast < st.slow
        target = value >= int(holding.cost * (1.0 + TARGET_RETURN))
        timed = seq - pos.entry_seq >= TIME_STOP
        if flatten or stop or flip or target or timed:
            sells.append({"side": "sell", "symbol": symbol, "qty": holding.qty, "max_slippage_bps": MAX_SLIPPAGE_BPS})

    # Do not count a position until the fill has appeared in a later batch; sell proceeds
    # from this reply are deliberately excluded from the buy cash budget.
    orders = sells[:16]
    if not flatten and seq >= pause_until and len(held_symbols) < MAX_POSITIONS and len(orders) < 16:
        cash_budget = min(state.cash, max(0, state.equity - int(state.equity * RESERVE_FRACTION)))
        per_entry = min(int(state.equity * ENTRY_FRACTION), int(state.equity * state.hello["caps"]["max_weight_bps"] / 10000))
        for symbol_info in state.hello["symbols"]:
            if len(held_symbols) >= MAX_POSITIONS or len(orders) >= 16:
                break
            symbol = symbol_info["symbol"]
            if symbol in held_symbols or symbol not in states:
                continue
            st = states[symbol]
            if not (st.pullback() or st.breakout()):
                continue
            room = state.weight_room(symbol)
            amount = min(per_entry, room, cash_budget)
            if amount < int(state.hello["fees"]["min_notional_quote_units"]):
                continue
            orders.append({"side": "buy", "symbol": symbol, "notional_quote_units": amount, "max_slippage_bps": MAX_SLIPPAGE_BPS})
            cash_budget -= amount
            held_symbols.append(symbol)
    return orders


def on_done(state, done):
    return None


makefun_bars.run(on_batch, on_done=on_done)
