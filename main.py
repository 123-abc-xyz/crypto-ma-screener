"""CLI entry point for the daily crypto MA entanglement screener."""

import argparse
import csv
import datetime as dt
import unicodedata
from typing import List

from config import ScreenerConfig
from data_sources import BinanceSpotDataSource
from indicators import ScreenedTarget, screen_market


def _display_width(text: str) -> int:
    """Calculate terminal display width accounting for wide CJK characters."""
    width = 0
    for ch in text:
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def _pad(text: str, target_width: int, align: str = "left") -> str:
    pad_len = max(0, target_width - _display_width(text))
    if align == "right":
        return " " * pad_len + text
    return text + " " * pad_len


def _format_price(price: float) -> str:
    if price >= 1000:
        return f"{price:,.2f}"
    if price >= 1:
        return f"{price:.4f}"
    if price >= 0.01:
        return f"{price:.5f}"
    return f"{price:.8f}"


def print_results_table(results: List[ScreenedTarget], config: ScreenerConfig) -> None:
    """Print the screened targets as an aligned console table."""
    if not results:
        print("\n未筛选出符合当前条件的标的。")
        return

    headers = [
        ("序号", "right"),
        ("币种", "left"),
        ("来源榜单", "left"),
        ("当前价(USDT)", "right"),
        ("周线偏离度", "right"),
        ("缠绕度(ATR倍数)", "right"),
        ("24H涨跌幅", "right"),
        ("相对均线位置", "left"),
    ]

    rows = []
    for idx, item in enumerate(results, start=1):
        rows.append(
            [
                str(idx),
                item.symbol,
                item.source_tag,
                _format_price(item.current_price),
                f"{item.weekly_deviation_pct:+.2f}%",
                f"{item.entanglement_atr:.2f}x",
                f"{item.price_change_pct:+.2f}%",
                item.ma_position,
            ]
        )

    col_widths = []
    for col_idx, (title, _) in enumerate(headers):
        max_w = _display_width(title)
        for row in rows:
            max_w = max(max_w, _display_width(row[col_idx]))
        col_widths.append(max_w + 2)

    header_line = " ".join(
        _pad(title, col_widths[i], align) for i, (title, align) in enumerate(headers)
    )
    sep_line = "-" * _display_width(header_line)

    print(f"\n=== 筛选结果（共 {len(results)} 个标的，k <= {config.entanglement_k}，按缠绕度升序）===")
    print(sep_line)
    print(header_line)
    print(sep_line)
    for row in rows:
        print(
            " ".join(
                _pad(row[i], col_widths[i], headers[i][1]) for i in range(len(headers))
            )
        )
    print(sep_line)


def export_csv(results: List[ScreenedTarget], filepath: str) -> None:
    """Export screened results to a UTF-8 CSV file."""
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "币种",
                "基础资产",
                "来源榜单",
                "当前价(USDT)",
                "周线MA20",
                "周线偏离度(%)",
                "缠绕度(ATR倍数)",
                "24H涨跌幅(%)",
                "相对均线位置",
                "24H成交额(USDT)",
            ]
        )
        for item in results:
            writer.writerow(
                [
                    item.symbol,
                    item.base_asset,
                    item.source_tag,
                    item.current_price,
                    round(item.weekly_ma20, 8),
                    round(item.weekly_deviation_pct, 2),
                    round(item.entanglement_atr, 4),
                    round(item.price_change_pct, 2),
                    item.ma_position,
                    round(item.quote_volume, 2),
                ]
            )
    print(f"已导出 CSV：{filepath}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Binance 现货均线缠绕筛选器（大周期不深跌 + 日线三均线粘合）"
    )
    parser.add_argument(
        "--k",
        type=float,
        default=2.0,
        help="均线缠绕度阈值（ATR 倍数，默认 2.0）",
    )
    parser.add_argument(
        "--top-volume",
        type=int,
        default=100,
        help="24H 成交额排名前 N（默认 100）",
    )
    parser.add_argument(
        "--top-gainers",
        type=int,
        default=50,
        help="24H 涨幅排名前 N（默认 50）",
    )
    parser.add_argument(
        "--min-days",
        type=int,
        default=140,
        help="最小日线 K 线数量（默认 140）",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=10,
        help="并发拉取 K 线线程数（默认 10）",
    )
    parser.add_argument(
        "--csv",
        type=str,
        default="",
        help="可选：导出结果到指定 CSV 文件路径",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = ScreenerConfig(
        entanglement_k=args.k,
        top_volume_n=args.top_volume,
        top_gainers_n=args.top_gainers,
        min_daily_klines=args.min_days,
        max_workers=args.workers,
    )

    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now_str}] 开始拉取 Binance 现货 USDT 标的池...")

    source = BinanceSpotDataSource(config)
    candidates = source.get_candidate_universe()
    print(f"标的池构建完成：去重后共 {len(candidates)} 个候选交易对，正在并发拉取日线与周线 K 线...")

    klines_map = source.fetch_all_klines(candidates)
    print(f"K 线拉取完成：成功获取 {len(klines_map)}/{len(candidates)} 个交易对数据，正在筛选...")

    results = screen_market(candidates, klines_map, config)
    print_results_table(results, config)

    if args.csv and results:
        export_csv(results, args.csv)


if __name__ == "__main__":
    main()
