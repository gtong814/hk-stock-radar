import json
from datetime import datetime, timezone, timedelta
import yfinance as yf

STOCKS = [
    ("0700", "騰訊控股", "0700.HK"),
    ("0981", "中芯國際", "0981.HK"),
    ("1810", "小米集團", "1810.HK"),
    ("3690", "美團-W",   "3690.HK"),
    ("1888", "建滔積層板", "1888.HK"),
    ("2269", "藥明生物", "2269.HK"),
    ("1548", "金斯瑞生物", "1548.HK"),
    ("9992", "泡泡瑪特", "9992.HK"),
    ("1378", "中國宏橋", "1378.HK"),
    ("0388", "香港交易所", "0388.HK"),
]

RS_LEN = 20

def calc_metrics(ticker_str):
    df = yf.Ticker(ticker_str).history(period="4mo", interval="1d")
    if df is None or len(df) < 2:
        return None

    close = float(df["Close"].iloc[-1])
    prev_close = float(df["Close"].iloc[-2])
    open_p = float(df["Open"].iloc[-1])
    high_p = float(df["High"].iloc[-1])
    low_p = float(df["Low"].iloc[-1])
    vol = float(df["Volume"].iloc[-1])

    chg = ((close - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0
    op_chg = ((close - open_p) / open_p * 100.0) if open_p > 0 else 0.0

    sma20_vol = float(df["Volume"].tail(20).mean()) if len(df) >= 20 else float(df["Volume"].mean())
    prev_sma20_vol = float(df["Volume"].iloc[-21:-1].mean()) if len(df) >= 21 else sma20_vol
    rv_day = vol / sma20_vol if sma20_vol > 0 else 1.0
    rv_prev = vol / prev_sma20_vol if prev_sma20_vol > 0 else 1.0
    rvat = max(rv_day, rv_prev)

    cpos = ((close - low_p) / (high_p - low_p) * 100.0) if (high_p - low_p) > 0 else 50.0

    sma20 = float(df["Close"].tail(20).mean()) if len(df) >= 20 else close
    sma50 = float(df["Close"].tail(50).mean()) if len(df) >= 50 else sma20
    tok = (close > sma20) and (sma20 > sma50)

    roc = 0.0
    if len(df) > RS_LEN:
        past_c = float(df["Close"].iloc[-(RS_LEN + 1)])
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

    hsi = calc_metrics("^HSI") or {"price": 0, "chg": 0, "roc": 0}

    items = []
    for code, name, ysym in STOCKS:
        m = calc_metrics(ysym)
        if m:
            items.append({
                "sym": code,
                "name": name,
                **m
            })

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

if __name__ == "__main__":
    main()
