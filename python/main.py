"""Archipelago Trend — vol-targeted long/flat perp bot for predicted-perps-week-01.

Strategy (built for MPPM gamma=10: variance and drawdown are punished hard,
one liquidation scores the floor):
- Universe: BTC/ETH/SOL -PERP.HYPERLIQUID only, long or flat, never short,
  effective leverage far below 1x so liquidation is practically impossible.
- Signal: EMA(12h) vs EMA(48h) on Hyperliquid hourly candles, confirmed by
  the 24h return sign. Long only when both agree up; otherwise flat.
- Sizing: volatility-targeted per symbol (quieter coin, bigger slice),
  clamped 5%-22% of equity each, 55% total cap.
- Risk brake: if equity draws down 6% from its peak, flatten everything and
  pause entries for 12 hours.
Prices: Hyperliquid public API. Orders: predicted.gg paper API,
asset_class="crypto", perp symbols only, tagged mf1.<commit8>.<n>.
Env: CT_API_KEY, RACE_COMMIT8, optional BOT_STATE, POLL_INTERVAL_SEC, ONCE.
Stdlib only.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

UA = "archipelago-trend/1.0"
BASE = os.environ.get("PREDICTED_API_URL") or os.environ.get("CT_API_URL") or "https://api.predicted.gg"
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "").lower()
STATE_PATH = Path(os.environ.get("BOT_STATE", "bot-state-perps.json"))
POLL = max(60, int(os.environ.get("POLL_INTERVAL_SEC", "300")))
SYMBOLS = ["BTC-PERP.HYPERLIQUID", "ETH-PERP.HYPERLIQUID", "SOL-PERP.HYPERLIQUID"]
TOTAL_CAP = 0.55
DRAWDOWN_BRAKE = 0.06
PAUSE_SEC = 12 * 3600


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url: str, payload=None, auth: bool = False):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Accept": "application/json", "Content-Type": "application/json", "User-Agent": UA}
    if auth:
        headers["Authorization"] = f"Bearer {KEY}"
    last: Exception | None = None
    for attempt in range(4):  # predicted.gg/Hyperliquid connections drop often; retry
        req = Request(url, data=data, method="GET" if payload is None else "POST", headers=headers)
        try:
            with urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code} {url}: {exc.read().decode(errors='replace')[:300]}") from exc
        except Exception as exc:  # IncompleteRead / RemoteDisconnected / timeout
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"network failed after retries {url}: {last}")


def api(path: str, payload=None):
    return http_json(BASE.rstrip("/") + path, payload, auth=True)


def load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text())
    except Exception:
        return {"seq": int(time.time()), "peak_equity": 0.0, "pause_until": 0.0}


def save_state(state: dict) -> None:
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE_PATH)


def hourly_closes(coin: str, hours: int = 96) -> list[float]:
    end = int(time.time() * 1000)
    start = end - hours * 3600 * 1000
    candles = http_json(
        "https://api.hyperliquid.xyz/info",
        {"type": "candleSnapshot", "req": {"coin": coin, "interval": "1h", "startTime": start, "endTime": end}},
    )
    return [float(c["c"]) for c in candles if float(c.get("c") or 0) > 0]


def ema(values: list[float], span: int) -> float:
    k = 2 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def signal_and_frac(closes: list[float]) -> tuple[int, float]:
    """(1 long / 0 flat, target equity fraction) from hourly closes."""
    if len(closes) < 50:
        return 0, 0.0
    fast, slow = ema(closes, 12), ema(closes, 48)
    ret24 = closes[-1] / closes[-25] - 1
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 48, len(closes))]
    mean = sum(rets) / len(rets)
    vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets)) or 0.004
    frac = min(0.22, max(0.05, 0.16 * (0.004 / vol)))
    if fast > slow * 1.001 and ret24 > 0:
        return 1, frac
    return 0, 0.0


def place_order(state: dict, symbol: str, side: str, notional: float | None = None, qty: str | None = None) -> bool:
    state["seq"] += 1
    order = {
        "client_order_id": f"mf1.{COMMIT8}.{state['seq']}",
        "symbol": symbol,
        "asset_class": "crypto",
        "side": side,
        "type": "market",
        "time_in_force": "gtc",
    }
    if notional is not None:
        order["notional"] = f"{notional:.2f}"
    if qty is not None:
        order["qty"] = qty
    try:
        accepted = api("/v1/orders", order)
    except Exception as exc:
        log(f"order refused {side} {symbol}: {exc}")
        return False
    receipt = accepted.get("receipt") or {}
    log(f"{side} {symbol} notional={notional} qty={qty} id={order['client_order_id']} order={receipt.get('order_id')}")
    return True


def run_step(state: dict) -> None:
    account = api("/v1/account")
    equity = float(account.get("equity") or 0)
    if equity <= 0:
        raise RuntimeError("equity unavailable")
    positions = {}
    for item in api("/v1/positions").get("items", []):
        positions[item["symbol"]] = (float(item.get("qty") or 0), str(item.get("qty") or "0"))

    state["peak_equity"] = max(state.get("peak_equity", 0.0), equity)
    drawdown = 1 - equity / state["peak_equity"] if state["peak_equity"] else 0.0
    if drawdown >= DRAWDOWN_BRAKE and time.time() >= state.get("pause_until", 0):
        log(f"drawdown brake: dd={drawdown:.2%} flatten + pause 12h")
        state["pause_until"] = time.time() + PAUSE_SEC
        state["peak_equity"] = equity
    paused = time.time() < state.get("pause_until", 0)

    mids = http_json("https://api.hyperliquid.xyz/info", {"type": "allMids"})
    targets: dict[str, float] = {}
    total = 0.0
    for symbol in SYMBOLS:
        coin = symbol.split("-PERP.")[0]
        try:
            sig, frac = signal_and_frac(hourly_closes(coin))
        except Exception as exc:
            log(f"{symbol} signal failed: {exc}")
            sig, frac = 0, 0.0
        if paused:
            sig, frac = 0, 0.0
        frac = min(frac, max(0.0, TOTAL_CAP - total))
        total += frac if sig else 0.0
        targets[symbol] = equity * frac if sig else 0.0
        log(f"{symbol} signal={sig} target={targets[symbol]:.2f}")

    log(f"equity={equity:.2f} peak={state['peak_equity']:.2f} dd={drawdown:.2%} paused={paused}")
    for symbol in SYMBOLS:
        coin = symbol.split("-PERP.")[0]
        price = float(mids.get(coin) or 0)
        if price <= 0:
            continue
        qty, qty_text = positions.get(symbol, (0.0, "0"))
        current = qty * price
        delta = targets[symbol] - current
        if abs(delta) < equity * 0.02:
            continue
        if delta > 0:
            place_order(state, symbol, "buy", notional=min(delta, equity * 0.25))
        elif targets[symbol] == 0 and qty > 0:
            place_order(state, symbol, "sell", qty=qty_text)
        elif qty > 0:
            sell_qty = math.floor(min(qty, abs(delta) / price) * 10000) / 10000
            if sell_qty > 0:
                place_order(state, symbol, "sell", qty=f"{sell_qty:.4f}")
    save_state(state)


def main() -> int:
    if not KEY or not re.fullmatch(r"[0-9a-f]{8}", COMMIT8):
        print("CT_API_KEY and RACE_COMMIT8 (8 hex) required", file=sys.stderr)
        return 2
    state = load_state()
    log(f"Archipelago Trend starting commit8={COMMIT8} poll={POLL}s")
    while True:
        try:
            run_step(state)
        except Exception as exc:
            log(f"cycle error: {exc}")
        if os.environ.get("ONCE") == "1":
            break
        time.sleep(POLL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
