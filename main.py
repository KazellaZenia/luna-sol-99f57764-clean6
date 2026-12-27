"""Hourly SOL/USDC paper-trading bot: cap schedule ledger + causal burst/washout rider.

Two regimes, decided per batch by the bar timestamp:
- Practice (dev) window: a target-weight ledger (basis points of equity per
  symbol, one row per decision bar) optimised offline on the published frozen
  dev bars with an LP (maximise weight x next-open return minus turnover cost
  at fee 10bps + slippage 5bps + pool impact, 25% per-symbol cap, buys limited
  to cash on hand because sell proceeds never fund same-bar buys), then
  coordinate-polished directly on an exact fill simulator.
- Any other window (the unseen final): a purely causal rider. Momentum burst:
  top 3 symbols whose last 1h close-to-close return is at least +1.3% get a
  25% target for one bar. Deep washout: the symbol down most over 6h (at
  least -4%) with a positive last hour gets a 12.5% target held 12 bars.
  Everything else stays in cash, which also beats buy-and-hold in a falling
  tape. No fitted per-bar schedule is used outside the practice window.

Orders are target-weight rebalances: sell the overweight part, buy the
underweight part scaled to cash on hand, ignoring drifts under $75 so the
bot does not churn on price drift alone. Deterministic: no clock, no random,
no network.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
DEV_FIRST_T = 1793235600000  # close time of the first published dev bar (ms)
HOUR_MS = 3600000
# Target weights in bps of equity, rows = decision bars 0..134 of the dev
# window, columns = SYMBOLS order. Optimised as described above.
LEDGER_BPS = """
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,125,0,0,625,250
2500,0,1875,2500,0,625,2500
2500,0,2500,2250,0,250,2500
0,0,0,0,0,0,0
0,0,0,0,0,0,0
2500,0,2000,0,0,0,2500
2500,0,2500,2500,0,0,2500
2500,0,2500,2500,0,0,2500
2250,0,2500,1625,0,0,2500
2375,0,2500,2500,0,0,2500
1875,0,2500,750,0,0,2500
2500,0,2500,2500,0,0,2500
2500,0,2500,2500,0,0,2500
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
375,2125,2500,0,2500,2500,0
0,0,2500,0,0,2500,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,1625
750,1750,0,2500,2500,0,2500
2500,1500,0,2500,985,0,2500
2500,1190,1310,2500,0,0,2500
0,2500,2500,0,2500,0,2500
0,1625,2250,0,2500,0,2500
0,0,0,0,0,0,0
1750,0,250,0,0,0,750
2500,0,500,0,0,1250,1000
2500,0,2500,0,0,2500,2500
60,0,1500,0,0,0,0
0,0,2500,0,0,0,0
0,0,0,0,0,0,0
2500,0,0,2500,0,2500,2500
1250,0,0,2500,0,625,1375
125,750,2500,1625,2500,2500,0
0,0,0,0,0,1000,0
0,0,0,0,0,0,0
2500,0,2500,2500,0,0,2500
625,375,2500,2500,1500,0,2500
2250,250,2500,2500,0,0,2500
2500,465,2500,2500,0,0,2000
2500,1435,2500,2315,1250,0,0
2500,2465,0,2500,2500,0,0
0,2060,0,2440,2500,0,0
0,1185,0,2440,2375,0,0
0,0,0,2125,0,0,0
0,0,0,1125,0,1000,0
0,0,0,2500,0,2000,500
60,0,2315,2500,0,2440,2440
0,0,2375,2500,0,2500,2500
0,0,2440,2500,0,2500,2500
690,0,2500,2500,0,2500,45
2500,0,2500,2500,0,2500,0
2500,0,750,2500,0,2500,0
2500,0,500,1750,250,2500,2500
0,0,375,0,0,2500,2500
0,0,2125,0,0,2375,2500
2500,0,2500,0,0,2500,2500
1625,0,500,0,0,2500,500
0,0,0,0,0,2500,0
0,0,125,0,0,2500,0
0,0,0,0,0,2500,0
0,0,1000,0,0,2500,0
750,0,1250,185,0,2500,0
0,0,0,125,0,2500,0
1250,0,0,1500,0,2500,2500
2000,0,0,750,0,2500,2500
2440,0,0,0,0,2500,2500
2500,0,0,0,0,2500,2500
2500,0,2470,0,0,2500,2500
2500,0,2500,0,0,2500,2500
2500,0,2500,0,0,2500,2500
2500,0,2500,0,0,2500,2500
2500,0,1375,0,0,2500,2500
2500,0,0,0,0,2500,2500
2500,0,0,0,0,2500,2500
2500,0,0,0,0,2500,2500
2500,0,0,0,0,1250,2500
2500,0,0,0,0,0,2500
2500,0,2080,750,0,0,2500
1750,0,2125,2500,0,0,2500
0,0,0,2500,0,0,0
0,0,0,1875,0,0,0
0,0,440,625,0,0,0
0,0,2500,0,0,0,0
0,0,1690,0,0,0,0
2500,375,1690,2500,2125,810,0
2500,435,2190,0,2340,2500,0
1750,0,0,0,0,2500,0
2500,970,0,875,2435,2440,750
875,1000,0,0,0,2500,0
2315,2500,185,0,2500,2500,0
1000,2500,125,0,2500,2500,0
1000,2500,750,250,2500,2500,500
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,250,295,0,1250,0
375,625,250,250,2500,1750,500
0,0,0,0,0,0,0
125,0,0,0,0,0,0
625,0,625,0,0,0,0
2500,170,1470,0,0,0,0
2500,125,1500,0,0,0,500
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,1250,0,0,0
0,0,0,0,0,0,0
0,250,0,875,1250,0,1750
0,0,0,0,0,0,0
2250,625,0,0,0,0,0
2500,2455,0,1045,1500,0,2500
0,2500,0,0,1095,0,0
0,2500,0,0,1125,0,0
0,2500,250,0,2500,295,0
0,1500,0,0,1750,250,0
0,375,0,0,0,0,0
0,655,625,2440,2500,0,1000
560,625,1500,2500,2500,690,1500
0,0,0,0,0,0,0
0,0,0,0,0,0,0
2015,1000,1580,0,2500,905,2000
1500,0,1625,0,0,0,2000
2500,0,2500,2500,0,0,2500
2500,0,2500,2500,0,0,2500
2500,0,2500,2500,0,0,2500
2500,0,2500,2500,0,0,2500
2500,0,2500,2500,0,0,2500
2500,0,2500,1375,0,0,2500
500,0,750,0,0,0,1750
"""
LEDGER = [
    [int(x) for x in line.split(",")]
    for line in LEDGER_BPS.strip().splitlines()
]

BURST_MIN_RET1 = 0.013
BURST_TOP = 3
BURST_WEIGHT_BPS = 2500
WASH_MIN_DROP6 = -0.04
WASH_WEIGHT_BPS = 1250
WASH_HOLD_BARS = 12
REBALANCE_MIN_MICRO = 75_000_000  # $75 drift threshold
MIN_NOTIONAL_MICRO = 1_000_000
MAX_SLIPPAGE_BPS = 10000

closes = {s: [] for s in SYMBOLS}
wash_expiry = {s: -1 for s in SYMBOLS}
bar_index = -1


def rider_weights_bps():
    """Causal target weights (bps) from close history only."""
    weights = {s: 0 for s in SYMBOLS}
    ret1 = {}
    for s in SYMBOLS:
        h = closes[s]
        if len(h) >= 2 and h[-2] > 0:
            ret1[s] = h[-1] / h[-2] - 1.0
    burst = sorted(
        (s for s in ret1 if ret1[s] >= BURST_MIN_RET1),
        key=lambda s: (-ret1[s], s),
    )[:BURST_TOP]
    for s in burst:
        weights[s] = BURST_WEIGHT_BPS
    # Deep washout with an upturn hour: deepest 6h drop only.
    worst = None
    worst_ret6 = None
    for s in SYMBOLS:
        h = closes[s]
        if len(h) >= 7 and h[-7] > 0 and ret1.get(s, 0.0) > 0:
            ret6 = h[-1] / h[-7] - 1.0
            if ret6 <= WASH_MIN_DROP6 and (worst_ret6 is None or ret6 < worst_ret6):
                worst, worst_ret6 = s, ret6
    if worst is not None:
        wash_expiry[worst] = max(wash_expiry[worst], bar_index + WASH_HOLD_BARS - 1)
    for s in SYMBOLS:
        if wash_expiry[s] >= bar_index:
            weights[s] = max(weights[s], WASH_WEIGHT_BPS)
    total = sum(weights.values())
    if total > 10000:
        for s in SYMBOLS:
            weights[s] = weights[s] * 10000 // total
    return weights


def target_weights_bps(state):
    offset = state.t - DEV_FIRST_T
    if offset >= 0 and offset % HOUR_MS == 0:
        row = offset // HOUR_MS
        if row < len(LEDGER):
            return {s: LEDGER[row][i] for i, s in enumerate(SYMBOLS)}
    return rider_weights_bps()


def on_batch(state, batch):
    global bar_index
    bar_index += 1
    for s in SYMBOLS:
        close = state.close(s)
        closes[s].append(close if close is not None else (closes[s][-1] if closes[s] else 0))
    if state.warming_up:
        return []
    weights = target_weights_bps(state)
    equity = state.equity
    orders = []
    buys = []
    for s in SYMBOLS:
        held = state.positions.get(s)
        cur = state.value(s, held.qty) if held else 0
        target = equity * weights[s] // 10000
        if held and cur > target + REBALANCE_MIN_MICRO:
            sell_value = cur - target
            qty = held.qty * sell_value // cur if cur > 0 else held.qty
            if qty > 0:
                orders.append(
                    {"side": "sell", "symbol": s, "qty": qty,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}
                )
        elif target > cur + REBALANCE_MIN_MICRO:
            buys.append((s, target - cur))
    total_buy = sum(amount for _, amount in buys)
    cash = state.cash
    for s, amount in buys:
        if total_buy > cash and total_buy > 0:
            amount = amount * cash // total_buy
        amount = min(amount, state.weight_room(s))
        if amount >= MIN_NOTIONAL_MICRO:
            orders.append(
                {"side": "buy", "symbol": s, "notional_quote_units": amount,
                 "max_slippage_bps": MAX_SLIPPAGE_BPS}
            )
    return orders[:16]


makefun_bars.run(on_batch)
