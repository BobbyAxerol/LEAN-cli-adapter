import numpy as np
import pandas as pd
from numba import njit

@njit
def rma_numba(src, length):
    alpha = 1.0 / length
    res = np.zeros_like(src)
    res[0] = src[0]
    for i in range(1, len(src)):
        res[i] = alpha * src[i] + (1.0 - alpha) * res[i-1]
    return res

@njit
def ema_numba(src, length):
    alpha = 2.0 / (length + 1)
    res = np.zeros_like(src)
    res[0] = src[0]
    for i in range(1, len(src)):
        res[i] = alpha * src[i] + (1.0 - alpha) * res[i-1]
    return res

@njit
def wma_numba(src, length):
    res = np.zeros_like(src)
    weight = np.arange(1, length + 1).astype(np.float64)
    w_sum = weight.sum()
    for i in range(length - 1, len(src)):
        res[i] = np.dot(src[i-length+1 : i+1], weight) / w_sum
    return res

@njit
def hma_numba(src, length):
    half_len = int(length / 2)
    sqrt_len = int(np.sqrt(length))
    diff = 2.0 * wma_numba(src, half_len) - wma_numba(src, length)
    return wma_numba(diff, sqrt_len)

@njit
def stdev_numba(src, length):
    res = np.zeros_like(src)
    for i in range(length - 1, len(src)):
        res[i] = np.std(src[i-length+1 : i+1])
    return res

@njit
def calc_qqe_band(rsi_ma, dar, length):
    n = len(rsi_ma)
    long_band = np.zeros(n)
    short_band = np.zeros(n)
    trend = np.ones(n)
    fast_atr_tl = np.zeros(n)
    
    for i in range(1, n):
        new_short_band = rsi_ma[i] + dar[i]
        new_long_band = rsi_ma[i] - dar[i]
        
        # Long band logic
        if rsi_ma[i-1] > long_band[i-1] and rsi_ma[i] > long_band[i-1]:
            long_band[i] = max(long_band[i-1], new_long_band)
        else:
            long_band[i] = new_long_band
            
        # Short band logic
        if rsi_ma[i-1] < short_band[i-1] and rsi_ma[i] < short_band[i-1]:
            short_band[i] = min(short_band[i-1], new_short_band)
        else:
            short_band[i] = new_short_band
            
        # Trend logic
        if (rsi_ma[i] > short_band[i-1] and rsi_ma[i-1] <= short_band[i-1]):
            trend[i] = 1.0
        elif (rsi_ma[i] < long_band[i-1] and rsi_ma[i-1] >= long_band[i-1]):
            trend[i] = -1.0
        else:
            trend[i] = trend[i-1]
            
        fast_atr_tl[i] = long_band[i] if trend[i] == 1.0 else short_band[i]
    return fast_atr_tl

# =====================================================================
# 2. HÀM LOGIC BACKTEST LÕI (CORE BACKTEST LOGIC)
# =====================================================================

@njit
def execute_qqe_ssl_wae_core(
    high, low, close, times,
    initial_cap, account_risk_pct, swing_len, commission_rate,
    # QQE Params
    rsi_per, sf, qqe_f, qqe_per2, sf2, qqe_f2, bb_len, bb_mult,
    # SSL Params
    ssl_len, kelt_mult, exit_len,
    # WAE Params
    wae_sens, wae_f, wae_s, wae_c, wae_m
):
    n = len(close)
    pos_weight = np.zeros(n)
    equity = np.zeros(n)
    equity[:] = initial_cap
    risk_pct_arr = np.zeros(n)  # ĐÃ SỬA: Chuyển thành mảng lưu lịch sử từng nến
    
    # --- 2.1 TÍNH TOÁN TRƯỚC CÁC CHỈ BÁO ---
    # QQE MOD 1
    chg = np.zeros(n)
    chg[1:] = close[1:] - close[:-1]
    rsi = 100.0 - (100.0 / (1.0 + rma_numba(np.maximum(chg, 0.0), rsi_per) / (rma_numba(np.maximum(-chg, 0.0), rsi_per) + 1e-9)))
    rsi_ma = ema_numba(rsi, sf)
    atr_rsi = np.zeros(n)
    atr_rsi[1:] = np.abs(rsi_ma[1:] - rsi_ma[:-1])
    dar = ema_numba(ema_numba(atr_rsi, rsi_per*2-1), rsi_per*2-1) * qqe_f
    fast_tl = calc_qqe_band(rsi_ma, dar, rsi_per)
    basis = rma_numba(fast_tl - 50.0, bb_len)
    dev = bb_mult * stdev_numba(fast_tl - 50.0, bb_len)
    upper, lower = basis + dev, basis - dev
    
    # QQE MOD 2
    rsi2 = 100.0 - (100.0 / (1.0 + rma_numba(np.maximum(chg, 0.0), qqe_per2) / (rma_numba(np.maximum(-chg, 0.0), qqe_per2) + 1e-9)))
    rsi_ma2 = ema_numba(rsi2, sf2)
    
    # SSL HYBRID (Baseline & Keltner)
    bb_mc = hma_numba(close, ssl_len) 
    kelt_ma = hma_numba(close, ssl_len)
    tr = np.zeros(n)
    for i in range(1, n): 
        tr[i] = max(high[i]-low[i], abs(high[i]-close[i-1]), abs(low[i]-close[i-1]))
    range_ma = ema_numba(tr, ssl_len)
    upper_k = kelt_ma + range_ma * kelt_mult
    lower_k = kelt_ma - range_ma * kelt_mult
    
    # EXIT SSL REGIME
    exit_high = hma_numba(high, exit_len)
    exit_low = hma_numba(low, exit_len)
    
    # WAE CHUẨN HÓA TOÁN HỌC
    macd = ema_numba(close, wae_f) - ema_numba(close, wae_s)
    t1 = np.zeros(n)
    t1[1:] = (macd[1:] - macd[:-1]) * wae_sens
    
    # ĐÃ SỬA: Bollinger dải nổ tính trên MACD để khớp tầng kích thước (Scale Match)
    basis_wae = rma_numba(macd, wae_c)
    dev_wae = wae_m * stdev_numba(macd, wae_c)
    e1 = 2.0 * dev_wae
    
    # Khởi động vùng an toàn tính HMA tránh tràn giá trị 0
    start_idx = max(ssl_len * 2, bb_len, swing_len, 100)
    
    # Các biến theo dõi trạng thái
    curr_pos_units = 0.0
    entry_p = 0.0
    stop_p = 0.0
    
    locked_weight = 0.0 # Lưu trữ mức độ giải ngân cố định tại nến vào lệnh
    current_risk = 0.0
    
    # --- 2.2 VÒNG LẶP DUYỆT LỆNH ---Thay đổi mới nhất là cơ chế tính pos_weight chuẩn quỹ, bạn để ý nhé.
    for i in range(start_idx, n):
        # Tính toán biến động tài sản dựa trên nến hiện tại
        equity[i] = equity[i-1] + curr_pos_units * (close[i] - close[i-1])
        
        # Điều kiện Kỹ thuật Đầu vào (Signals logic)
        qqe_up = (rsi_ma2[i] - 50.0 > 3.0) and (rsi_ma[i] - 50.0 > upper[i])
        qqe_dn = (rsi_ma2[i] - 50.0 < -3.0) and (rsi_ma[i] - 50.0 < lower[i])
        ssl_buy = (close[i] > upper_k[i]) and (close[i] > bb_mc[i])
        ssl_sell = (close[i] < lower_k[i]) and (close[i] < bb_mc[i])
        wae_buy = (t1[i] > 0.0) and (t1[i] > e1[i])
        wae_sell = (t1[i] < 0.0) and (abs(t1[i]) > e1[i])
        
        # Điểm giao cắt đảo chiều xu hướng để thoát lệnh kỹ thuật
        base_cross_long = (close[i-1] <= exit_low[i-1] and close[i] > exit_low[i])
        base_cross_short = (close[i-1] >= exit_high[i-1] and close[i] < exit_high[i])
        
        # KỊCH BẢN: ĐANG ĐỨNG NGOÀI -> TÌM CỬA VÀO
        if curr_pos_units == 0.0:
            if qqe_up and ssl_buy and wae_buy:
                swing_low = np.min(low[i-swing_len+1 : i+1])
                risk_pct = abs(1.0 - (swing_low / close[i])) * 100.0
                
                if risk_pct > 0.1: 
                    qty = (equity[i] * account_risk_pct / 100.0) / (risk_pct / 100.0 * close[i])
                    curr_pos_units = qty
                    entry_p = close[i]
                    stop_p = swing_low
                    current_risk = risk_pct
                    
                    # ĐÃ SỬA: Đóng băng tỷ lệ giải ngân thực tế (Locked Weight)
                    locked_weight = (qty * close[i]) / equity[i]
                    
                    # Trừ phí vào lệnh
                    equity[i] -= qty * close[i] * commission_rate
                    
            elif qqe_dn and ssl_sell and wae_sell:
                swing_high = np.max(high[i-swing_len+1 : i+1])
                risk_pct = abs(1.0 - (swing_high / close[i])) * 100.0
                
                if risk_pct > 0.1:
                    qty = (equity[i] * account_risk_pct / 100.0) / (risk_pct / 100.0 * close[i])
                    curr_pos_units = -qty  # Vị thế âm cho Short
                    entry_p = close[i]
                    stop_p = swing_high
                    current_risk = risk_pct
                    
                    # ĐÃ SỬA: Khóa trọng số âm mô tả trạng thái và mức độ Short
                    locked_weight = -((qty * close[i]) / equity[i])
                    
                    # Trừ phí vào lệnh Short
                    equity[i] -= abs(qty) * close[i] * commission_rate

        # KỊCH BẢN: ĐANG GIỮ LỆNH -> QUẢN LÝ THOÁT LỆNH
        else:
            side = 1.0 if curr_pos_units > 0.0 else -1.0
            
            # Kiểm tra quét Stop Loss
            is_sl = (side == 1.0 and low[i] <= stop_p) or (side == -1.0 and high[i] >= stop_p)
            
            # Kiểm tra tín hiệu thoát xu hướng kỹ thuật 
            # ĐÃ SỬA: Loại bỏ "pnl_current > 0" để đóng vị thế chuẩn chỉnh theo Regime Filter kỹ thuật của quỹ
            exit_signal = (side == 1.0 and base_cross_short) or (side == -1.0 and base_cross_long)

            if is_sl or exit_signal:
                exit_p = stop_p if is_sl else close[i]
                
                # Cập nhật kết quả đóng lệnh vào tài sản thực tế
                equity[i] = equity[i-1] + curr_pos_units * (exit_p - close[i-1])
                equity[i] -= abs(curr_pos_units) * exit_p * commission_rate
                
                # Reset toàn bộ trạng thái
                curr_pos_units = 0.0
                locked_weight = 0.0
                current_risk = 0.0

        # Lưu thông tin nến hiện tại ra mảng đầu ra
        pos_weight[i] = locked_weight
        risk_pct_arr[i] = current_risk

    return pos_weight, equity, risk_pct_arr

# =====================================================================
# 3. HÀM WRAPPER GIAO TIẾP PYTHON ĐẦU VÀO
# =====================================================================

def run_triple_indicator_alpha(df, params):
    """
    Bộ Wrapper chuẩn tiếp nhận dữ liệu Pandas và trả về các cấu trúc mảng đã cấu trúc hóa.
    """
    high = df['high'].values.astype(np.float64)
    low = df['low'].values.astype(np.float64)
    close = df['close'].values.astype(np.float64)
    times = df.index.values.astype(np.int64) // 10**9

    # Trích xuất từ điển tham số cấu hình hệ thống
    c = {
        'initial_cap':      params.get('initial_cap', 1000.0),
        'account_risk_pct': params.get('account_risk_pct', 2.0),
        'swing_len':        int(params.get('swing_len', 10)),
        'comm_rate':        params.get('commission_rate', 0.0001),
        
        # QQE Parameters
        'rsi_per':          int(params.get('rsi_period', 6)),
        'sf':               int(params.get('sf', 6)),
        'qqe_f':            params.get('qqe_factor', 3.0),
        'qqe_per2':         int(params.get('rsi_period2', 6)),
        'sf2':              int(params.get('sf2', 5)),
        'qqe_f2':           params.get('qqe_factor2', 1.61),
        'bb_len':           int(params.get('bb_len', 50)),
        'bb_mult':          params.get('bb_mult', 0.35),
        
        # SSL Parameters
        'ssl_len':          int(params.get('ssl_len', 60)),
        'kelt_mult':        params.get('kelt_mult', 0.2),
        'exit_len':         int(params.get('exit_len', 15)),
        
        # WAE Parameters
        'wae_sens':         int(params.get('wae_sens', 180)),
        'wae_f':            int(params.get('wae_fast', 20)),
        'wae_s':            int(params.get('wae_slow', 40)),
        'wae_c':            int(params.get('wae_channel', 20)),
        'wae_m':            params.get('wae_mult', 2.0)
    }

    # Gọi xử lý tính toán tốc độ cao bằng Numba Lõi
    pos_w, eq, risk_arr = execute_qqe_ssl_wae_core(
        high, low, close, times,
        c['initial_cap'], c['account_risk_pct'], c['swing_len'], c['comm_rate'],
        c['rsi_per'], c['sf'], c['qqe_f'], c['qqe_per2'], c['sf2'], c['qqe_f2'], c['bb_len'], c['bb_mult'],
        c['ssl_len'], c['kelt_mult'], c['exit_len'],
        c['wae_sens'], c['wae_f'], c['wae_s'], c['wae_c'], c['wae_m']
    )

    # Khớp nối mảng dữ liệu đầu ra vào DataFrame gốc một cách an toàn
    df['risk_pct'] = risk_arr
    df['pos_weight'] = pos_w
    df['equity'] = eq
    
    return df