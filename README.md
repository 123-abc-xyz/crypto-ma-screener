# 均线缠绕交易标的筛选器

每日从 Binance 公开现货行情接口自动筛选符合 **「大周期不深跌 + 日线三均线粘合」** 特征的高流动性/强势加密货币标的。

## 筛选规则

1. **标的池构建**：
   - 24H 成交额（`quoteVolume`）前 100 的 USDT 现货交易对
   - 24H 涨幅（`priceChangePercent`）前 50 的 USDT 现货交易对
   - 两者取并集并去重，仅保留正常交易中（`TRADING`）的标的，剔除稳定币及杠杆代币（`UP/DOWN/BULL/BEAR`）
2. **前置过滤**：
   - 日线 K 线数量 ≥ 140 根，周线 K 线数量 ≥ 20 根
3. **核心筛选条件（同时满足，均包含当前最新价格/K线）**：
   - **大周期位置**：`最新收盘价 >= 周线 MA20 × 0.9`
   - **日线均线缠绕**：`(max(MA20, MA60, MA120) - min(MA20, MA60, MA120)) / ATR(20) <= k`（默认 `k = 2.0`，其中 `ATR(20)` 采用 `TR` 的 `SMA(20)`）

## 快速开始

### 方式一：纯前端页面（推荐，无需启动后端）
直接用浏览器双击打开 [index.html](index.html)，页面会直接请求 Binance 公开行情接口并完成实时计算与筛选（支持参数调整、搜索过滤、列排序、指标明细弹窗与导出 CSV）。

### 方式二：命令行脚本
```bash
pip install -r requirements.txt
python3 main.py
```

### 常用参数

```bash
# 调整缠绕度阈值 k 为 1.5，并导出 CSV
python3 main.py --k 1.5 --csv results.csv

# 查看所有参数
python3 main.py --help
```

## 项目结构

- [config.py](config.py)：筛选阈值、稳定币剔除列表、请求并发等配置
- [data_sources.py](data_sources.py)：数据源抽象基类 `MarketDataSource` 与 `BinanceSpotDataSource`（后续扩展美股可在此新增 `YFinanceDataSource`）
- [indicators.py](indicators.py)：均线、SMA 口径 `ATR(20)` 及筛选逻辑
- [main.py](main.py)：命令行入口、中文对齐表格输出与 CSV 导出
