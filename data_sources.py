"""Market data source abstractions and Binance Spot public API implementation."""

from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import ScreenerConfig


@dataclass
class CandidateSymbol:
    """Metadata for a candidate trading pair in the screening universe."""

    symbol: str
    base_asset: str
    source_tag: str
    last_price: float
    quote_volume: float
    price_change_pct: float


@dataclass
class SymbolKlines:
    """Daily and weekly OHLCV DataFrames for a single symbol."""

    daily: pd.DataFrame
    weekly: pd.DataFrame


class MarketDataSource(ABC):
    """Abstract base class for market data providers (e.g., Binance, yfinance)."""

    @abstractmethod
    def get_candidate_universe(self) -> List[CandidateSymbol]:
        """Return deduplicated candidate symbols with 24h summary metadata."""

    @abstractmethod
    def fetch_all_klines(
        self, candidates: List[CandidateSymbol]
    ) -> Dict[str, SymbolKlines]:
        """Fetch daily and weekly OHLCV klines for each candidate symbol."""


class BinanceSpotDataSource(MarketDataSource):
    """Binance public Spot REST API data source (no API key required)."""

    def __init__(self, config: ScreenerConfig) -> None:
        self.config = config
        self.session = self._build_session()

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        retry = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
        )
        adapter = HTTPAdapter(
            max_retries=retry,
            pool_connections=self.config.max_workers + 4,
            pool_maxsize=self.config.max_workers + 4,
        )
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    def _get_json(self, path: str, params: Optional[dict] = None) -> object:
        url = f"{self.config.binance_base_url}{path}"
        resp = self.session.get(url, params=params, timeout=self.config.request_timeout)
        resp.raise_for_status()
        return resp.json()

    def _is_excluded_base(self, base_asset: str) -> bool:
        if base_asset in self.config.excluded_bases:
            return True
        return any(base_asset.endswith(suffix) for suffix in self.config.leveraged_suffixes)

    def _fetch_trading_usdt_bases(self) -> Dict[str, str]:
        """Map active TRADING USDT symbol -> baseAsset from exchangeInfo."""
        info = self._get_json("/api/v3/exchangeInfo")
        mapping: Dict[str, str] = {}
        for item in info.get("symbols", []):
            if (
                item.get("status") == "TRADING"
                and item.get("quoteAsset") == self.config.quote_asset
                and item.get("isSpotTradingAllowed", True)
            ):
                base = item.get("baseAsset", "")
                if not self._is_excluded_base(base):
                    mapping[item["symbol"]] = base
        return mapping

    def get_candidate_universe(self) -> List[CandidateSymbol]:
        valid_symbols = self._fetch_trading_usdt_bases()
        tickers = self._get_json("/api/v3/ticker/24hr")

        eligible: List[dict] = []
        for t in tickers:
            sym = t.get("symbol", "")
            if sym not in valid_symbols:
                continue
            quote_vol = float(t.get("quoteVolume", 0.0))
            last_price = float(t.get("lastPrice", 0.0))
            if quote_vol <= 0 or last_price <= 0:
                continue
            eligible.append(
                {
                    "symbol": sym,
                    "base_asset": valid_symbols[sym],
                    "last_price": last_price,
                    "quote_volume": quote_vol,
                    "price_change_pct": float(t.get("priceChangePercent", 0.0)),
                }
            )

        top_vol = sorted(eligible, key=lambda x: x["quote_volume"], reverse=True)[
            : self.config.top_volume_n
        ]
        top_gain = sorted(eligible, key=lambda x: x["price_change_pct"], reverse=True)[
            : self.config.top_gainers_n
        ]

        vol_syms = {x["symbol"] for x in top_vol}
        gain_syms = {x["symbol"] for x in top_gain}

        merged: Dict[str, CandidateSymbol] = {}
        for item in top_vol + top_gain:
            sym = item["symbol"]
            if sym in merged:
                continue
            in_vol = sym in vol_syms
            in_gain = sym in gain_syms
            if in_vol and in_gain:
                tag = "成交额+涨幅"
            elif in_vol:
                tag = "成交额Top100"
            else:
                tag = "涨幅Top50"

            merged[sym] = CandidateSymbol(
                symbol=sym,
                base_asset=item["base_asset"],
                source_tag=tag,
                last_price=item["last_price"],
                quote_volume=item["quote_volume"],
                price_change_pct=item["price_change_pct"],
            )

        return list(merged.values())

    def _fetch_klines_df(self, symbol: str, interval: str, limit: int) -> pd.DataFrame:
        raw = self._get_json(
            "/api/v3/klines",
            params={"symbol": symbol, "interval": interval, "limit": limit},
        )
        if not raw:
            return pd.DataFrame()
        cols = [
            "open_time",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "close_time",
            "quote_volume",
            "trades",
            "taker_buy_base",
            "taker_buy_quote",
            "ignore",
        ]
        df = pd.DataFrame(raw, columns=cols)
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = df[col].astype(float)
        df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
        return df[["open_time", "open", "high", "low", "close", "volume"]]

    def _fetch_symbol_pair(self, symbol: str) -> Tuple[str, SymbolKlines]:
        daily = self._fetch_klines_df(symbol, "1d", self.config.daily_kline_limit)
        weekly = self._fetch_klines_df(symbol, "1w", self.config.weekly_kline_limit)
        return symbol, SymbolKlines(daily=daily, weekly=weekly)

    def fetch_all_klines(
        self, candidates: List[CandidateSymbol]
    ) -> Dict[str, SymbolKlines]:
        results: Dict[str, SymbolKlines] = {}
        with ThreadPoolExecutor(max_workers=self.config.max_workers) as executor:
            future_map = {
                executor.submit(self._fetch_symbol_pair, c.symbol): c.symbol
                for c in candidates
            }
            for future in as_completed(future_map):
                sym = future_map[future]
                try:
                    _, klines = future.result()
                    results[sym] = klines
                except Exception:
                    # Skip failed symbols rather than aborting the whole scan.
                    continue
        return results
