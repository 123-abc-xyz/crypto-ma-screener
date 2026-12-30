"""Configuration constants for the MA entanglement market screener."""

from dataclasses import dataclass, field
from typing import FrozenSet


@dataclass(frozen=True)
class ScreenerConfig:
    """Parameters controlling universe construction, filters, and output."""

    # Universe selection
    quote_asset: str = "USDT"
    top_volume_n: int = 100
    top_gainers_n: int = 50
    excluded_bases: FrozenSet[str] = field(
        default_factory=lambda: frozenset(
            {
                "USDC",
                "FDUSD",
                "TUSD",
                "DAI",
                "USDP",
                "BUSD",
                "USDE",
                "PYUSD",
                "USDD",
                "UST",
                "USTC",
                "USD1",
                "BFUSD",
                "RLUSD",
                "SUSD",
                "GUSD",
                "FRAX",
                "LUSD",
                "PAX",
                "EUR",
                "AEUR",
                "EURI",
                "EURS",
                "XUSD",
                "U",
                "USD",
                "USDS",
                "USDG",
                "USDX",
                "USDQ",
                "ZUSD",
            }
        )
    )
    leveraged_suffixes: tuple = ("UP", "DOWN", "BULL", "BEAR")

    # K-line pre-filter & indicator windows
    min_daily_klines: int = 140
    daily_kline_limit: int = 200
    weekly_kline_limit: int = 30
    ma_short: int = 20
    ma_mid: int = 60
    ma_long: int = 120
    weekly_ma_period: int = 20
    atr_period: int = 20

    # Core screening thresholds
    weekly_ma_floor_ratio: float = 0.9
    entanglement_k: float = 2.0

    # Execution
    max_workers: int = 10
    request_timeout: int = 10
    binance_base_url: str = "https://api.binance.com"
