import json
import math
import time
from datetime import datetime, timezone, timedelta
import yfinance as yf

STOCKS = [
    ("0700", "騰訊控股", "0700.HK"),
    ("0981", "中芯國際", "0981.HK"),
    ("1810", "小米集團", "1810.HK"),
    ("3690", "美團-W", "3690.HK"),
    ("1888", "建滔積層板", "1888.HK"),
    ("2269", "藥明生物", "2269.HK"),
    ("1548", "金斯瑞生物", "1548.HK"),
    ("9992", "泡泡瑪特", "9992.HK"),
    ("1378", "中國宏橋", "1378.HK"),
    ("0388", "香港交易所", "0388.HK"),
]

RS_LEN = 20


def safe_float(val, default=0.0):
    try:
        f = float(val)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return default


def fetch_history_with_retry(ticker_str, retries=3):
    for attempt in range(retries):
        try:
            df = yf.Ticker(ticker_str).history(period="4mo", interval="1d", auto_adjust=False)
            if df is not None and not df.empty:
                df = df.dropna(subset=["Close"])
                if len(df) >= 2:
                    return df
        except Exception as e:
            print(f"[Warn] {ticker_str} attempt {attempt + 1} failed: {e}")
        time.sleep(1.5)
    return None


def calc_metrics(ticker_str):
    df = fetch_history_with_retry(ticker_str)
    if df is None:
        return None

    close = safe_float(df["Close"].iloc[-1])
    prev_close = safe_float(df["Close"].iloc[-2], close)
    open_p = safe_float(df["Open"].iloc[-1], close)
    high_p = safe_float(df["High"].iloc[-1], close)
    low_p = safe_float(df["Low"].iloc[-1], close)
    vol = safe_float(df["Volume"].iloc[-1], 0.0)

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

    hsi = calc_metrics("^HSI") or {"price": 0.0, "chg": 0.0, "roc": 0.0}

    items = []
    for code, name, ysym in STOCKS:
        m = calc_metrics(ysym)
        if m:
            items.append({"sym": code, "name": name, **m})
        else:
            print(f"[Error] Skipped {code} ({ysym})")

    payload = {
        "updatedAt": now_str,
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
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Saved data.json with {len(items)} stocks at {now_str}")


if __name__ == "__main__":
    main()
