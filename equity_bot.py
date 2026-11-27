import yfinance as yf
import pandas as pd
import numpy as np
import requests
import json
import os
import time
import urllib.request
import ssl
from datetime import datetime, timedelta, timezone

# ==================== ਕ੍ਰੈਡੈਂਸ਼ੀਅਲਜ਼ ====================
BOT_TOKEN = os.environ.get("BOT_TOKEN")
CHAT_ID = os.environ.get("CHAT_ID")
GIST_ID = os.environ.get("GIST_ID")
GIST_TOKEN = os.environ.get("GIST_TOKEN")

# ==================== A+ SNIPER SETTINGS ====================
MAX_TRADES_PER_DAY = 2        # ਦਿਨ ਵਿੱਚ ਵੱਧ ਤੋਂ ਵੱਧ 2 A+ ਟ੍ਰੇਡ
MAX_OPEN_POSITIONS = 2        # ਇੱਕੋ ਸਮੇਂ ਵੱਧ ਤੋਂ ਵੱਧ 2 ਖੁੱਲ੍ਹੇ ਟ੍ਰੇਡ
MIN_RVOL = 1.5                # 20-ਬਾਰ ਔਸਤ ਨਾਲੋਂ ਘੱਟੋ-ਘੱਟ 1.5x ਵਾਲੀਅਮ
MIN_BODY_RATIO = 0.50         # ਕੈਂਡਲ ਦੀ Body ਘੱਟੋ-ਘੱਟ 50% ਹੋਵੇ
RISK_REWARD_RATIO = 2.5       # A+ 1:2.5 Risk-Reward (ATR ਅਧਾਰਿਤ)
ATR_SL_MULT = 1.5             # 1.5x ATR(14) Stop Loss

# Nifty 50 ਲਿਕੁਇਡ ਸਟਾਕਸ
WATCHLIST = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS",
    "SBIN.NS", "TATAMOTORS.NS", "TATASTEEL.NS", "M&M.NS", "MARUTI.NS",
    "AXISBANK.NS", "KOTAKBANK.NS", "BHARTIARTL.NS", "ITC.NS", "LT.NS",
    "SUNPHARMA.NS", "NTPC.NS", "POWERGRID.NS", "TITAN.NS", "BAJFINANCE.NS",
    "ASIANPAINT.NS", "HINDUNILVR.NS", "ULTRACEMCO.NS", "WIPRO.NS", "HCLTECH.NS",
    "TECHM.NS", "ADANIENT.NS", "ADANIPORTS.NS", "COALINDIA.NS", "ONGC.NS",
    "BPCL.NS", "GRASIM.NS", "JSWSTEEL.NS", "HINDALCO.NS", "DRREDDY.NS",
    "CIPLA.NS", "DIVISLAB.NS", "NESTLEIND.NS", "BRITANNIA.NS", "EICHERMOT.NS",
    "HEROMOTOCO.NS", "BAJAJ-AUTO.NS", "INDUSINDBK.NS", "APOLLOHOSP.NS", "TATACONSUM.NS",
    "BAJAJFINSV.NS", "SHRIRAMFIN.NS", "LTIM.NS", "BEL.NS", "TRENT.NS"
]


def get_ist_time():
    return datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)


def send_telegram(text):
    if not BOT_TOKEN or not CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    data = json.dumps({"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"}).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        urllib.request.urlopen(req, context=ctx, timeout=10)
    except Exception as e:
        print(f"Telegram Error: {e}", flush=True)


# ==================== GIST ਹੈਂਡਲਿੰਗ ====================
def load_trades():
    if not GIST_ID or not GIST_TOKEN:
        return {"active": [], "history": []}
    headers = {"Authorization": f"token {GIST_TOKEN}"}
    try:
        res = requests.get(f"https://api.github.com/gists/{GIST_ID}", headers=headers, timeout=15)
        if res.status_code == 200:
            return json.loads(res.json()['files']['intraday_trades.json']['content'])
    except Exception:
        pass
    return {"active": [], "history": []}


def save_trades(trades):
    if not GIST_ID or not GIST_TOKEN:
        return
    headers = {"Authorization": f"token {GIST_TOKEN}"}
    payload = {"files": {"intraday_trades.json": {"content": json.dumps(trades, indent=4)}}}
    for attempt in range(5):
        try:
            r = requests.patch(f"https://api.github.com/gists/{GIST_ID}", headers=headers, json=payload, timeout=20)
            r.raise_for_status()
            break
        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 409:
                wait_time = 2 ** (attempt + 1)
                time.sleep(wait_time)
            else:
                print(f"Gist save error: {e}", flush=True)
                break
        except Exception as e:
            print(f"Gist error: {e}", flush=True)
            break


# ==================== ਡੇਟਾ ਫੈਚਿੰਗ (5-DAY WARMUP + NIFTY REGIME) ====================
def fetch_batch_data(tickers, interval="5m"):
    """5 ਦਿਨਾਂ ਦਾ ਡਾਟਾ ਲਵੋ ਤਾਂ ਜੋ 9:30 AM 'ਤੇ ਹੀ EMA21 ਅਤੇ ATR ਪੂਰੀ ਤਰ੍ਹਾਂ ਤਿਆਰ ਹੋਣ"""
    try:
        return yf.download(tickers, period="5d", interval=interval, progress=False, group_by='ticker', threads=True)
    except Exception as e:
        print(f"Batch Download Error ({interval}): {e}", flush=True)
        return None


def is_nifty_bullish():
    """Market Regime Filter: Nifty 50 15m 'ਤੇ 21-EMA ਤੋਂ ਉੱਪਰ ਹੋਵੇ"""
    try:
        nifty = yf.download("^NSEI", period="5d", interval="15m", progress=False)
        if nifty is None or len(nifty) < 25:
            return True, "Nifty Data N/A"
        if isinstance(nifty.columns, pd.MultiIndex):
            nifty.columns = nifty.columns.get_level_values(0)
        nifty = nifty.dropna()
        ema21 = nifty['Close'].ewm(span=21, adjust=False).mean()
        c_close = float(nifty['Close'].iloc[-2])
        c_ema = float(ema21.iloc[-2])
        return (c_close > c_ema), f"Nifty {c_close:.1f} vs 21EMA {c_ema:.1f}"
    except Exception:
        return True, "Nifty Check Skipped"


def process_stock_data(df_ticker):
    if df_ticker is None or df_ticker.empty or len(df_ticker) < 25:
        return None
    df = df_ticker.copy()

    # 1. Daily-Reset Session VWAP
    df['Date'] = df.index.date
    df['Typical'] = (df['High'] + df['Low'] + df['Close']) / 3.0
    df['TP_Vol'] = df['Typical'] * df['Volume']
    cum_tp_vol = df.groupby('Date')['TP_Vol'].cumsum()
    cum_vol = df.groupby('Date')['Volume'].cumsum()
    df['VWAP'] = np.where(cum_vol > 0, cum_tp_vol / cum_vol, df['Close'])

    # 2. Stacked EMAs (9 & 21)
    df['EMA9'] = df['Close'].ewm(span=9, adjust=False).mean()
    df['EMA21'] = df['Close'].ewm(span=21, adjust=False).mean()

    # 3. Wilder's RSI (14)
    delta = df['Close'].diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df['RSI'] = 100 - (100 / (1 + rs))

    # 4. ATR (14) & Relative Volume (RVOL) + 10-Bar Breakout High
    prev_close = df['Close'].shift(1)
    tr = pd.concat([
        df['High'] - df['Low'],
        (df['High'] - prev_close).abs(),
        (df['Low'] - prev_close).abs()
    ], axis=1).max(axis=1)
    df['ATR'] = tr.ewm(alpha=1/14, adjust=False).mean()
    df['Vol_SMA20'] = df['Volume'].shift(1).rolling(20).mean()
    df['High_10_Prior'] = df['High'].shift(1).rolling(10).max()

    return df


# ==================== ਟ੍ਰੇਡ ਟ੍ਰੈਕਿੰਗ (NO DOUBLE DOWNLOAD) ====================
def check_trades(trades, df_5m_all, now):
    if not trades["active"]:
        return trades
    remaining = []
    is_eod = (now.hour > 14) or (now.hour == 14 and now.minute >= 55)

    for t in trades["active"]:
        symbol = t["symbol"]
        if df_5m_all is None or symbol not in df_5m_all.columns.levels[0]:
            remaining.append(t)
            continue

        df = df_5m_all[symbol].dropna()
        if df.empty:
            remaining.append(t)
            continue

        curr_price = float(df['Close'].iloc[-1])
        bar_high = float(df['High'].iloc[-1])
        bar_low = float(df['Low'].iloc[-1])

        status = None
        exit_price = curr_price
        if bar_low <= t["sl"]:
            status = "SL_HIT ❌"
            exit_price = t["sl"]
        elif bar_high >= t["target"]:
            status = "TARGET_HIT ✅"
            exit_price = t["target"]
        elif is_eod:
            status = "EOD_EXIT ⏰"
            exit_price = curr_price

        if status:
            t["status"] = status
            t["exit_price"] = round(exit_price, 2)
            t["pnl_pct"] = round(((exit_price - t["entry"]) / t["entry"]) * 100, 2)
            trades["history"].append(t)
            emoji = "✅" if "TARGET" in status else ("❌" if "SL" in status else "⏰")
            send_telegram(
                f"{emoji} <b>{symbol} ਟ੍ਰੇਡ ਬੰਦ</b>\n"
                f"Status: <b>{status}</b>\n"
                f"Entry: ₹{t['entry']:.2f} | Exit: ₹{exit_price:.2f} (<b>{t['pnl_pct']:+.2f}%</b>)"
            )
        else:
            remaining.append(t)

    trades["active"] = remaining
    return trades


def is_sniper_window(now):
    """ਸਿਰਫ਼ A+ ਸਮਾਂ: 09:35–11:15 AM ਅਤੇ 13:30–14:30 PM (Lunch Chop ਤੋਂ ਬਚੋ)"""
    t = now.time()
    morning = datetime.strptime("09:35", "%H:%M").time() <= t <= datetime.strptime("11:15", "%H:%M").time()
    afternoon = datetime.strptime("13:30", "%H:%M").time() <= t <= datetime.strptime("14:30", "%H:%M").time()
    return morning or afternoon


# ==================== ਮੁੱਖ ਲੂਪ ====================
def main():
    now = get_ist_time()
    if now.weekday() >= 5:
        send_telegram("📴 <b>LowriX A+ Sniper:</b> ਅੱਜ ਵੀਕੈਂਡ ਹੈ, ਬੋਟ ਬੰਦ ਹੈ।")
        return

    if now.hour >= 15 or (now.hour == 14 and now.minute >= 55):
        send_telegram("⏰ <b>LowriX A+ Sniper:</b> ਮਾਰਕੀਟ ਬੰਦ ਹੋ ਗਈ ਹੈ।")
        return

    send_telegram(
        f"🎯 <b>LowriX A+ Equity Sniper V3 ਚਾਲੂ</b>\n"
        f"• Universe: Nifty 50 ({len(WATCHLIST)} ਸਟਾਕਸ)\n"
        f"• Windows: <code>09:35–11:15</code> | <code>13:30–14:30</code>\n"
        f"• Max Trades/Day: <code>{MAX_TRADES_PER_DAY}</code> (ਸਿਰਫ਼ A+ ਕੁਆਲਿਟੀ)"
    )

    trades = load_trades()
    signals_today_flag = False

    while True:
        now = get_ist_time()
        today_str = now.strftime("%Y-%m-%d")

        # 1. ਹਮੇਸ਼ਾ 5m ਡਾਟਾ ਇੱਕੋ ਵਾਰ ਡਾਊਨਲੋਡ ਕਰੋ
        df_5m_all = fetch_batch_data(WATCHLIST, "5m")

        # 2. 14:55 PM 'ਤੇ ਸਾਰੇ Active ਟ੍ਰੇਡ ਬੰਦ ਕਰਕੇ ਸੇਵ ਕਰੋ ਅਤੇ ਬੰਦ ਹੋ ਜਾਓ
        if now.hour >= 15 or (now.hour == 14 and now.minute >= 55):
            trades = check_trades(trades, df_5m_all, now)
            save_trades(trades)
            print("ਇੰਟਰਾਡੇ ਸੈਸ਼ਨ ਖਤਮ ਹੋ ਗਿਆ (2:55 PM)।", flush=True)
            break

        if now.hour == 9 and now.minute < 35:
            time.sleep(60)
            continue

        # 3. ਚੱਲ ਰਹੇ ਟ੍ਰੇਡ ਚੈੱਕ ਕਰੋ
        trades = check_trades(trades, df_5m_all, now)

        # ਗਿਣੋ ਕਿ ਅੱਜ ਕਿੰਨੇ ਟ੍ਰੇਡ ਪਹਿਲਾਂ ਹੀ ਹੋ ਚੁੱਕੇ ਹਨ
        today_history = [h for h in trades["history"] if h["time"].startswith(today_str)]
        total_today = len(trades["active"]) + len(today_history)

        # 4. ਸਿਰਫ਼ A+ ਵਿੰਡੋ + Max Limits + Nifty Regime ਪਾਸ ਹੋਣ 'ਤੇ ਹੀ ਨਵੇਂ ਟ੍ਰੇਡ ਲੱਭੋ
        if is_sniper_window(now) and len(trades["active"]) < MAX_OPEN_POSITIONS and total_today < MAX_TRADES_PER_DAY:
            nifty_ok, nifty_note = is_nifty_bullish()
            if not nifty_ok:
                print(f"[{now.strftime('%H:%M')}] Market Regime Bearish ({nifty_note}). Skipping BUY scan.", flush=True)
            else:
                df_15m_all = fetch_batch_data(WATCHLIST, "15m")
                candidates = []

                if df_5m_all is not None and df_15m_all is not None:
                    for ticker in WATCHLIST:
                        if any(t["symbol"] == ticker for t in trades["active"]):
                            continue
                        if any(h["symbol"] == ticker for h in today_history):
                            continue

                        if ticker not in df_15m_all.columns.levels[0] or ticker not in df_5m_all.columns.levels[0]:
                            continue

                        df_15m = process_stock_data(df_15m_all[ticker].dropna())
                        df_5m = process_stock_data(df_5m_all[ticker].dropna())
                        if df_15m is None or df_5m is None or len(df_15m) < 22 or len(df_5m) < 22:
                            continue

                        # Closed Candles (iloc[-2]) ਵਰਤੋ
                        c15 = df_15m.iloc[-2]
                        c5 = df_5m.iloc[-2]

                        # Layer 1: 15m HTF Strong Uptrend (Close > EMA9 > EMA21 & RSI >= 55)
                        htf_a_plus = (
                            float(c15['Close']) > float(c15['EMA9']) > float(c15['EMA21'])
                            and float(c15['RSI']) >= 55.0
                        )
                        if not htf_a_plus:
                            continue

                        # Layer 2: 5m VWAP + Stacked EMA + RSI Sweet Spot (55-72)
                        c5_close = float(c5['Close'])
                        c5_open = float(c5['Open'])
                        c5_high = float(c5['High'])
                        c5_low = float(c5['Low'])
                        c5_rsi = float(c5['RSI'])

                        if not (
                            c5_close > float(c5['VWAP'])
                            and c5_close > float(c5['EMA9']) > float(c5['EMA21'])
                            and 55.0 <= c5_rsi <= 72.0
                        ):
                            continue

                        # Layer 3: Fresh Breakout + Volume Surge (RVOL >= 1.5x)
                        vol_sma = float(c5['Vol_SMA20']) if pd.notna(c5['Vol_SMA20']) and c5['Vol_SMA20'] > 0 else 0
                        if vol_sma == 0:
                            continue
                        rvol = float(c5['Volume']) / vol_sma
                        if rvol < MIN_RVOL or c5_close <= float(c5['High_10_Prior']):
                            continue

                        # Layer 4: Solid Bullish Candle (50%+ Body & Close in top 30%)
                        c_range = c5_high - c5_low
                        if c_range <= 0:
                            continue
                        body_ratio = (c5_close - c5_open) / c_range
                        if body_ratio < MIN_BODY_RATIO or (c5_high - c5_close) > (0.30 * c_range):
                            continue

                        # Layer 5: Dynamic ATR Stop Loss & 1:2.5 Target
                        atr5 = float(c5['ATR'])
                        risk_pts = max(ATR_SL_MULT * atr5, c5_close * 0.005)
                        risk_pts = min(risk_pts, c5_close * 0.012)  # Max 1.2% risk cap

                        score = rvol * body_ratio  # Best A+ Stock Ranker
                        candidates.append({
                            "symbol": ticker,
                            "entry": round(c5_close, 2),
                            "sl": round(c5_close - risk_pts, 2),
                            "target": round(c5_close + (risk_pts * RISK_REWARD_RATIO), 2),
                            "risk_pct": round((risk_pts / c5_close) * 100, 2),
                            "rvol": round(rvol, 2),
                            "rsi": round(c5_rsi, 1),
                            "body_pct": int(body_ratio * 100),
                            "score": score,
                            "nifty_note": nifty_note
                        })

                # ਸਿਰਫ਼ ਸਭ ਤੋਂ ਵਧੀਆ #1 ਰੈਂਕ ਵਾਲਾ A+ ਸਟਾਕ ਚੁਣੋ
                if candidates:
                    best = sorted(candidates, key=lambda x: x["score"], reverse=True)[0]
                    trade = {
                        "symbol": best["symbol"],
                        "entry": best["entry"],
                        "sl": best["sl"],
                        "target": best["target"],
                        "time": now.strftime("%Y-%m-%d %H:%M")
                    }
                    trades["active"].append(trade)
                    signals_today_flag = True

                    msg = (
                        f"🔥 <b>A+ SNIPER BUY SIGNAL</b> 🔥\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"📊 <b>Stock:</b> <code>{best['symbol']}</code>\n"
                        f"💰 <b>Entry:</b> ₹{best['entry']:.2f}\n"
                        f"🛑 <b>SL (ATR):</b> ₹{best['sl']:.2f} (-{best['risk_pct']}%)\n"
                        f"🎯 <b>Target (1:{RISK_REWARD_RATIO}):</b> ₹{best['target']:.2f} (+{round(best['risk_pct']*RISK_REWARD_RATIO, 2)}%)\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"⚡ <b>Quality Metrics:</b>\n"
                        f"• Volume Surge: <b>{best['rvol']}x</b> | Body: <b>{best['body_pct']}%</b>\n"
                        f"• 5m RSI: <b>{best['rsi']}</b> | {best['nifty_note']}\n"
                        f"⏰ ਸਮਾਂ: {now.strftime('%H:%M')} IST"
                    )
                    send_telegram(msg)

        save_trades(trades)
        time.sleep(300)

    if not signals_today_flag:
        send_telegram("📊 <b>LowriX A+ Sniper:</b> ਅੱਜ ਕੋਈ A+ ਕੁਆਲਿਟੀ ਸੈੱਟਅੱਪ ਨਹੀਂ ਮਿਲਿਆ। ਪੂੰਜੀ ਸੁਰੱਖਿਅਤ (No Trade)!")


if __name__ == "__main__":
    main()