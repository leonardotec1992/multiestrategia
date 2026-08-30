import sys
import pandas as pd
import numpy as np
import yfinance as yf
import ta

"""
Multi-Regime Backtest Engine for Forex Pairs: EUR/USD, GBP/USD, USD/CAD, USD/JPY (2020-present).
Configured with realistic broker friction (12-18 pts spread + $7/lot commission) and robust risk management.
"""

PAIR_CONFIGS = {
    'EURUSD': {
        'ticker': 'EURUSD=X', 'point': 0.00001, 'spread_pts': 12, 'lot_units': 100000, 'comm_lot': 7.0, 'orb_start': 8, 'is_jpy': False,
        'u_tr': True, 'u_orb': False, 'u_mom': False, 'u_pb': False, 'u_range': True, 'sl_atr': 2.0, 'tp_r': 2.5, 'use_daily': True, 'use_be': False, 'be_trig': 1.2
    },
    'GBPUSD': {
        'ticker': 'GBPUSD=X', 'point': 0.00001, 'spread_pts': 15, 'lot_units': 100000, 'comm_lot': 7.0, 'orb_start': 0, 'orb_duration': 480, 'is_jpy': False,
        'u_tr': True, 'u_orb': True, 'u_mom': False, 'u_pb': False, 'u_range': True, 'sl_atr': 2.5, 'tp_r': 2.5, 'use_daily': True, 'use_be': True, 'be_trig': 1.0
    },
    'USDCAD': {
        'ticker': 'USDCAD=X', 'point': 0.00001, 'spread_pts': 18, 'lot_units': 100000, 'comm_lot': 7.0, 'orb_start': 13, 'orb_duration': 60, 'is_jpy': False,
        'u_tr': False, 'u_orb': False, 'u_mom': False, 'u_pb': True, 'u_range': True, 'sl_atr': 2.5, 'tp_r': 2.5, 'use_daily': True, 'use_be': True, 'be_trig': 1.5
    },
    'USDJPY': {
        'ticker': 'USDJPY=X', 'point': 0.001,   'spread_pts': 12, 'lot_units': 100000, 'comm_lot': 7.0, 'orb_start': 0, 'orb_duration': 360, 'is_jpy': True,
        'u_tr': True, 'u_orb': True, 'u_mom': False, 'u_pb': True, 'u_range': True, 'sl_atr': 2.5, 'tp_r': 3.0, 'use_daily': True, 'use_be': True, 'be_trig': 2.0
    }
}

PAIRS = ['EURUSD', 'GBPUSD', 'USDCAD', 'USDJPY']

DATA_CACHE = {}

def load_data(pair, start_date='2020-01-01', end_date='2026-08-29'):
    if pair in DATA_CACHE:
        return DATA_CACHE[pair]
    cfg = PAIR_CONFIGS[pair]
    print(f"Downloading historical data for {pair} ({cfg['ticker']})...")
    df_d = yf.download(cfg['ticker'], start=start_date, end=end_date)
    if isinstance(df_d.columns, pd.MultiIndex): df_d.columns = df_d.columns.get_level_values(0)
    if df_d.index.tz is not None: df_d.index = df_d.index.tz_convert('UTC').tz_localize(None)

    df_h1 = yf.download(cfg['ticker'], period='730d', interval='1h')
    if isinstance(df_h1.columns, pd.MultiIndex): df_h1.columns = df_h1.columns.get_level_values(0)
    if df_h1.index.tz is not None: df_h1.index = df_h1.index.tz_convert('UTC').tz_localize(None)

    df_d['EMA_20'] = ta.trend.ema_indicator(df_d['Close'], window=20)
    df_d['EMA_50'] = ta.trend.ema_indicator(df_d['Close'], window=50)
    df_d['Daily_Trend'] = np.where(df_d['EMA_20'] > df_d['EMA_50'], 1, np.where(df_d['EMA_20'] < df_d['EMA_50'], -1, 0))

    df_h1 = pd.merge_asof(df_h1.sort_index(), df_d[['Daily_Trend']].sort_index(), left_index=True, right_index=True, direction='backward')
    df_h1['EMA_Fast'] = ta.trend.ema_indicator(df_h1['Close'], window=20)
    df_h1['EMA_Slow'] = ta.trend.ema_indicator(df_h1['Close'], window=100)
    df_h1['ATR'] = ta.volatility.average_true_range(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
    df_h1['Donchian_High'] = df_h1['High'].shift(1).rolling(20).max()
    df_h1['Donchian_Low'] = df_h1['Low'].shift(1).rolling(20).min()
    df_h1['RSI'] = ta.momentum.rsi(df_h1['Close'], window=14)
    df_h1['ADX'] = ta.trend.adx(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
    df_h1['DI_Plus'] = ta.trend.adx_pos(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)
    df_h1['DI_Minus'] = ta.trend.adx_neg(df_h1['High'], df_h1['Low'], df_h1['Close'], window=14)

    bb = ta.volatility.BollingerBands(df_h1['Close'], window=20, window_dev=2)
    df_h1['BB_High'] = bb.bollinger_hband()
    df_h1['BB_Low'] = bb.bollinger_lband()
    df_h1['BB_Mid'] = bb.bollinger_mavg()

    data_dict = {
        'times': df_h1.index,
        'High': df_h1['High'].values,
        'Low': df_h1['Low'].values,
        'Close': df_h1['Close'].values,
        'ATR': df_h1['ATR'].values,
        'Donchian_High': df_h1['Donchian_High'].values,
        'Donchian_Low': df_h1['Donchian_Low'].values,
        'EMA_Fast': df_h1['EMA_Fast'].values,
        'EMA_Slow': df_h1['EMA_Slow'].values,
        'RSI': df_h1['RSI'].values,
        'ADX': df_h1['ADX'].values,
        'DI_Plus': df_h1['DI_Plus'].values,
        'DI_Minus': df_h1['DI_Minus'].values,
        'BB_High': df_h1['BB_High'].values,
        'BB_Low': df_h1['BB_Low'].values,
        'BB_Mid': df_h1['BB_Mid'].values,
        'Daily_Trend': df_h1['Daily_Trend'].values,
        'hours': df_h1.index.hour.values,
        'day_strs': df_h1.index.strftime('%Y-%m-%d').values
    }

    DATA_CACHE[pair] = data_dict
    return data_dict

def run_backtest(pair, use_dynamic_risk=True, risk_pct=0.01, fixed_lot=0.10, initial_capital=500.0):
    cfg = PAIR_CONFIGS[pair]
    d = load_data(pair)
    point = cfg['point']
    spread = cfg['spread_pts'] * point
    comm_per_unit = cfg['comm_lot'] / cfg['lot_units']
    orb_start = cfg['orb_start']
    is_jpy = cfg['is_jpy']

    u_tr, u_orb, u_mom, u_pb, u_range = cfg['u_tr'], cfg['u_orb'], cfg['u_mom'], cfg['u_pb'], cfg['u_range']
    sl_atr, tp_r = cfg['sl_atr'], cfg['tp_r']
    use_daily, use_be, be_trig = cfg['use_daily'], cfg['use_be'], cfg['be_trig']

    High, Low, Close, ATR = d['High'], d['Low'], d['Close'], d['ATR']
    Don_H, Don_L = d['Donchian_High'], d['Donchian_Low']
    EMA_F, EMA_S = d['EMA_Fast'], d['EMA_Slow']
    BB_H, BB_L = d['BB_High'], d['BB_Low']
    RSI_v, ADX_v = d['RSI'], d['ADX']
    Daily_T = d['Daily_Trend']
    hours, day_strs, times = d['hours'], d['day_strs'], d['times']
    n = len(Close)

    trades = []
    open_positions = []
    balance = initial_capital
    peak_balance = initial_capital
    max_dd = 0.0

    current_day = None
    orb_hi, orb_lo = None, None
    orb_traded = False

    for i in range(1, n):
        h, l, c = High[i], Low[i], Close[i]
        atr = ATR[i]
        t = times[i]
        if np.isnan(atr) or atr <= 0: continue

        still_open = []
        for pos in open_positions:
            entry, sl, tp, ptype = pos['entry'], pos['sl'], pos['tp'], pos['type']
            units = pos['units']
            be = pos.get('be', False)

            sl_dist = abs(entry - sl)
            if use_be and not be:
                if ptype == 'BUY' and (h - entry) >= sl_dist * be_trig:
                    pos['sl'] = entry + 15 * point
                    pos['be'] = True
                elif ptype == 'SELL' and (entry - l) >= sl_dist * be_trig:
                    pos['sl'] = entry - 15 * point
                    pos['be'] = True

            closed = False
            exit_p = 0.0
            reason = ''
            if ptype == 'BUY':
                if l <= pos['sl']: exit_p = pos['sl']; reason = 'SL'; closed = True
                elif h >= pos['tp']: exit_p = pos['tp']; reason = 'TP'; closed = True
            else:
                if h + spread >= pos['sl']: exit_p = pos['sl']; reason = 'SL'; closed = True
                elif l + spread <= pos['tp']: exit_p = pos['tp']; reason = 'TP'; closed = True

            if closed:
                p_diff = (exit_p - entry) if ptype == 'BUY' else (entry - exit_p)
                if is_jpy or pair == 'USDCAD':
                    gross_pnl = (p_diff * units) / exit_p
                else:
                    gross_pnl = p_diff * units
                net_pnl = gross_pnl - (comm_per_unit * units * 2)
                balance += net_pnl
                if balance > peak_balance: peak_balance = balance
                dd = (peak_balance - balance) / peak_balance * 100 if peak_balance > 0 else 0
                if dd > max_dd: max_dd = dd
                trades.append({
                    'time': t, 'pair': pair, 'strategy': pos['strat'],
                    'type': ptype, 'entry': entry, 'exit': exit_p,
                    'pnl': net_pnl, 'reason': reason, 'balance': balance
                })
            else:
                still_open.append(pos)
        open_positions = still_open

        day_str = day_strs[i]
        if day_str != current_day:
            current_day = day_str; orb_hi = None; orb_lo = None; orb_traded = False

        hour = hours[i]
        if hour == orb_start: orb_hi = h; orb_lo = l

        h1_trend = 1 if EMA_F[i] > EMA_S[i] else (-1 if EMA_F[i] < EMA_S[i] else 0)
        daily_trend = Daily_T[i] if use_daily else 0
        adx_val = ADX_v[i]
        rsi_val = RSI_v[i]

        buy_ok = (h1_trend == 1) and (not use_daily or daily_trend == 1)
        sell_ok = (h1_trend == -1) and (not use_daily or daily_trend == -1)

        def calc_units(sl_distance):
            if not use_dynamic_risk:
                return fixed_lot * cfg['lot_units']
            risk_usd = balance * risk_pct
            raw_units = risk_usd / sl_distance if sl_distance > 0 else fixed_lot * cfg['lot_units']
            lot = round(raw_units / cfg['lot_units'], 2)
            lot = max(0.01, min(10.0, lot))
            return lot * cfg['lot_units']

        # 1) Donchian Trend
        if u_tr and not any(p['strat'] == 'TREND' for p in open_positions):
            if c > Don_H[i] and buy_ok:
                entry = c + spread
                sl_dist = atr * sl_atr
                pos_units = calc_units(sl_dist)
                open_positions.append({'strat': 'TREND', 'type': 'BUY', 'entry': entry, 'sl': entry - sl_dist, 'tp': entry + sl_dist * tp_r, 'units': pos_units})
            elif c < Don_L[i] and sell_ok:
                entry = c
                sl_dist = atr * sl_atr
                pos_units = calc_units(sl_dist)
                open_positions.append({'strat': 'TREND', 'type': 'SELL', 'entry': entry, 'sl': entry + sl_dist, 'tp': entry - sl_dist * tp_r, 'units': pos_units})

        # 2) ORB
        if u_orb and hour > orb_start and hour < orb_start + 12 and orb_hi is not None and not orb_traded:
            if not any(p['strat'] == 'ORB' for p in open_positions):
                buf = 10 * point
                if c > orb_hi + buf and buy_ok:
                    entry = c + spread
                    sl_dist = atr * sl_atr
                    pos_units = calc_units(sl_dist)
                    open_positions.append({'strat': 'ORB', 'type': 'BUY', 'entry': entry, 'sl': entry - sl_dist, 'tp': entry + sl_dist * tp_r, 'units': pos_units})
                    orb_traded = True
                elif c < orb_lo - buf and sell_ok:
                    entry = c
                    sl_dist = atr * sl_atr
                    pos_units = calc_units(sl_dist)
                    open_positions.append({'strat': 'ORB', 'type': 'SELL', 'entry': entry, 'sl': entry + sl_dist, 'tp': entry - sl_dist * tp_r, 'units': pos_units})
                    orb_traded = True

        # 3) Pullback
        if u_pb and not any(p['strat'] == 'PULLBACK' for p in open_positions):
            ef, es = EMA_F[i], EMA_S[i]
            if ef > es and l <= ef and c > ef and buy_ok:
                entry = c + spread
                sl_dist = atr * sl_atr
                pos_units = calc_units(sl_dist)
                open_positions.append({'strat': 'PULLBACK', 'type': 'BUY', 'entry': entry, 'sl': entry - sl_dist, 'tp': entry + sl_dist * tp_r, 'units': pos_units})
            elif ef < es and h >= ef and c < ef and sell_ok:
                entry = c
                sl_dist = atr * sl_atr
                pos_units = calc_units(sl_dist)
                open_positions.append({'strat': 'PULLBACK', 'type': 'SELL', 'entry': entry, 'sl': entry + sl_dist, 'tp': entry - sl_dist * tp_r, 'units': pos_units})

        # 4) Range-Bound Mean Reversion
        if u_range and adx_val < 22.0:
            if not any(p['strat'] == 'RANGE' for p in open_positions):
                if l <= BB_L[i] and c > BB_L[i] and rsi_val <= 38.0:
                    entry = c + spread
                    sl_dist = atr * 1.8
                    pos_units = calc_units(sl_dist)
                    open_positions.append({'strat': 'RANGE', 'type': 'BUY', 'entry': entry, 'sl': entry - sl_dist, 'tp': entry + sl_dist * 2.0, 'units': pos_units})
                elif h >= BB_H[i] and c < BB_H[i] and rsi_val >= 62.0:
                    entry = c
                    sl_dist = atr * 1.8
                    pos_units = calc_units(sl_dist)
                    open_positions.append({'strat': 'RANGE', 'type': 'SELL', 'entry': entry, 'sl': entry + sl_dist, 'tp': entry - sl_dist * 2.0, 'units': pos_units})

    df_trades = pd.DataFrame(trades)
    return df_trades, balance, max_dd

if __name__ == "__main__":
    print("\n=================== MULTI-REGIME PAIR BACKTEST SUMMARY (1% RISK / TRADE) ===================")
    for p in PAIRS:
        df_t, bal, max_dd = run_backtest(p, use_dynamic_risk=True, risk_pct=0.01)
        profit = bal - 500.0
        win_rate = (df_t['pnl'] > 0).mean() * 100 if not df_t.empty else 0
        pf = df_t[df_t['pnl'] > 0]['pnl'].sum() / abs(df_t[df_t['pnl'] < 0]['pnl'].sum()) if (df_t['pnl'] < 0).sum() != 0 else 0
        print(f"[{p}] Trades: {len(df_t)} | Net PnL: ${profit:+.2f} | Win Rate: {win_rate:.1f}% | Max DD: {max_dd:.2f}% | Profit Factor: {pf:.2f}")
