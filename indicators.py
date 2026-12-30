"""Technical indicator calculation and MA entanglement screening logic."""

from dataclasses import dataclass
from typing import Dict, List, Optional

import pandas as pd

from config import ScreenerConfig
from data_sources import CandidateSymbol, SymbolKlines


@dataclass
class ScreenedTarget:
    """Screening result for a single symbol that passed all filters."""

    symbol: str
    base_asset: str
    source_tag: str
    current_price: float
    weekly_ma20: float
    ma20: float
    ma60: float
    ma120: float
    atr20: float
    weekly_deviation_pct: float
    entanglement_atr: float
    price_change_pct: float
    ma_position: str
    quote_volume: float


def compute_atr_sma(daily_df: pd.DataFrame, period: int) -> Optional[float]:
    """Compute the latest ATR(period) using Simple Moving Average of True Range."""
    if len(daily_df) < period + 1:
        return None
    high = daily_df["high"]
    low = daily_df["low"]
    prev_close = daily_df["close"].shift(1)

    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    atr_series = tr.rolling(window=period).mean()
    latest_atr = atr_series.iloc[-1]
    if pd.isna(latest_atr) or latest_atr <= 0:
        return None
    return float(latest_atr)


def evaluate_candidate(
    candidate: CandidateSymbol,
    klines: SymbolKlines,
    config: ScreenerConfig,
) -> Optional[ScreenedTarget]:
    """Evaluate a candidate against pre-filters and core screening rules."""
    daily = klines.daily
    weekly = klines.weekly

    if len(daily) < config.min_daily_klines:
        return None
    if len(weekly) < config.weekly_ma_period:
        return None

    latest_close = float(daily["close"].iloc[-1])
    if latest_close <= 0:
        return None

    weekly_ma20 = float(weekly["close"].rolling(window=config.weekly_ma_period).mean().iloc[-1])
    if pd.isna(weekly_ma20) or weekly_ma20 <= 0:
        return None

    # Rule 1: Big-cycle floor (no deep breakdown below weekly MA20 * 0.9)
    if latest_close < weekly_ma20 * config.weekly_ma_floor_ratio:
        return None

    ma20 = float(daily["close"].rolling(window=config.ma_short).mean().iloc[-1])
    ma60 = float(daily["close"].rolling(window=config.ma_mid).mean().iloc[-1])
    ma120 = float(daily["close"].rolling(window=config.ma_long).mean().iloc[-1])
    if any(pd.isna(v) for v in (ma20, ma60, ma120)):
        return None

    atr20 = compute_atr_sma(daily, config.atr_period)
    if atr20 is None:
        return None

    ma_max = max(ma20, ma60, ma120)
    ma_min = min(ma20, ma60, ma120)
    entanglement_atr = (ma_max - ma_min) / atr20

    # Rule 2: Daily triple-MA entanglement within k * ATR(20)
    if entanglement_atr > config.entanglement_k:
        return None

    if latest_close > ma_max:
        ma_pos = "均线之上"
    elif latest_close < ma_min:
        ma_pos = "均线之下"
    else:
        ma_pos = "均线之间"

    weekly_dev_pct = (latest_close - weekly_ma20) / weekly_ma20 * 100.0

    return ScreenedTarget(
        symbol=candidate.symbol,
        base_asset=candidate.base_asset,
        source_tag=candidate.source_tag,
        current_price=latest_close,
        weekly_ma20=weekly_ma20,
        ma20=ma20,
        ma60=ma60,
        ma120=ma120,
        atr20=atr20,
        weekly_deviation_pct=weekly_dev_pct,
        entanglement_atr=entanglement_atr,
        price_change_pct=candidate.price_change_pct,
        ma_position=ma_pos,
        quote_volume=candidate.quote_volume,
    )


def screen_market(
    candidates: List[CandidateSymbol],
    klines_map: Dict[str, SymbolKlines],
    config: ScreenerConfig,
) -> List[ScreenedTarget]:
    """Run screening across all candidates and sort by entanglement_atr ascending."""
    passed: List[ScreenedTarget] = []
    for cand in candidates:
        klines = klines_map.get(cand.symbol)
        if klines is None:
            continue
        res = evaluate_candidate(cand, klines, config)
        if res is not None:
            passed.append(res)

    passed.sort(key=lambda r: r.entanglement_atr)
    return passed
