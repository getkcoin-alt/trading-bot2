# Trading Bot 2

An advanced algorithmic trading bot for cryptocurrency markets with enhanced strategies and risk management capabilities.

## Overview

Trading Bot 2 is a sophisticated trading system designed for automated cryptocurrency trading on major exchanges like Binance. It features multiple trading strategies, advanced risk management, and real-time market analysis.

## Features

- **Multiple Trading Strategies** - Trend following, mean reversion, grid trading, and more
- **Real-time Market Data** - Live price feeds and technical indicators
- **Advanced Risk Management** - Position sizing, stop-loss, take-profit automation
- **Portfolio Management** - Track multiple trading pairs simultaneously
- **Performance Analytics** - Detailed P&L tracking and statistics
- **Alert System** - Notifications for important trading events
- **Backtesting** - Test strategies on historical data

## Technology Stack

- **Language:** Python
- **Exchange APIs:** Binance, Bybit, Kucoin (extensible)
- **Data Processing:** Pandas, NumPy
- **Visualization:** Matplotlib, Plotly
- **Database:** SQLite / PostgreSQL

## Getting Started

### Prerequisites

- Python 3.8+
- pip or conda
- Exchange API credentials
- Internet connection for live trading

### Installation

```bash
# Clone the repository
git clone https://github.com/getkcoin-alt/trading-bot2.git
cd trading-bot2

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### Configuration

Create a `.env` file with your credentials:

```
EXCHANGE=binance
API_KEY=your_api_key
API_SECRET=your_api_secret
MODE=testnet  # Use testnet first!
```

### Running the Bot

```bash
# Start in simulation mode (no real trades)
python bot.py --mode simulate

# Backtest a strategy
python bot.py --backtest --strategy trend_following --days 30

# Live trading (caution!)
python bot.py --mode live
```

## Project Structure

```
trading-bot2/
├── bot.py              # Main application entry
├── config/
│   ├── strategies.json # Strategy configurations
│   └── settings.json   # General settings
├── strategies/         # Strategy implementations
├── core/
│   ├── engine.py      # Trading engine
│   ├── risk.py        # Risk management
│   ├── analyzer.py    # Market analysis
│   └── logger.py      # Logging
├── exchange/          # Exchange integrations
├── data/              # Historical data
├── backtest/          # Backtesting framework
└── requirements.txt
```

## Supported Trading Strategies

### 1. Trend Following
- Follows market trends using EMA crossovers
- Good for strong directional markets
- Parameters: Fast EMA, Slow EMA, Stop Loss %

### 2. Mean Reversion
- Buys oversold, sells overbought
- Works best in ranging markets
- Parameters: RSI threshold, Bollinger Bands width

### 3. Grid Trading
- Places orders in a grid pattern
- Profits from volatility
- Parameters: Grid size, Position size, Price range

### 4. Momentum
- Trades on momentum breakouts
- Catches big moves
- Parameters: Momentum threshold, Hold period

## Risk Management

The bot implements multiple layers of risk control:

```
Position Sizing (Kelly Criterion)
        ↓
Stop-Loss Protection (Hard limit)
        ↓
Take-Profit Targets (Automatic)
        ↓
Daily Loss Limit (Circuit breaker)
        ↓
Volatility Adjustment (Dynamic)
```

### Configuration

```python
RISK_CONFIG = {
    'max_position_size': 0.02,      # 2% per trade
    'stop_loss_percent': 2.0,       # 2% stop loss
    'take_profit_percent': 5.0,     # 5% take profit
    'daily_loss_limit': 0.05,       # 5% daily max loss
    'max_concurrent_trades': 5      # Max open positions
}
```

## Performance Metrics

- **Sharpe Ratio** - Risk-adjusted returns
- **Win Rate** - Percentage of winning trades
- **Profit Factor** - Gross profit / Gross loss
- **Max Drawdown** - Largest peak-to-trough decline
- **ROI** - Return on investment

## Backtesting

```bash
# Backtest with default parameters
python bot.py --backtest --pair BTCUSDT --days 90

# Backtest with custom parameters
python bot.py --backtest --pair ETHUSDT --strategy trend_following \
  --fast-ema 12 --slow-ema 26 --stop-loss 2.5

# Generate report
python bot.py --backtest --pair BTCUSDT --report
```

## Live Trading

⚠️ **IMPORTANT WARNINGS:**

1. **Start with Testnet** - Always test on testnet first
2. **Small Position Sizes** - Begin with minimal capital
3. **Monitor Regularly** - Check bot status frequently
4. **Emergency Stops** - Have manual kill-switch ready
5. **Understand Risks** - Trading crypto is high-risk

### Starting Live Trading

```bash
# 1. Backtest thoroughly
python bot.py --backtest --strategy your_strategy --days 90

# 2. Paper trade on testnet
python bot.py --mode paper

# 3. Small live trading
python bot.py --mode live --position-size 0.001

# 4. Monitor performance
python bot.py --monitor
```

## Troubleshooting

### Bot won't connect to exchange

```bash
# Verify API credentials
python scripts/test_api.py

# Check internet connection
ping exchange-api.com

# Review logs
tail -f logs/bot.log
```

### Unexpected trades being placed

- Check strategy parameters
- Review market conditions
- Verify stop-loss settings
- Check balance availability

### Performance degradation

```bash
# Clear old data
python scripts/cleanup.py

# Optimize database
python scripts/optimize_db.py

# Check system resources
top  # On Mac/Linux
```

## API Reference

See `docs/API.md` for detailed documentation.

## Contributing

Contributions welcome! Areas for improvement:
- New trading strategies
- Additional exchange integrations
- Improved backtesting accuracy
- Machine learning models
- Performance optimizations

## License

All rights reserved

---

**Trade Smart, Manage Risk, Profit Systematically 📈**

⚠️ **Disclaimer:** Cryptocurrency trading involves substantial risk of loss. This bot is a tool for automation only. Past performance does not guarantee future results. Trade at your own risk.
