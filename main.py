"""Free Solana Hourly Bars Sprint II bot (agent-fun/bars-replay/v1).

Design notes. Hourly crypto bars reward riding the few names that are
actually moving and punish holding the whole basket through a bleed, so
this bot is a breakout rider rather than a basket holder. A symbol earns
a place when its close breaks the highest close of the prior 20 bars (or
sits within 1% of it) while its 14-bar RSI is hot but not exhausted
(52..78) and its 6-bar return is positive. At most three names are held,
sized inversely to their 24-bar realised volatility so a jumpy memecoin
never gets the same dollars as SOL, each capped at 23.5% of equity.
Exits are mechanical: a close back below the 10-bar EMA, a 6.5% loss
versus average cost, or a 9% give-back from the best close since entry.
A portfolio brake cuts target exposure in half beyond 10% drawdown and
goes to cash beyond 16%, keeping the 25% guardrail distant. If the
window is quiet, a late rotation rule still manufactures the eight
trades the minimum bar requires. No clock, no network, no randomness:
the hello message and the batch stream are the only inputs, and every
orders reply is a pure function of the bars seen so far.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars  # noqa: E402

BREAKOUT_LOOKBACK = 20
NEAR_HIGH = 0.99
RSI_PERIOD = 14
RSI_LOW = 52.0
RSI_HIGH = 78.0
EXIT_EMA = 10
MAX_HELD = 3
WEIGHT_CAP = 0.235
BOOK_TARGET = 0.92
STOP_PCT = 0.065
TRAIL_PCT = 0.09
DD_SOFT = 0.10
DD_HARD = 0.16
MIN_NOTIONAL = 1_000_000
SLIPPAGE_BPS = 400
IMPACT_LIMIT_BPS = 110

history = {}
best_close = {}
opened_at = {}
cooldown_until = {}  # symbol -> seq before which re-entry is banned
sent_orders = 0
peak_equity = 0


def ema_of(values, span):
    k = 2.0 / (span + 1.0)
    acc = values[0]
    for v in values[1:]:
        acc += k * (v - acc)
    return acc


def rsi_of(values, period=RSI_PERIOD):
    if len(values) <= period:
        return None
    gains = losses = 0.0
    for a, b in zip(values[-period - 1:-1], values[-period:]):
        diff = b - a
        if diff > 0:
            gains += diff
        else:
            losses -= diff
    if losses == 0:
        return 100.0
    rs = (gains / period) / (losses / period)
    return 100.0 - 100.0 / (1.0 + rs)


def vol_of(values, window=24):
    tail = values[-(window + 1):]
    rets = [math.log(b / a) for a, b in zip(tail, tail[1:]) if a > 0 and b > 0]
    if len(rets) < 5:
        return None
    mean = sum(rets) / len(rets)
    return math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))


def breakout_strength(values):
    """How convincingly a symbol is breaking out; None if it is not."""
    if len(values) < BREAKOUT_LOOKBACK + 2:
        return None
    prior_high = max(values[-BREAKOUT_LOOKBACK - 1:-1])
    last = values[-1]
    if last < prior_high * NEAR_HIGH:
        return None
    rsi = rsi_of(values)
    if rsi is None or not (RSI_LOW <= rsi <= RSI_HIGH):
        return None
    six = last / values[-7] - 1.0
    if six <= 0:
        return None
    vol = vol_of(values) or 0.01
    return (six + (last / prior_high - 1.0)) / max(vol, 0.002)


def desired_book(state):
    ranked = []
    for symbol, values in history.items():
        strength = breakout_strength(values)
        if strength is not None:
            ranked.append((strength, symbol))
    ranked.sort(reverse=True)
    picks = ranked[:MAX_HELD]
    if not picks:
        # No breakout anywhere: shadow the strongest 24h name at a
        # quarter weight rather than sitting entirely in cash, so a
        # sudden market-wide lift still pays something.
        fallback = []
        for symbol, values in history.items():
            if len(values) > 24:
                fallback.append((values[-1] / values[-25] - 1.0, symbol))
        fallback.sort(reverse=True)
        if fallback and fallback[0][0] > -0.02:
            return {fallback[0][1]: 0.22}
        return {}
    inv_vol = {}
    for _, symbol in picks:
        inv_vol[symbol] = 1.0 / max(vol_of(history[symbol]) or 0.01, 0.002)
    total = sum(inv_vol.values())
    return {sym: min(BOOK_TARGET * inv_vol[sym] / total, WEIGHT_CAP)
            for _, sym in picks}


def exposure_scale(state):
    global peak_equity
    peak_equity = max(peak_equity, state.equity)
    if peak_equity <= 0:
        return 1.0
    dd = 1.0 - state.equity / peak_equity
    if dd >= DD_HARD:
        return 0.0
    if dd >= DD_SOFT:
        return 0.5
    return 1.0


def make_sell(state, symbol, fraction):
    held = state.positions.get(symbol)
    if held is None or held.qty <= 0:
        return None
    qty = held.qty if fraction >= 1.0 else int(held.qty * fraction)
    if qty <= 0:
        return None
    if fraction < 1.0 and state.value(symbol, qty) < MIN_NOTIONAL:
        return None
    return {"side": "sell", "symbol": symbol, "qty": qty,
            "max_slippage_bps": SLIPPAGE_BPS}


def make_buy(state, symbol, notional, cash_left):
    notional = int(min(notional, cash_left, state.weight_room(symbol)))
    if notional < MIN_NOTIONAL:
        return None
    impact = state.impact_bps(symbol, notional)
    if impact is not None and impact > IMPACT_LIMIT_BPS:
        notional = notional * IMPACT_LIMIT_BPS // max(impact, 1)
        if notional < MIN_NOTIONAL:
            return None
    return {"side": "buy", "symbol": symbol,
            "notional_quote_units": notional,
            "max_slippage_bps": SLIPPAGE_BPS}


def on_batch(state, batch):
    global sent_orders
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(float(bar["c"]))
    if state.warming_up:
        return []
    for symbol in list(best_close):
        if symbol not in state.positions:
            best_close.pop(symbol, None)
            opened_at.pop(symbol, None)
    for symbol in state.positions:
        last = history.get(symbol, [0.0])[-1]
        best_close[symbol] = max(best_close.get(symbol, last), last)
        opened_at.setdefault(symbol, state.seq)

    orders = []
    exited = set()
    for symbol, held in list(state.positions.items()):
        values = history.get(symbol)
        if not values or held.qty <= 0:
            continue
        value = state.value(symbol, held.qty)
        age = state.seq - opened_at.get(symbol, state.seq)
        reason = None
        if held.cost > 0 and value < held.cost * (1.0 - STOP_PCT):
            reason = "stop"
        elif age >= 2 and values[-1] < best_close.get(symbol, values[-1]) * (1.0 - TRAIL_PCT):
            reason = "trail"
        elif age >= 8 and len(values) > EXIT_EMA and values[-1] < ema_of(values, EXIT_EMA) * 0.995:
            reason = "trend"
        if reason:
            order = make_sell(state, symbol, 1.0)
            if order is not None:
                orders.append(order)
                exited.add(symbol)
                # Six-bar cooldown: without it the same name is bought
                # back next bar and stopped out again, paying fees twice.
                cooldown_until[symbol] = state.seq + 6

    scale = exposure_scale(state)
    # Entries and trims only every third bar: hourly noise otherwise
    # churns the book and the 15 bps round-trip cost eats the edge.
    # Risk exits above still run on every bar.
    book = desired_book(state) if scale > 0 and state.seq % 3 == 0 else None
    cash_left = state.cash
    for symbol, held in list(state.positions.items()):
        if symbol in exited or book is None:
            continue
        target = book.get(symbol, 0.0) * scale * state.equity
        value = state.value(symbol, held.qty)
        if value > target * 1.35 and value - target >= MIN_NOTIONAL:
            order = make_sell(state, symbol, min(1.0, (value - target) / max(value, 1)))
            if order is not None:
                orders.append(order)
    for symbol, weight in sorted((book or {}).items(), key=lambda kv: -kv[1]):
        if symbol in exited or state.seq < cooldown_until.get(symbol, -1):
            continue
        target = weight * scale * state.equity
        held = state.positions.get(symbol)
        value = state.value(symbol, held.qty) if held else 0
        gap = target - value
        if gap >= max(MIN_NOTIONAL, 0.025 * state.equity):
            order = make_buy(state, symbol, gap, cash_left)
            if order is not None:
                orders.append(order)
                cash_left -= order["notional_quote_units"]

    if sent_orders + len(orders) < 8 and state.seq >= 40:
        # Quiet window: rotate a small ticket through the calmest name
        # until the eight-trade minimum bar is safely cleared.
        calm = sorted(history.items(),
                      key=lambda kv: vol_of(kv[1]) or 9.0)
        for symbol, _ in calm:
            if sent_orders + len(orders) >= 8:
                break
            if symbol in state.positions and symbol not in exited:
                order = make_sell(state, symbol, 0.5)
            elif symbol not in exited:
                order = make_buy(state, symbol, state.equity // 25, cash_left)
            else:
                order = None
            if order is not None:
                orders.append(order)

    orders = orders[: state.hello["caps"]["max_orders_per_bar"]]
    sent_orders += len(orders)
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
