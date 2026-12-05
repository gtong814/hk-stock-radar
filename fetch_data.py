import json
import math
import os
import re
import time
from datetime import datetime, timezone, timedelta
import pandas as pd
import requests
from bs4 import BeautifulSoup
import yfinance as yf

RS_LEN = 20
BATCH_SIZE = 60

# 內置熱門港股通核心名單 (100+ 隻，確保就算官網連唔到都唔會得返 8 隻)
CORE_GGT_STOCKS = [
    ("0001", "長和"), ("0002", "中電控股"), ("0003", "香港中華煤氣"), ("0005", "匯豐控股"),
    ("0006", "電能實業"), ("0011", "恒生銀行"), ("0012", "恒基地產"), ("0016", "新鴻基地產"),
    ("0017", "新世界發展"), ("0020", "商湯-W"), ("0027", "銀河娛樂"), ("0066", "港鐵公司"),
    ("0175", "吉利汽車"), ("0241", "阿里健康"), ("0267", "中信股份"), ("0268", "金蝶國際"),
    ("0285", "比亞迪電子"), ("0288", "萬洲國際"), ("0291", "華潤啤酒"), ("0386", "中國石油化工"),
    ("0388", "香港交易所"), ("0522", "ASMPT"), ("0669", "創科實業"), ("0688", "中國海外發展"),
    ("0697", "首程控股"), ("0700", "騰訊控股"), ("0728", "中國電信"), ("0762", "中國聯通"),
    ("0788", "中國鐵塔"), ("0823", "領展房產基金"), ("0836", "華潤電力"), ("0857", "中國石油股份"),
    ("0868", "信義玻璃"), ("0883", "中國海洋石油"), ("0902", "華能國際電力"), ("0916", "龍源電力"),
    ("0939", "建設銀行"), ("0941", "中國移動"), ("0960", "龍湖集團"), ("0968", "信義光能"),
    ("0981", "中芯國際"), ("0992", "聯想集團"), ("1024", "快手-W"), ("1038", "長江基建集團"),
    ("1088", "中國神華"), ("1093", "石藥集團"), ("1099", "國藥控股"), ("1109", "華潤置地"),
    ("1113", "長實集團"), ("1177", "中國生物製藥"), ("1211", "比亞迪股份"), ("1299", "友邦保險"),
    ("1347", "華虹半導體"), ("1378", "中國宏橋"), ("1398", "工商銀行"), ("1548", "金斯瑞生物"),
    ("1686", "新意網集團"), ("1772", "贛鋒鋰業"), ("1787", "山東黃金"), ("1810", "小米集團-W"),
    ("1816", "中廣核電力"), ("1818", "招金礦業"), ("1833", "平安好醫生"), ("1876", "百威亞太"),
    ("1888", "建滔積層板"), ("1928", "金沙中國"), ("1929", "周大福"), ("1997", "九龍倉置業"),
    ("2015", "理想汽車-W"), ("2020", "安踏體育"), ("2269", "藥明生物"), ("2313", "申洲國際"),
    ("2318", "中國平安"), ("2319", "蒙牛乳業"), ("2331", "李寧"), ("2333", "長城汽車"),
    ("2359", "藥明康德"), ("2382", "舜宇光學科技"), ("2388", "中銀香港"), ("2533", "黑芝麻智能"),
    ("2601", "中國太保"), ("2628", "中國人壽"), ("2899", "紫金礦業"), ("3396", "聯想控股"),
    ("3690", "美團-W"), ("3692", "翰森製藥"), ("3800", "協鑫科技"), ("3888", "金山軟件"),
    ("3968", "招商銀行"), ("3988", "中國銀行"), ("6160", "百濟神州"), ("6186", "中國飛鶴"),
    ("6618", "京東健康"), ("6690", "海爾智家"), ("6862", "海底撈"), ("9618", "京東集團-SW"),
    ("9626", "嗶哩嗶哩-W"), ("9633", "農夫山泉"), ("9660", "地平線機器人-W"), ("9698", "萬國數據-SW"),
    ("9866", "蔚來-SW"), ("9868", "小鵬汽車-W"), ("9880", "優必選"), ("9888", "百度集團-SW"),
    ("9961", "攜程集團-S"), ("9988", "阿里巴巴-W"), ("9992", "泡泡瑪特"), ("9999", "網易-S"),
]


def safe_float(val, default=0.0):
    try:
        f = float(val)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return default


def load_local_ggt_list():
    """若根目錄存在 ggt_list.txt (格式: 0700,騰訊控股)，優先讀取"""
    if not os.path.exists("ggt_list.txt"):
        return []
    stocks = []
    seen = set()
    with open("ggt_list.txt", "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 1 and parts[0].isdigit():
                code_int = int(parts[0])
                disp = f"{code_int:04d}"
                ysym = f"{code_int:04d}.HK"
                name = parts[1] if len(parts) > 1 else disp
                if ysym not in seen:
                    seen.add(ysym)
                    stocks.append((disp, name, ysym))
    return stocks


def get_ggt_stocks():
    local_list = load_local_ggt_list()
    if len(local_list) > 0:
        print(f"[Info] 使用本地 ggt_list.txt ({len(local_list)} 隻)")
        return local_list

    urls = [
        "https://www3.hkexnews.hk/sdw/search/mutualmarket_c.aspx?t=hk",
        "https://www2.hkexnews.hk/sdw/search/mutualmarket_c.aspx?t=hk",
        "https://www3.hkexnews.hk/sdw/search/mutualmarket.aspx?t=hk",
    ]
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "zh-HK,zh;q=0.9,en;q=0.8",
    }

    for url in urls:
        try:
            resp = requests.get(url, headers=headers, timeout=25)
            print(f"[Info] GET {url} -> HTTP {resp.status_code}, len={len(resp.text)}")
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")

            stocks = []
            seen = set()
            for tr in soup.find_all("tr"):
                tds = tr.find_all("td")
                if len(tds) < 2:
                    continue

                raw_code_txt = tds[0].get_text(" ", strip=True)
                raw_name_txt = tds[1].get_text(" ", strip=True)

                # 移除手機版欄位標籤字眼
                raw_code_txt = re.sub(r"股份代號[:：]?|Stock Code[:：]?", "", raw_code_txt).strip()
                raw_name_txt = re.sub(r"股份名稱[:：]?|Stock Name[:：]?", "", raw_name_txt).strip()

                m = re.fullmatch(r"0*(\d{1,5})", raw_code_txt)
                if not m:
                    continue

                code_int = int(m.group(1))
                if code_int <= 0 or code_int >= 10000:
                    continue

                disp_code = f"{code_int:04d}"
                ysym = f"{code_int:04d}.HK"
                if ysym not in seen and raw_name_txt:
                    seen.add(ysym)
                    stocks.append((disp_code, raw_name_txt, ysym))

            if len(stocks) > 100:
                print(f"[Info] 成功從 HKEXnews 取得 {len(stocks)} 隻港股通成分股")
                return stocks
            else:
                print(f"[Warn] {url} 只解析到 {len(stocks)} 隻，嘗試下一個來源")
        except Exception as e:
            print(f"[Warn] 讀取 {url} 失敗: {e}")

    print(f"[Warn] 改用內置核心港股通名單 ({len(CORE_GGT_STOCKS)} 隻)")
    return [(c, n, f"{int(c):04d}.HK") for c, n in CORE_GGT_STOCKS]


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

    hsi_df = yf.download("^HSI", period="4mo", interval="1d", auto_adjust=False, progress=False)
    if isinstance(hsi_df.columns, pd.MultiIndex):
        hsi_df = hsi_df.xs("^HSI", axis=1, level=-1) if "^HSI" in hsi_df.columns.get_level_values(-1) else hsi_df.droplevel(1, axis=1)
    hsi = calc_from_df(hsi_df) or {"price": 0.0, "chg": 0.0, "roc": 0.0}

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
