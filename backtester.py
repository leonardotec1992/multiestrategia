import numpy as np
import pandas as pd
import yfinance as yf
from datetime import datetime

class MultiStrategyBacktester:
    def __init__(self, start_date="2020-01-01", end_date="2026-08-29", spread_pts=30, commission_per_lot=7.0, initial_capital=10000.0):
        """
        Gold spread_pts: 30 pts = $0.30 per oz.
        Commission: $7.0 per full lot (100 oz) = $0.07 per oz.
        For 0.01 lot (1 oz of gold): trade size is 1 oz.
        Spread cost per 0.01 lot = $0.30.
        Commission cost per 0.01 lot = $0.07.
        Total transaction friction per 0.01 lot = $0.37 round-turn.
        """
        self.start_date = start_date
        self.end_date = end_date
        self.spread = spread_pts * 0.01  # 30 pts = $0.30
        self.commission_per_oz = commission_per_lot / 100.0  # $0.07 / oz
        self.initial_capital = initial_capital

    def load_and_prepare_data(self):
        print(f"Loading data for backtesting ({self.start_date} to {self.end_date})...")
        # Fetch H1 data (up to 730d from yfinance)
        h1_raw = yf.download('GC=F', period='730d', interval='1h')
        if isinstance(h1_raw.columns, pd.MultiIndex):
            h1_raw.columns = h1_raw.columns.get_level_values(0)
        if h1_raw.index.tz is not None:
            h1_raw.index = h1_raw.index.tz_convert('UTC').tz_localize(None)

        # Download daily data for longer history context
        d_raw = yf.download('GC=F', start=self.start_date, end=self.end_date)
        if isinstance(d_raw.columns, pd.MultiIndex):
            d_raw.columns = d_raw.columns.get_level_values(0)
        if d_raw.index.tz is not None:
            d_raw.index = d_raw.index.tz_convert('UTC').tz_localize(None)

        # Download 5m data (last 60d from yfinance)
        m5_raw = yf.download('GC=F', period='60d', interval='5m')
        if isinstance(m5_raw.columns, pd.MultiIndex):
            m5_raw.columns = m5_raw.columns.get_level_values(0)
        if m5_raw.index.tz is not None:
            m5_raw.index = m5_raw.index.tz_convert('UTC').tz_localize(None)

        self.df_h1 = h1_raw.copy()
        self.df_m5 = m5_raw.copy()
        self.df_daily = d_raw.copy()

        # Calculate H1 Indicators
        self.df_h1['EMA_50'] = self.df_h1['Close'].ewm(span=50, adjust=False).mean()
        self.df_h1['EMA_200'] = self.df_h1['Close'].ewm(span=200, adjust=False).mean()
        self.df_h1['H1_Trend'] = np.where(self.df_h1['EMA_50'] > self.df_h1['EMA_200'], 1,
                                 np.where(self.df_h1['EMA_50'] < self.df_h1['EMA_200'], -1, 0))

        # Also calculate daily trend (EMA 20 / EMA 50) for long-term alignment across full 2020-present
        self.df_daily['EMA_20'] = self.df_daily['Close'].ewm(span=20, adjust=False).mean()
        self.df_daily['EMA_50'] = self.df_daily['Close'].ewm(span=50, adjust=False).mean()
        self.df_daily['Daily_Trend'] = np.where(self.df_daily['EMA_20'] > self.df_daily['EMA_50'], 1,
                                       np.where(self.df_daily['EMA_20'] < self.df_daily['EMA_50'], -1, 0))

        print(f"Loaded H1 bars: {len(self.df_h1)}, M5 bars: {len(self.df_m5)}, Daily bars: {len(self.df_daily)}")
        return self.df_h1, self.df_m5

    def run_backtest(self,
                     use_trend=True,
                     use_orb=True,
                     use_momentum=True,
                     use_pullback=True,
                     lot_size=0.01,
                     sl_atr_mult=2.0,
                     tp_r_mult=2.0,
                     atr_period=14,
                     donchian_period=20,
                     orb_start_hour=8,
                     orb_duration_min=60,
                     adx_period=14,
                     adx_min=25.0,
                     pb_ema_fast=50,
                     pb_ema_slow=200,
                     use_h1_trend=True,
                     enable_be_trailing=True):
        """
        Simulates the 4 strategies on M5 data with H1 trend filtering.
        """
        df = self.df_m5.copy()
        if len(df) == 0:
            print("No M5 data available for backtest.")
            return None

        # Calculate M5 ATR
        high_low = df['High'] - df['Low']
        high_close = np.abs(df['High'] - df['Close'].shift(1))
        low_close = np.abs(df['Low'] - df['Close'].shift(1))
        tr = np.maximum(high_low, np.maximum(high_close, low_close))
        df['ATR'] = tr.rolling(window=atr_period).mean()

        # M5 EMAs
        df['EMA_Fast'] = df['Close'].ewm(span=pb_ema_fast, adjust=False).mean()
        df['EMA_Slow'] = df['Close'].ewm(span=pb_ema_slow, adjust=False).mean()

        # Donchian Channels on M5
        df['Donchian_High'] = df['High'].shift(1).rolling(window=donchian_period).max()
        df['Donchian_Low'] = df['Low'].shift(1).rolling(window=donchian_period).min()

        # Merge H1 Trend into M5 data without lookahead bias
        # Merge on time using merge_asof
        df_h1_trend = self.df_h1[['H1_Trend', 'EMA_50', 'EMA_200']].copy()
        df_h1_trend.columns = ['H1_Trend', 'H1_EMA_50', 'H1_EMA_200']
        df = pd.merge_asof(df.sort_index(), df_h1_trend.sort_index(), left_index=True, right_index=True, direction='backward')

        # Trades log
        trades = []
        open_positions = []

        # ORB tracking
        current_day = None
        orb_high = None
        orb_low = None
        orb_traded = False

        balance = self.initial_capital

        for i in range(1, len(df)):
            row = df.iloc[i]
            prev_row = df.iloc[i-1]
            t = df.index[i]

            # Check open positions SL/TP hit on this bar
            h, l, c = row['High'], row['Low'], row['Close']
            bid_close = c
            ask_close = c + self.spread

            # Execute open positions SL/TP
            still_open = []
            for pos in open_positions:
                pos_type = pos['type']
                sl = pos['sl']
                tp = pos['tp']
                entry_price = pos['entry_price']
                strat = pos['strategy']
                oz = pos['oz']
                be_active = pos.get('be_active', False)

                # Check Break-Even / Trailing SL
                if enable_be_trailing and not be_active:
                    # If profit reaches 1.0x SL distance, move SL to entry + small buffer
                    risk_dist = abs(entry_price - sl)
                    if pos_type == 'BUY' and (h - entry_price) >= risk_dist * 1.0:
                        pos['sl'] = entry_price + self.spread # cover spread
                        pos['be_active'] = True
                    elif pos_type == 'SELL' and (entry_price - l) >= risk_dist * 1.0:
                        pos['sl'] = entry_price - self.spread
                        pos['be_active'] = True

                closed = False
                exit_price = 0.0
                reason = ''

                if pos_type == 'BUY':
                    # SL check (Bid price)
                    if l <= pos['sl']:
                        exit_price = pos['sl']
                        reason = 'SL'
                        closed = True
                    elif h >= pos['tp']:
                        exit_price = pos['tp']
                        reason = 'TP'
                        closed = True
                else: # SELL
                    # SL check (Ask price)
                    if h + self.spread >= pos['sl']:
                        exit_price = pos['sl']
                        reason = 'SL'
                        closed = True
                    elif l + self.spread <= pos['tp']:
                        exit_price = pos['tp']
                        reason = 'TP'
                        closed = True

                if closed:
                    # Calculate net PnL in USD
                    if pos_type == 'BUY':
                        pnl = (exit_price - entry_price) * oz - (self.commission_per_oz * oz)
                    else:
                        pnl = (entry_price - exit_price) * oz - (self.commission_per_oz * oz)

                    balance += pnl
                    trades.append({
                        'entry_time': pos['entry_time'],
                        'exit_time': t,
                        'strategy': strat,
                        'type': pos_type,
                        'entry_price': entry_price,
                        'exit_price': exit_price,
                        'pnl': pnl,
                        'reason': reason,
                        'balance': balance
                    })
                else:
                    still_open.append(pos)

            open_positions = still_open

            # ORB range construction
            day_str = t.strftime('%Y-%m-%d')
            if day_str != current_day:
                current_day = day_str
                orb_high = None
                orb_low = None
                orb_traded = False

            hour_min = t.hour * 60 + t.minute
            orb_start_m = orb_start_hour * 60
            orb_end_m = orb_start_m + orb_duration_min

            if orb_start_m <= hour_min < orb_end_m:
                if orb_high is None or h > orb_high: orb_high = h
                if orb_low is None or l < orb_low: orb_low = l

            # Check new signals on bar close
            atr = row['ATR']
            if pd.isna(atr) or atr <= 0:
                continue

            h1_trend = row['H1_Trend'] if use_h1_trend else 0

            # 1) Donchian Trend Strategy
            if use_trend:
                has_trend_pos = any(p['strategy'] == 'TREND' for p in open_positions)
                if not has_trend_pos:
                    if row['Close'] > row['Donchian_High'] and (not use_h1_trend or h1_trend == 1):
                        # BUY
                        entry = ask_close
                        sl_dist = atr * sl_atr_mult
                        sl = entry - sl_dist
                        tp = entry + sl_dist * tp_r_mult
                        open_positions.append({
                            'strategy': 'TREND', 'type': 'BUY', 'entry_time': t,
                            'entry_price': entry, 'sl': sl, 'tp': tp, 'oz': lot_size * 100
                        })
                    elif row['Close'] < row['Donchian_Low'] and (not use_h1_trend or h1_trend == -1):
                        # SELL
                        entry = bid_close
                        sl_dist = atr * sl_atr_mult
                        sl = entry + sl_dist
                        tp = entry - sl_dist * tp_r_mult
                        open_positions.append({
                            'strategy': 'TREND', 'type': 'SELL', 'entry_time': t,
                            'entry_price': entry, 'sl': sl, 'tp': tp, 'oz': lot_size * 100
                        })

            # 2) ORB Strategy
            if use_orb and hour_min >= orb_end_m and orb_high is not None and not orb_traded:
                has_orb_pos = any(p['strategy'] == 'ORB' for p in open_positions)
                if not has_orb_pos:
                    if bid_close > orb_high and (not use_h1_trend or h1_trend == 1):
                        entry = ask_close
                        sl_dist = atr * sl_atr_mult
                        sl = entry - sl_dist
                        tp = entry + sl_dist * tp_r_mult
                        open_positions.append({
                            'strategy': 'ORB', 'type': 'BUY', 'entry_time': t,
                            'entry_price': entry, 'sl': sl, 'tp': tp, 'oz': lot_size * 100
                        })
                        orb_traded = True
                    elif ask_close < orb_low and (not use_h1_trend or h1_trend == -1):
                        entry = bid_close
                        sl_dist = atr * sl_atr_mult
                        sl = entry + sl_dist
                        tp = entry - sl_dist * tp_r_mult
                        open_positions.append({
                            'strategy': 'ORB', 'type': 'SELL', 'entry_time': t,
                            'entry_price': entry, 'sl': sl, 'tp': tp, 'oz': lot_size * 100
                        })
                        orb_traded = True

            # 3) Pullback Strategy
            if use_pullback:
                has_pb_pos = any(p['strategy'] == 'PULLBACK' for p in open_positions)
                if not has_pb_pos:
                    ef = row['EMA_Fast']
                    es = row['EMA_Slow']
                    if ef > es and l <= ef and c > ef and (not use_h1_trend or h1_trend == 1):
                        entry = ask_close
                        sl_dist = atr * sl_atr_mult
                        sl = entry - sl_dist
                        tp = entry + sl_dist * tp_r_mult
                        open_positions.append({
                            'strategy': 'PULLBACK', 'type': 'BUY', 'entry_time': t,
                            'entry_price': entry, 'sl': sl, 'tp': tp, 'oz': lot_size * 100
                        })
                    elif ef < es and h >= ef and c < ef and (not use_h1_trend or h1_trend == -1):
                        entry = bid_close
                        sl_dist = atr * sl_atr_mult
                        sl = entry + sl_dist
                        tp = entry - sl_dist * tp_r_mult
                        open_positions.append({
                            'strategy': 'PULLBACK', 'type': 'SELL', 'entry_time': t,
                            'entry_price': entry, 'sl': sl, 'tp': tp, 'oz': lot_size * 100
                        })

        trades_df = pd.DataFrame(trades)
        return trades_df

if __name__ == '__main__':
    bt = MultiStrategyBacktester()
    bt.load_and_prepare_data()
    df_trades = bt.run_backtest()
    if df_trades is not None and not df_trades.empty:
        print("Total trades:", len(df_trades))
        print("Total PnL ($):", df_trades['pnl'].sum())
        print("Win rate:", (df_trades['pnl'] > 0).mean() * 100)
    else:
        print("No trades executed.")
