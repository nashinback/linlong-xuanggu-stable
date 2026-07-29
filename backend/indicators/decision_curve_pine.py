"""
TradingView「决策曲线」study (Pine v4) — P = P01..P24 + P25 + P26 + P27 的 Python 复刻。

P25（VCI）、P27（CSI）按《机会交易法》/麟龙 26 项采样文字补齐；作者 TV Pine 原稿无此两项（P25 空缺）。
与 `decision_curve.compute_decision_frame` 对接；逐项语义见 `docs/DECISION_CURVE_TRADINGVIEW_PARITY.md`；**分项对表**见 `docs/PINE_ALIGNMENT_TRACKER.md` 与 **`compute_p_pine_components`**。
数值与 TV 在暖机前几根、除零与 na 处理上仍可能有细微差，需以实盘对表校准。
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _crossover(a: pd.Series, b: pd.Series | float) -> pd.Series:
    bser = b if isinstance(b, (int, float, np.integer, np.floating)) else b
    if isinstance(bser, (int, float, np.integer, np.floating)):
        bser = pd.Series(float(bser), index=a.index)
    prev_a = a.shift(1)
    prev_b = bser.shift(1)
    return (a > bser) & (prev_a <= prev_b)


def _sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(window=n, min_periods=n).mean()


def _ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False, min_periods=span).mean()


def _rma_pine(src: pd.Series, length: int) -> pd.Series:
    """Pine ta.rma: r = (src + (length-1)*nz(r[1])) / length; first bar r = src."""
    arr = src.to_numpy(dtype=float)
    out = np.full(len(arr), np.nan, dtype=float)
    prev = np.nan
    for i in range(len(arr)):
        v = arr[i]
        if np.isnan(v):
            out[i] = np.nan
            continue
        if np.isnan(prev):
            prev = v
        else:
            prev = (v + (length - 1) * prev) / length
        out[i] = prev
    return pd.Series(out, index=src.index)


def _dev_tv(s: pd.Series, length: int) -> pd.Series:
    """Pine ta.dev：平均绝对偏差。"""
    ma = _sma(s, length)
    return (s - ma).abs().rolling(window=length, min_periods=length).mean()


def _stdev_tv(s: pd.Series, length: int) -> pd.Series:
    """TradingView ta.stdev：样本标准差 (ddof=1)。"""
    return s.rolling(window=length, min_periods=length).std(ddof=1)


def _highest(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(window=n, min_periods=n).max()


def _lowest(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(window=n, min_periods=n).min()


def _sum_roll(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(window=n, min_periods=n).sum()


def _bcwsma(s: np.ndarray, length: int, m: float) -> np.ndarray:
    out = np.full(len(s), np.nan, dtype=float)
    prev = 0.0
    for i in range(len(s)):
        v = s[i]
        if np.isnan(v):
            out[i] = np.nan
            continue
        prev = (m * v + (length - m) * prev) / length
        out[i] = prev
    return out


def _ma_score(close: pd.Series, a: int, b: int) -> pd.Series:
    ma01 = _sma(close, a)
    ma02 = _sma(close, b)
    p1 = _crossover(ma01, ma02).astype(float)
    p2 = _crossover(ma02, ma01).astype(float) * (-1.0)
    return p1 + p2


def _macd_score(close: pd.Series) -> pd.Series:
    fast_ma = _ema(close, 12)
    slow_ma = _ema(close, 26)
    macd = fast_ma - slow_ma
    signal = _ema(macd, 9)
    a = _crossover(macd, signal).astype(float)
    b = _crossover(signal, macd).astype(float) * (-1.0)
    return a + b


def _kdj_score(ohlc: pd.DataFrame) -> pd.Series:
    c = ohlc["close"].astype(float)
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    ilong = 9
    isig = 3
    hh = _highest(h, ilong)
    ll = _lowest(low, ilong)
    rng = (hh - ll).replace(0, np.nan)
    rsv = 100.0 * ((c - ll) / rng)
    rsv_np = rsv.to_numpy(dtype=float)
    p_k = _bcwsma(rsv_np, isig, 1.0)
    p_d = _bcwsma(p_k, isig, 1.0)
    p_k_s = pd.Series(p_k, index=c.index)
    p_d_s = pd.Series(p_d, index=c.index)
    pd1 = _crossover(p_k_s, p_d_s).astype(float)
    pd2 = _crossover(p_d_s, p_k_s).astype(float) * (-1.0)
    return pd1 + pd2


def _trix_score(close: pd.Series) -> pd.Series:
    length = 18
    lc = np.log(close.clip(lower=1e-12))
    t = _ema(_ema(_ema(lc, length), length), length)
    trixchange = 10000.0 * (t - t.shift(1)) / t.shift(1).replace(0, np.nan)
    up = ((trixchange > 0) & (trixchange.shift(1) < 0)).fillna(False)
    dn = ((trixchange < 0) & (trixchange.shift(1) > 0)).fillna(False)
    arr = np.select([up.to_numpy(), dn.to_numpy()], [1.0, -1.0], default=0.0)
    return pd.Series(arr, index=close.index)


def _pine_tr(h: pd.Series, low: pd.Series, c: pd.Series) -> pd.Series:
    pc = c.shift(1)
    a = h - low
    b = (h - pc).abs()
    d = (low - pc).abs()
    return pd.concat([a, b, d], axis=1).max(axis=1)


def _dmi_score(ohlc: pd.DataFrame) -> pd.Series:
    lensig = 14
    length = 14
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    c = ohlc["close"].astype(float)
    up = h.diff()
    down = -low.diff()
    plus_dm = np.where(up.isna(), np.nan, np.where((up > down) & (up > 0), up, 0.0))
    minus_dm = np.where(down.isna(), np.nan, np.where((down > up) & (down > 0), down, 0.0))
    plus_dm = pd.Series(plus_dm, index=c.index).fillna(0.0)
    minus_dm = pd.Series(minus_dm, index=c.index).fillna(0.0)
    tr = _pine_tr(h, low, c)
    trur = _rma_pine(tr, length)
    trur = trur.replace(0, np.nan)
    plus = 100.0 * _rma_pine(plus_dm, length) / trur
    minus = 100.0 * _rma_pine(minus_dm, length) / trur
    plus = plus.fillna(0.0)
    minus = minus.fillna(0.0)
    s = plus + minus
    s = s.replace(0, 1.0)
    adx = 100.0 * _rma_pine((plus - minus).abs() / s, lensig)
    a1 = ((adx > adx.shift(1)) & (adx.shift(1) < adx.shift(2))).fillna(False)
    a2 = ((adx < adx.shift(1)) & (adx.shift(1) > adx.shift(2))).fillna(False)
    arr = np.select([a1.to_numpy(), a2.to_numpy()], [3.0, -3.0], default=0.0)
    return pd.Series(arr, index=c.index)


def _rsi_score(close: pd.Series) -> pd.Series:
    ch = close.diff()
    up = _rma_pine(ch.clip(lower=0.0), 14)
    down = _rma_pine((-ch.clip(upper=0.0)), 14)
    ratio = up / down.replace(0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + ratio))
    rsi = rsi.where(down != 0, 100.0)
    rsi = rsi.where(up != 0, 0.0)
    return (rsi > 80).astype(float) - (rsi < 20).astype(float)


def _cci_score(close: pd.Series) -> pd.Series:
    ma = _sma(close, 20)
    cci = (close - ma) / (0.015 * _dev_tv(close, 20).replace(0, np.nan))
    return (cci > 180).astype(float) * 2.0 - (cci < -180).astype(float) * 2.0


def _wr_score(ohlc: pd.DataFrame) -> pd.Series:
    c = ohlc["close"].astype(float)
    length = 21
    sig = 13
    upper = _highest(ohlc["high"].astype(float), length)
    lower = _lowest(ohlc["low"].astype(float), length)
    rng = (upper - lower).replace(0, np.nan)
    output = 100.0 * (upper - c) / rng
    ema_out = _ema(output, sig)
    _ = ema_out  # Pine 阈值比较的是 output，不是 ema
    return (output > 80).astype(float) - (output < 20).astype(float)


def _osc_score(vol: pd.Series) -> pd.Series:
    v = vol.fillna(0.0)
    short = _ema(v, 5)
    long = _ema(v, 10)
    denom = long.replace(0, np.nan)
    osc = 100.0 * (short - long) / denom
    return (osc > 0).astype(float) - (osc < 0).astype(float)


def _mom_score(close: pd.Series) -> pd.Series:
    mom = close - close.shift(10)
    return (mom > 0).astype(float) - (mom < 0).astype(float)


def _dpo_score(close: pd.Series) -> pd.Series:
    barsback = 21 // 2 + 1  # Pine 整除: 10+1=11
    ma = _sma(close, 21)
    dpo = close - ma.shift(barsback)
    return (dpo > 0).astype(float) - (dpo < 0).astype(float)


def _bb_score(ohlc: pd.DataFrame) -> pd.Series:
    """P14 BBScore：SMA20 ± 2*stdev20；high>upper +2，low<lower -2。"""
    c = ohlc["close"].astype(float)
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    basis = _sma(c, 20)
    dev = 2.0 * _stdev_tv(c, 20)
    upper = basis + dev
    lower = basis - dev
    return (h > upper).astype(float) * 2.0 - (low < lower).astype(float) * 2.0


def _brar_score(ohlc: pd.DataFrame) -> pd.Series:
    """
    P15 BRARScore（Pine 原文）：
    BR = (sum(H,26)-sum(C,26)) / (sum(C,26)-sum(L,26)) * 100
    AR = (sum(H,26)-sum(O,26)) / (sum(O,26)-sum(L,26)) * 100
    """
    length = 26
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    o = ohlc["open"].astype(float)
    c = ohlc["close"].astype(float)
    sum_h = _sum_roll(h, length)
    sum_c = _sum_roll(c, length)
    sum_l = _sum_roll(low, length)
    sum_o = _sum_roll(o, length)
    br = (sum_h - sum_c) / (sum_c - sum_l).replace(0, np.nan) * 100.0
    ar = (sum_h - sum_o) / (sum_o - sum_l).replace(0, np.nan) * 100.0
    br_score = np.where(br > 350, 3.0, np.where(br < 45, -3.0, 0.0))
    ar_score = np.where(ar > 180, 3.0, np.where(ar < 45, -3.0, 0.0))
    return pd.Series(br_score + ar_score, index=c.index)


def _vr_score(close: pd.Series, vol: pd.Series) -> pd.Series:
    ch = close.diff()
    v = vol.fillna(0.0)
    th = _sum_roll(v.where(ch > 0, 0.0), 26)
    tl = _sum_roll(v.where(ch < 0, 0.0), 26)
    tq = _sum_roll(v.where((ch == 0) & ch.notna(), 0.0), 26)
    den = (tl * 2.0 + tq).replace(0, np.nan)
    vr = 100.0 * (th * 2.0 + tq) / den
    return (vr > 350).astype(float) * 3.0 - (vr < 45).astype(float) * 3.0


def _wvad_score(ohlc: pd.DataFrame) -> pd.Series:
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    o = ohlc["open"].astype(float)
    c = ohlc["close"].astype(float)
    v = ohlc["volume"].astype(float).fillna(0.0)
    rng = (h - low).replace(0, np.nan)
    wvad_raw = ((c - o) / rng * v).fillna(0.0)
    wvad = _sum_roll(wvad_raw, 24) / 10000.0
    mawvad = _sma(wvad, 6)
    return (mawvad > 0).astype(float) - (mawvad < 0).astype(float)


def _emv_score(ohlc: pd.DataFrame) -> pd.Series:
    length = 14
    div = 10000.0
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    v = ohlc["volume"].astype(float).replace(0, np.nan)
    hl2 = (h + low) / 2.0
    eom_raw = div * hl2.diff() * (h - low) / v
    eom = _sma(eom_raw, length)
    return pd.Series(np.where(eom > 0, 1.0, -1.0), index=ohlc.index)


def _fix_obv(close: pd.Series, vol: pd.Series) -> pd.Series:
    v = vol.fillna(0.0)
    ch = close.diff()
    sig = np.sign(ch)
    sig = sig.where(sig.notna(), 0.0)
    obvday = (sig * v).cumsum()
    obv24 = _ema(obvday, 24)
    return pd.Series(np.where(obvday > obv24, 1.0, -1.0), index=close.index)


def _fix_pvi(close: pd.Series, vol: pd.Series) -> pd.Series:
    x_roc = close / close.shift(1) - 1.0
    x_roc = x_roc.replace([np.inf, -np.inf], np.nan).fillna(0.0) * 100.0
    v = vol.fillna(0.0)
    n_res = np.zeros(len(close), dtype=float)
    for i in range(1, len(close)):
        if v.iloc[i] > v.iloc[i - 1]:
            n_res[i] = n_res[i - 1] + x_roc.iloc[i]
        else:
            n_res[i] = n_res[i - 1]
    n_res_s = pd.Series(n_res, index=close.index)
    n_res_ema = _ema(n_res_s, 24)
    return (n_res_s > n_res_ema).astype(float) - (n_res_s <= n_res_ema).astype(float)


def _nvi_score(close: pd.Series, vol: pd.Series) -> pd.Series:
    x_roc = (close / close.shift(1) - 1.0).replace([np.inf, -np.inf], np.nan).fillna(0.0) * 100.0
    v = vol.fillna(0.0)
    n_res = np.zeros(len(close), dtype=float)
    for i in range(1, len(close)):
        if v.iloc[i] < v.iloc[i - 1]:
            n_res[i] = n_res[i - 1] + x_roc.iloc[i]
        else:
            n_res[i] = n_res[i - 1]
    n_res_s = pd.Series(n_res, index=close.index)
    n_res_ema = _ema(n_res_s, 24)
    return pd.Series(np.where(n_res_s > n_res_ema, 2.0, -2.0), index=close.index)


def _mass_score(ohlc: pd.DataFrame) -> pd.Series:
    hl = ohlc["high"].astype(float) - ohlc["low"].astype(float)
    e9 = _ema(hl, 9)
    mi = _sum_roll(e9 / _ema(e9, 9), 25)
    return pd.Series(np.where(mi > 26.5, 2.0, np.where(mi < 26.5, -2.0, 0.0)), index=ohlc.index)


def _cvi_score(ohlc: pd.DataFrame) -> pd.Series:
    length = 10
    roc_len = 12
    x_price = ohlc["high"].astype(float) - ohlc["low"].astype(float)
    xe = _ema(x_price, length)
    x_roc_ema = (xe - xe.shift(roc_len)) / xe.shift(roc_len).replace(0, np.nan) * 100.0
    close_ma = _sma(ohlc["close"].astype(float), 5)
    a = (x_roc_ema > x_roc_ema.shift(1)) & (close_ma > close_ma.shift(1)) & (x_roc_ema > 0)
    b = (x_roc_ema > x_roc_ema.shift(1)) & (close_ma < close_ma.shift(1)) & (x_roc_ema > 0)
    return a.astype(float) - b.astype(float)


def _vhf_score(ohlc: pd.DataFrame) -> pd.Series:
    """
    P24 VHF：与作者 Pine / 《机会交易法》一致 — `>0.3 → +1`，`<0.3 → -1`，`==0.3 → 0`。
    """
    c = ohlc["close"].astype(float)
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    x_hh = _highest(h, 28)
    x_ll = _lowest(low, 28)
    num = (x_hh - x_ll).abs()
    den = c.diff().abs().rolling(28, min_periods=28).sum().replace(0, np.nan)
    x_vhf = num / den
    arr = x_vhf.to_numpy(dtype=float)
    out = np.where(arr > 0.3, 1.0, np.where(arr < 0.3, -1.0, 0.0))
    return pd.Series(out, index=ohlc.index)


def _chaikin_volatility_series(ohlc: pd.DataFrame, *, ema_period: int = 10, roc_period: int = 10) -> pd.Series:
    """Chaikin Volatility (VCI)：EMA(H-L) 相对 N 期前的变化率 %。"""
    hl = ohlc["high"].astype(float) - ohlc["low"].astype(float)
    rema = _ema(hl, ema_period)
    prev = rema.shift(roc_period).replace(0, np.nan)
    return (rema - prev) / prev * 100.0


def _vci_score(ohlc: pd.DataFrame) -> pd.Series:
    """
    P25 VCI（蔡金波幅）：涨势出现凸出 +1，跌势出现凸出 -1（±1）。
    凸出：前一根为 VCI 局部峰值（当根确认）；涨势/跌势：收盘在 5 日均线上下。
    """
    vci = _chaikin_volatility_series(ohlc, ema_period=10, roc_period=10)
    protrusion = (vci.shift(1) > vci.shift(2)) & (vci.shift(1) > vci)
    c = ohlc["close"].astype(float)
    ma5 = _sma(c, 5)
    uptrend = c > ma5
    downtrend = c < ma5
    return (protrusion & uptrend).astype(float) - (protrusion & downtrend).astype(float)


def _csi_series(ohlc: pd.DataFrame, length: int = 14) -> pd.Series:
    """
    Wilder Commodity Selection Index 简化序列（股票无合约乘数/保证金，仅 ADXR×ATR）。
    与 24 日 EMA 比较时，常数系数不影响正负号。
    """
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    c = ohlc["close"].astype(float)
    tr = _pine_tr(h, low, c)
    atr = _rma_pine(tr, length)
    up = h.diff()
    down = -low.diff()
    plus_dm = pd.Series(
        np.where(up.isna(), np.nan, np.where((up > down) & (up > 0), up, 0.0)),
        index=c.index,
    ).fillna(0.0)
    minus_dm = pd.Series(
        np.where(down.isna(), np.nan, np.where((down > up) & (down > 0), down, 0.0)),
        index=c.index,
    ).fillna(0.0)
    trur = _rma_pine(tr, length).replace(0, np.nan)
    plus = 100.0 * _rma_pine(plus_dm, length) / trur
    minus = 100.0 * _rma_pine(minus_dm, length) / trur
    plus = plus.fillna(0.0)
    minus = minus.fillna(0.0)
    s = (plus + minus).replace(0, 1.0)
    adx = 100.0 * _rma_pine((plus - minus).abs() / s, length)
    adxr = (adx + adx.shift(length)) / 2.0
    return adxr * atr


def _csi_score(ohlc: pd.DataFrame) -> pd.Series:
    """P27 CSI：>24 日 EMA +1，<=24 日 EMA -1（±1）。"""
    csi = _csi_series(ohlc)
    csi_ema = _ema(csi, 24)
    return (csi > csi_ema).astype(float) - (csi <= csi_ema).astype(float)


def _pucu_score(close: pd.Series, vol: pd.Series) -> pd.Series:
    pu = _ema(close, 13)
    cu = _ema(vol.fillna(0.0), 13)
    pu1 = pu.diff() / pu.shift(1).replace(0, np.nan) * 100.0
    cu1 = cu.diff() / cu.shift(1).replace(0, np.nan) * 100.0
    pucu = pu1.fillna(0.0) + cu1.fillna(0.0)
    return (pucu > pucu.shift(1)).astype(float) - (pucu < pucu.shift(1)).astype(float)


def _coerce_ohlcv(ohlcv: pd.DataFrame) -> pd.DataFrame:
    """标准化 open/high/low/close/volume，与 `compute_p_pine` 输入约定一致。"""
    need = {"open", "high", "low", "close"}
    cols_map = {str(c).lower(): c for c in ohlcv.columns}
    if not need.issubset(cols_map.keys()):
        raise ValueError("compute_p_pine requires columns: open, high, low, close (volume optional → 0)")
    if "volume" in cols_map:
        vol_s = pd.to_numeric(ohlcv[cols_map["volume"]], errors="coerce").astype(float).fillna(0.0)
    else:
        vol_s = pd.Series(0.0, index=ohlcv.index)

    return pd.DataFrame(
        {
            "open": pd.to_numeric(ohlcv[cols_map["open"]], errors="coerce").astype(float),
            "high": pd.to_numeric(ohlcv[cols_map["high"]], errors="coerce").astype(float),
            "low": pd.to_numeric(ohlcv[cols_map["low"]], errors="coerce").astype(float),
            "close": pd.to_numeric(ohlcv[cols_map["close"]], errors="coerce").astype(float),
            "volume": vol_s,
        },
        index=ohlcv.index,
    )


def _p_series_dict(ohlc: pd.DataFrame) -> dict[str, pd.Series]:
    """P01…P24+P25+P26+P27 子项（列名与 `pine_submetric_names()` 一致）。"""
    vol = ohlc["volume"]
    close = ohlc["close"]

    p01 = _ma_score(close, 3, 5)
    p02 = _ma_score(close, 5, 10)
    p03 = _ma_score(close, 12, 50)
    p04 = _kdj_score(ohlc)
    p05 = _macd_score(close)
    p06 = _trix_score(close)
    p07 = _dmi_score(ohlc)
    p08 = _rsi_score(close)
    p09 = _cci_score(close)
    p10 = _wr_score(ohlc)
    p11 = _osc_score(vol)
    p12 = _mom_score(close)
    p13 = _dpo_score(close)
    p14 = _bb_score(ohlc)
    p15 = _brar_score(ohlc)
    p16 = _vr_score(close, vol)
    p17 = _wvad_score(ohlc)
    p18 = _emv_score(ohlc)
    p19 = _fix_obv(close, vol)
    p20 = _fix_pvi(close, vol)
    p21 = _nvi_score(close, vol)
    p22 = _mass_score(ohlc)
    p23 = _cvi_score(ohlc)
    p24 = _vhf_score(ohlc)
    p25 = _vci_score(ohlc)
    p26 = _pucu_score(close, vol)
    p27 = _csi_score(ohlc)

    parts = [
        p01, p02, p03, p04, p05, p06, p07, p08, p09, p10, p11, p12, p13, p14, p15,
        p16, p17, p18, p19, p20, p21, p22, p23, p24, p25, p26, p27,
    ]
    names = pine_submetric_names()
    if len(parts) != len(names):
        raise RuntimeError("pine_submetric_names length mismatch vs P parts")
    return dict(zip(names, parts))


def compute_p_pine_components(ohlcv: pd.DataFrame) -> pd.DataFrame:
    """
    返回 P 各子项列 + ``P_total``，便于与 TradingView 导出按列对表。

    列顺序与 `pine_submetric_names()` 一致，最后一列为 ``P_total``（应等于 `compute_p_pine`）。
    """
    if ohlcv.empty:
        return pd.DataFrame()
    ohlc = _coerce_ohlcv(ohlcv)
    d = _p_series_dict(ohlc)
    df = pd.DataFrame(d)
    df["P_total"] = df.sum(axis=1).astype(float)
    return df


def compute_p_pine(ohlcv: pd.DataFrame) -> pd.Series:
    """
    返回与 ohlcv 索引对齐的 P 序列（P01+…+P24+P25+P26+P27），缺列时尽量用 nan 传播。
    """
    if ohlcv.empty:
        return pd.Series(dtype=float)
    ohlc = _coerce_ohlcv(ohlcv)
    ptot = sum(_p_series_dict(ohlc).values())
    return ptot.astype(float)


def pine_submetric_names() -> list[str]:
    return [
        "P01_MA_3_5",
        "P02_MA_5_10",
        "P03_MA_12_50",
        "P04_KDJ",
        "P05_MACD",
        "P06_TRIX",
        "P07_DMI_ADX",
        "P08_RSI",
        "P09_CCI",
        "P10_WR",
        "P11_OSC",
        "P12_MOM",
        "P13_DPO",
        "P14_BB",
        "P15_BRAR",
        "P16_VR",
        "P17_WVAD",
        "P18_EMV",
        "P19_OBV",
        "P20_PVI",
        "P21_NVI",
        "P22_MASS",
        "P23_CVI",
        "P24_VHF",
        "P25_VCI",
        "P26_PUCU",
        "P27_CSI",
    ]
