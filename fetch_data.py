import json
import math
import time
from datetime import datetime, timezone, timedelta
import pandas as pd
import yfinance as yf

RS_LEN = 20
BATCH_SIZE = 80

FALLBACK_STOCKS = [
    ("0700", "騰訊控股", "0700.HK"),
    ("0981", "中芯國際", "0981.HK"),
    ("1810", "小米集團", "1810.HK"),
    ("3690", "美團-W", "3690.HK"),
    ("9988", "阿里巴巴-W", "9988.HK"),
    ("9992", "泡泡瑪特", "9992.HK"),
    ("0388", "香港交易所", "0388.HK"),
]


def safe_float(val, default=0.0):
    try:
        f = float(val)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return default


def get_ggt_stocks():
    """透過 akshare 自動獲取最新港股通成分股名單"""
    try:
        import akshare as ak
        df = ak.stock_hk_ggt_components_em()
        stocks = []
        seen = set()
        for _, row in df.iterrows():
            raw_code = str(row["代码"]).strip()
            name = str(row["名称"]).strip()
            if not raw_code.isdigit():
                continue
            code_int = int(raw_code)
            disp_code = f"{code_int:04d}"
            ysym = f"{code_int:04d}.HK"
            if ysym not in seen:
                seen.add(ysym)
                stocks.append((disp_code, name, ysym))
        if len(stocks) > 50:
            print(f"[Info] 成功取得 {len(stocks)} 隻港股通成分股")
            return stocks
    except Exception as e:
        print(f"[Warn] akshare 獲取港股通名單失敗，改用備用名單: {e}")
    return FALLBACK_STOCKS


def calc_from_df(df):
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    if len(df) < 2:
        return None

    close = safe_float(df["Close"].iloc[-1])
    prev_close = safe_float(df["Close"].iloc[-2], close)
    open_p = safe_float(df["Open"].iloc[-1], close)
    high_p = safe_float(df["High"].iloc[-1], close)
    low_p = safe_float(df["Low"].iloc[-1], close)
    vol = safe_float(df["Volume"].iloc[-1], 0.0)

    if close <= 0:
        return None

    chg = ((close - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0
    op_chg = ((close - open_p) / open_p * 100.0) if open_p > 0 else 0.0

    vol_series = df["Volume"].fillna(0.0)
    sma20_vol = safe_float(vol_series.tail(20).mean(), 0.0)
    prev_sma20_vol = (
        safe_float(vol_series.iloc[-21:-1].mean(), sma20_vol)
        if len(vol_series) >= 21
        else sma20_vol
    )

    rv_day = (vol / sma20_vol) if sma20_vol > 0 else 1.0
    rv_prev = (vol / prev_sma20_vol) if prev_sma20_vol > 0 else 1.0
    rvat = max(rv_day, rv_prev)

    cpos = ((close - low_p) / (high_p - low_p) * 100.0) if (high_p - low_p) > 0 else 50.0

    sma20 = safe_float(df["Close"].tail(20).mean(), close)
    sma50 = safe_float(df["Close"].tail(50).mean(), sma20)
    tok = (close > sma20) and (sma20 > sma50)

    roc = 0.0
    if len(df) > RS_LEN:
        past_c = safe_float(df["Close"].iloc[-(RS_LEN + 1)], 0.0)
        if past_c > 0:
            roc = (close - past_c) / past_c * 100.0

    return {
        "price": round(close, 2),
        "chg": round(chg, 2),
        "op": round(op_chg, 2),
        "rv": round(rvat, 2),
        "cp": round(cpos, 1),
        "tok": bool(tok),
        "roc": round(roc, 2),
    }


def main():
    hkt = timezone(timedelta(hours=8))
    now_str = datetime.now(hkt).strftime("%Y-%m-%d %H:%M:%S HKT")

    # 1. 抓取恒指基準
    hsi_df = yf.download("^HSI", period="4mo", interval="1d", auto_adjust=False, progress=False)
    if isinstance(hsi_df.columns, pd.MultiIndex):
        hsi_df = hsi_df.xs("^HSI", axis=1, level=-1) if "^HSI" in hsi_df.columns.get_level_values(-1) else hsi_df.droplevel(1, axis=1)
    hsi = calc_from_df(hsi_df) or {"price": 0.0, "chg": 0.0, "roc": 0.0}

    # 2. 取得港股通名單並分批下載
    stock_list = get_ggt_stocks()
    items = []

    for i in range(0, len(stock_list), BATCH_SIZE):
        batch = stock_list[i : i + BATCH_SIZE]
        tickers = [x[2] for x in batch]
        print(f"[Info] 下載批次 {i // BATCH_SIZE + 1} ({len(tickers)} 隻)...")

        try:
            data = yf.download(
                tickers,
                period="4mo",
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                threads=True,
                progress=False,
            )
        except Exception as e:
            print(f"[Warn] 批次下載失敗: {e}")
            continue

        for code, name, ysym in batch:
            try:
                if len(tickers) == 1:
                    sub_df = data
                elif ysym in data.columns.get_level_values(0):
                    sub_df = data[ysym]
                else:
                    continue

                m = calc_from_df(sub_df)
                if m:
                    items.append({"sym": code, "name": name, **m})
            except Exception:
                continue

        time.sleep(1.0)

    payload = {
        "updatedAt": now_str,
        "totalCount": len(items),
        "bench": {
            "sym": "HSI",
            "name": "恒生指數",
            "price": hsi["price"],
            "chg": hsi["chg"],
            "roc": hsi["roc"],
        },
        "stocks": items,
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))

    print(f"[Done] 成功輸出 {len(items)} 隻港股通數據至 data.json ({now_str})")


if __name__ == "__main__":
    main()
