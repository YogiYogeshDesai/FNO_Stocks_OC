import os
import json
import requests
import pandas as pd
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import datetime as dt

# ====== CONFIG ======
TOKEN_SHEET_NAME = "Upstox_Option_Chain"
TOKEN_TAB_NAME = "CurrentExp.Dec15"
TOKEN_CELL = "B1"

FNO_SHEET_NAME = "Upstox_FNO_Stocks"
PREV_DATA_TAB_NAME = "FNO_PrevDay_Backup"

# 11 F&O Stocks (Name: Upstox Instrument Key)
STOCKS = {
    "MARUTI": "NSE_EQ|INE585B01010",
    "TCS": "NSE_EQ|INE467B01029",
    "DMART": "NSE_EQ|INE192R01011",
    "HAL": "NSE_EQ|INE066F01020",
    "HEROMOTOCO": "NSE_EQ|INE158A01026",
    "WAAREEENER": "NSE_EQ|INE377N01017",
    "INFY": "NSE_EQ|INE009A01021",
    "LT": "NSE_EQ|INE018A01030",
    "LTIM": "NSE_EQ|INE214T01019",
    "ICICIBANK": "NSE_EQ|INE090A01021",
    "KOTAKBANK": "NSE_EQ|INE237A01028",
}
# ====================

p1 = "https:" + "//spreadsheets." + "google." + "com/feeds"
p2 = "https:" + "//www." + "googleapis." + "com/auth/drive"
scope = [p1, p2]

creds_dict = json.loads(os.environ.get("GCP_CREDENTIALS"))
creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
client = gspread.authorize(creds)

token_sheet = client.open(TOKEN_SHEET_NAME).worksheet(TOKEN_TAB_NAME)
fno_spreadsheet = client.open(FNO_SHEET_NAME)

def get_or_create_tab(tab_title, rows="500", cols="25"):
    try:
        return fno_spreadsheet.worksheet(tab_title)
    except gspread.exceptions.WorksheetNotFound:
        return fno_spreadsheet.add_worksheet(title=tab_title, rows=rows, cols=cols)

prev_data_sheet = get_or_create_tab(PREV_DATA_TAB_NAME, rows="500", cols="25")

COLUMNS = [
    'C_Vol', 'C_PrevVol', 'C_PrevCls', 'C_PrevLow',
    'C_PrevHigh', 'C_Delta', 'C_OI_Chg', 'C_PrevOI', 'C_OI', 'C_LTP',
    'STRIKE',
    'P_LTP', 'P_OI', 'P_PrevOI', 'P_OI_Chg', 'P_Delta', 'P_PrevHigh',
    'P_PrevLow', 'P_PrevCls', 'P_PrevVol', 'P_Vol'
]

PREV_HEADERS = [
    "date", "stock_exp", "strike",
    "c_prev_vol", "c_prev_high", "c_prev_low", "c_prev_close",
    "p_prev_vol", "p_prev_high", "p_prev_low", "p_prev_close",
    "c_today_vol", "c_today_high", "c_today_low", "c_today_last",
    "p_today_vol", "p_today_high", "p_today_low", "p_today_last"
]

def load_prev_store():
    vals = prev_data_sheet.get_all_values()
    store = {}
    if len(vals) <= 6:
        return store
    header_c7 = (vals[6][2] if len(vals[6]) > 2 else "").strip()
    if header_c7 == "date":
        for r in vals[7:]:
            if len(r) >= 21 and r[3] and r[4]:
                try:
                    key = f"{r[3]}_{float(r[4])}"
                    store[key] = {
                        "date": r[2],
                        "c_prev_vol": float(r[5] or 0), "c_prev_high": float(r[6] or 0),
                        "c_prev_low": float(r[7] or 0), "c_prev_close": float(r[8] or 0),
                        "p_prev_vol": float(r[9] or 0), "p_prev_high": float(r[10] or 0),
                        "p_prev_low": float(r[11] or 0), "p_prev_close": float(r[12] or 0),
                        "c_today_vol": float(r[13] or 0), "c_today_high": float(r[14] or 0),
                        "c_today_low": float(r[15] or 0), "c_today_last": float(r[16] or 0),
                        "p_today_vol": float(r[17] or 0), "p_today_high": float(r[18] or 0),
                        "p_today_low": float(r[19] or 0), "p_today_last": float(r[20] or 0),
                    }
                except ValueError:
                    continue
    return store

def save_prev_store(store):
    rows = [PREV_HEADERS]
    for key in sorted(store.keys()):
        st_exp, stk = key.rsplit("_", 1)
        d = store[key]
        rows.append([
            d["date"], st_exp, float(stk),
            d["c_prev_vol"], d["c_prev_high"], d["c_prev_low"], d["c_prev_close"],
            d["p_prev_vol"], d["p_prev_high"], d["p_prev_low"], d["p_prev_close"],
            d["c_today_vol"], d["c_today_high"], d["c_today_low"], d["c_today_last"],
            d["p_today_vol"], d["p_today_high"], d["p_today_low"], d["p_today_last"]
        ])
    prev_data_sheet.clear()
    prev_data_sheet.update("C7", rows, value_input_option="USER_ENTERED")
    prev_data_sheet.batch_format([
        {"range": "C7:U7", "format": {"backgroundColor": {"red": 0.92, "green": 0.92, "blue": 0.92}, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}}
    ])
BASE_UPSTOX = "https:" + "//api." + "upstox." + "com/v2"
URL_CONTRACT = BASE_UPSTOX + "/option/contract"
URL_CHAIN = BASE_UPSTOX + "/option/chain"
URL_QUOTE = BASE_UPSTOX + "/market-quote/quotes"

def calculate_max_pain(df):
    if df.empty:
        return 0
    strikes = df['STRIKE'].tolist()
    min_pain = float('inf')
    mp_strike = strikes[0]
    for test_s in strikes:
        call_pain = sum(max(0.0, test_s - s) * oi for s, oi in zip(df['STRIKE'], df['C_OI']))
        put_pain = sum(max(0.0, s - test_s) * oi for s, oi in zip(df['STRIKE'], df['P_OI']))
        total_pain = call_pain + put_pain
        if total_pain < min_pain:
            min_pain = total_pain
            mp_strike = test_s
    return int(mp_strike) if float(mp_strike).is_integer() else mp_strike

def get_nearest_expiry(headers, inst_key, ist_now):
    try:
        resp = requests.get(URL_CONTRACT, params={"instrument_key": inst_key}, headers=headers, timeout=15)
        if resp.status_code == 200:
            contracts = resp.json().get("data", []) or []
            today_str = ist_now.strftime("%Y-%m-%d")
            expiries = sorted(list(set(
                c.get("expiry") for c in contracts
                if c.get("expiry") and c.get("expiry") >= today_str
            )))
            return expiries[0] if expiries else None
    except Exception as e:
        print(f"Expiry error ({inst_key}): {e}")
    return None

def fetch_stock_data(stock_name, inst_key, headers, ist_now, prev_store):
    expiry_date = get_nearest_expiry(headers, inst_key, ist_now)
    if not expiry_date:
        print(f"⚠️ Expiry not found for {stock_name}")
        return None

    spot, net_change = 0.0, 0.0
    try:
        q_resp = requests.get(URL_QUOTE, params={"instrument_key": inst_key}, headers=headers, timeout=15)
        if q_resp.status_code == 200:
            q_data = q_resp.json().get("data", {}) or {}
            for _, item in q_data.items():
                spot = float(item.get("last_price", 0) or 0)
                prev = float((item.get("ohlc", {}) or {}).get("close", 0) or item.get("close_price", 0) or 0)
                net_change = float(item.get("net_change", 0) or 0)
                if net_change == 0 and spot > 0 and prev > 0:
                    net_change = spot - prev
                break
    except Exception as e:
        print(f"Quote error ({stock_name}): {e}")

    try:
        resp = requests.get(URL_CHAIN, params={"instrument_key": inst_key, "expiry_date": expiry_date}, headers=headers, timeout=30)
    except Exception as e:
        print(f"⚠️ Timeout for {stock_name}: {e}")
        return None
    if resp.status_code != 200:
        print(f"❌ HTTP {resp.status_code} for {stock_name}")
        return None

    oc = resp.json().get("data", []) or []
    if not oc:
        return None

    oc_spot = 0
    for item in oc:
        if item.get('underlying_spot_price', 0):
            oc_spot = float(item.get('underlying_spot_price', 0))
            break
    final_spot = spot if spot > 0 else oc_spot

    # ટેબલ માટે 5 ઉપર અને 5 નીચે (કુલ 11 સ્ટ્રાઈક)
    oc_sorted = sorted(oc, key=lambda x: float(x.get('strike_price', 0)))
    if final_spot > 0 and oc_sorted:
        atm_idx = min(range(len(oc_sorted)), key=lambda i: abs(float(oc_sorted[i].get('strike_price', 0)) - final_spot))
        oc_filtered = oc_sorted[max(0, atm_idx - 5):min(len(oc_sorted), atm_idx + 6)]
    else:
        oc_filtered = oc_sorted[:11]

    today_str = ist_now.strftime("%Y-%m-%d")
    rows = []

    for item in oc_filtered:
        strike = float(item.get('strike_price', 0))
        cm = item.get('call_options', {}).get('market_data', {}) or {}
        cg = item.get('call_options', {}).get('option_greeks', {}) or {}
        pm = item.get('put_options', {}).get('market_data', {}) or {}
        pg = item.get('put_options', {}).get('option_greeks', {}) or {}

        c_vol = float(cm.get('volume', 0) or 0)
        c_oi = int(cm.get('oi', 0) or 0)
        c_prev_oi = int(cm.get('prev_oi', 0) or 0)
        c_oi_chg = c_oi - c_prev_oi
        c_ltp = float(cm.get('ltp', 0) or 0)
        c_api_close = float(cm.get('close_price', 0) or 0)

        p_vol = float(pm.get('volume', 0) or 0)
        p_oi = int(pm.get('oi', 0) or 0)
        p_prev_oi = int(pm.get('prev_oi', 0) or 0)
        p_oi_chg = p_oi - p_prev_oi
        p_ltp = float(pm.get('ltp', 0) or 0)
        p_api_close = float(pm.get('close_price', 0) or 0)

        key = f"{stock_name}-{expiry_date}_{strike}"
        rec = prev_store.get(key)

        if not rec:
            rec = {
                "date": today_str,
                "c_prev_vol": 0, "c_prev_high": 0, "c_prev_low": 0, "c_prev_close": c_api_close,
                "p_prev_vol": 0, "p_prev_high": 0, "p_prev_low": 0, "p_prev_close": p_api_close,
                "c_today_vol": c_vol, "c_today_high": c_ltp, "c_today_low": c_ltp, "c_today_last": c_ltp,
                "p_today_vol": p_vol, "p_today_high": p_ltp, "p_today_low": p_ltp, "p_today_last": p_ltp,
            }
        else:
            if rec["date"] != today_str:
                rec["c_prev_vol"] = rec["c_today_vol"]
                rec["c_prev_high"] = rec["c_today_high"]
                rec["c_prev_low"] = rec["c_today_low"]
                rec["c_prev_close"] = c_api_close if c_api_close > 0 else rec["c_today_last"]
                rec["p_prev_vol"] = rec["p_today_vol"]
                rec["p_prev_high"] = rec["p_today_high"]
                rec["p_prev_low"] = rec["p_today_low"]
                rec["p_prev_close"] = p_api_close if p_api_close > 0 else rec["p_today_last"]
                rec["date"] = today_str
                rec["c_today_vol"], rec["c_today_high"], rec["c_today_low"], rec["c_today_last"] = c_vol, c_ltp, c_ltp, c_ltp
                rec["p_today_vol"], rec["p_today_high"], rec["p_today_low"], rec["p_today_last"] = p_vol, p_ltp, p_ltp, p_ltp
            else:
                rec["c_today_vol"] = max(rec["c_today_vol"], c_vol)
                if c_ltp > 0:
                    rec["c_today_high"] = max(rec["c_today_high"], c_ltp)
                    rec["c_today_low"] = c_ltp if rec["c_today_low"] == 0 else min(rec["c_today_low"], c_ltp)
                rec["c_today_last"] = c_ltp
                if c_api_close > 0 and rec["c_prev_close"] == 0:
                    rec["c_prev_close"] = c_api_close

                rec["p_today_vol"] = max(rec["p_today_vol"], p_vol)
                if p_ltp > 0:
                    rec["p_today_high"] = max(rec["p_today_high"], p_ltp)
                    rec["p_today_low"] = p_ltp if rec["p_today_low"] == 0 else min(rec["p_today_low"], p_ltp)
                rec["p_today_last"] = p_ltp
                if p_api_close > 0 and rec["p_prev_close"] == 0:
                    rec["p_prev_close"] = p_api_close

        prev_store[key] = rec

        rows.append([
            c_vol, rec["c_prev_vol"], rec["c_prev_close"], rec["c_prev_low"],
            rec["c_prev_high"], cg.get('delta', 0), c_oi_chg, c_prev_oi, c_oi, c_ltp,
            strike,
            p_ltp, p_oi, p_prev_oi, p_oi_chg, pg.get('delta', 0), rec["p_prev_high"],
            rec["p_prev_low"], rec["p_prev_close"], rec["p_prev_vol"], p_vol
        ])

    df = pd.DataFrame(rows, columns=COLUMNS).fillna(0).sort_values('STRIKE').reset_index(drop=True)
    if df.empty:
        return None

    # ATM સ્ટ્રાઈકથી 2 ઉપર અને 2 નીચે (કુલ 5 સ્ટ્રાઈક) નો હિસ્સો Call/Put Writing માટે
    df['STRIKE'] = pd.to_numeric(df['STRIKE'], errors='coerce')
    atm_pos = int((df['STRIKE'] - float(final_spot)).abs().idxmin()) if final_spot > 0 else len(df) // 2
    s_start = max(0, atm_pos - 2)
    s_end = min(len(df), atm_pos + 3)
    near_df = df.iloc[s_start:s_end]

    near_call_oi = int(near_df['C_OI'].sum())
    near_put_oi = int(near_df['P_OI'].sum())
    is_bullish = near_put_oi > near_call_oi
    pcr_val = round(near_put_oi / near_call_oi, 2) if near_call_oi > 0 else 0.0

    return {
        "stock_name": stock_name,
        "expiry_date": expiry_date,
        "final_spot": final_spot,
        "net_change": net_change,
        "df": df,
        "atm_pos": atm_pos,
        "s_start": s_start,
        "s_end": s_end,
        "near_call_oi": near_call_oi,
        "near_put_oi": near_put_oi,
        "is_bullish": is_bullish,
        "pcr_val": pcr_val
    }
def write_stock_block(target_sheet, data, ist_now, offset=0):
    stock_name = data["stock_name"]
    expiry_date = data["expiry_date"]
    final_spot = data["final_spot"]
    net_change = data["net_change"]
    df = data["df"]
    atm_pos = data["atm_pos"]
    s_start = data["s_start"]
    s_end = data["s_end"]
    near_call_oi = data["near_call_oi"]
    near_put_oi = data["near_put_oi"]
    is_bullish = data["is_bullish"]

    max_pain_val = calculate_max_pain(df)

    r1, r2, r3, r4, r5, r6, r7, r8 = 1+offset, 2+offset, 3+offset, 4+offset, 5+offset, 6+offset, 7+offset, 8+offset
    last_row = r7 + len(df)

    # 2 ઉપર અને 2 નીચેની ચોક્કસ Google Sheet રો (Rows)
    sum_r1 = r8 + s_start
    sum_r2 = r8 + s_end - 1

    target_sheet.batch_clear([f"A{r1}:W{last_row + 1}"])
    try:
        target_sheet.unmerge_cells(f"A{r4}:W{r4}")
    except:
        pass

    now_str = ist_now.strftime("%I:%M:%S %p")
    change_str = f"{net_change:+.2f}"

    near_df = df.iloc[s_start:s_end]
    today_call_chg = int(near_df['C_OI_Chg'].sum())
    today_put_chg = int(near_df['P_OI_Chg'].sum())

    is_today_bullish = today_put_chg > today_call_chg
    today_trend_text = "TODAY BULLISH (PUT ADD)" if is_today_bullish else "TODAY BEARISH (CALL ADD)"

    try:
        target_sheet.merge_cells(f"L{r4}:N{r4}")
    except:
        pass

    updates = [
        {"range": f"C{r1}", "values": [[stock_name]]},
        {"range": f"F{r1}", "values": [["Last Update:"]]},
        {"range": f"G{r1}", "values": [[now_str]]},
        {"range": f"C{r2}", "values": [[expiry_date]]},
        {"range": f"E{r2}", "values": [["Max Pain:"]]},
        {"range": f"F{r2}", "values": [[max_pain_val]]},
        {"range": f"C{r3}", "values": [[f"{float(final_spot):.2f}"]]},
        {"range": f"C{r4}", "values": [[change_str]]},
        {"range": f"I{r4}", "values": [["Call Writing:"]]},
        {"range": f"K{r4}", "values": [[f"=SUM(K{sum_r1}:K{sum_r2})"]]},
        {"range": f"L{r4}", "values": [[f'=IF(O{r4}>K{r4}, "PUT WRITING (BULLISH)", "CALL WRITING (BEARISH)")']]},
        {"range": f"O{r4}", "values": [[f"=SUM(O{sum_r1}:O{sum_r2})"]]},
        {"range": f"P{r4}", "values": [["Put Writing:"]]},
        {"range": f"M{r5}", "values": [["PCR"]]},
        {"range": f"O{r5}", "values": [[f"=IFERROR(ROUND(O{r4}/K{r4}, 2), 0)"]]},
        {"range": f"Q{r5}", "values": [["Today OI Chg:"]]},
        {"range": f"R{r5}", "values": [[f"{today_call_chg:+}"]]},
        {"range": f"S{r5}", "values": [[f"{today_put_chg:+}"]]},
        {"range": f"T{r5}", "values": [[today_trend_text]]},
        {"range": f"C{r6}", "values": [[f"=SUM(C{r8}:C{last_row})"]]},
        {"range": f"K{r6}", "values": [[f"=SUM(K{r8}:K{last_row})"]]},
        {"range": f"M{r6}", "values": [["TOTAL OI"]]},
        {"range": f"O{r6}", "values": [[f"=SUM(O{r8}:O{last_row})"]]},
        {"range": f"W{r6}", "values": [[f"=SUM(W{r8}:W{last_row})"]]},
        {"range": f"C{r7}", "values": [COLUMNS] + df.values.tolist()}
    ]
    target_sheet.batch_update(updates, value_input_option="USER_ENTERED")

    red_bg = {"red": 0.96, "green": 0.80, "blue": 0.80}
    green_bg = {"red": 0.72, "green": 0.88, "blue": 0.80}
    dark_red_bg = {"red": 0.90, "green": 0.45, "blue": 0.45}
    dark_green_bg = {"red": 0.40, "green": 0.80, "blue": 0.55}
    bright_green_bg = {"red": 0.55, "green": 0.95, "blue": 0.65}
    mp_bg = {"red": 1.0, "green": 0.88, "blue": 0.65}
    banner_bg = green_bg if is_bullish else red_bg
    today_bg = green_bg if is_today_bullish else red_bg

    formats = [
        {"range": f"C{r1}", "format": {"backgroundColor": green_bg if is_bullish else {"red": 0.85, "green": 0.92, "blue": 1.0}, "textFormat": {"bold": True, "fontSize": 11}, "horizontalAlignment": "CENTER"}},
        {"range": f"E{r2}", "format": {"textFormat": {"bold": True}, "horizontalAlignment": "RIGHT"}},
        {"range": f"F{r2}", "format": {"backgroundColor": mp_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"C{r3}", "format": {"backgroundColor": red_bg, "textFormat": {"bold": True}}},
        {"range": f"C{r4}", "format": {"backgroundColor": green_bg if net_change >= 0 else red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"I{r4}:P{r4}", "format": {"textFormat": {"bold": True}}},
        {"range": f"K{r4}", "format": {"backgroundColor": red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"O{r4}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"L{r4}:N{r4}", "format": {"backgroundColor": banner_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"C{r6}", "format": {"backgroundColor": red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"W{r6}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"Q{r5}", "format": {"textFormat": {"bold": True}}},
        {"range": f"R{r5}", "format": {"backgroundColor": red_bg if today_call_chg >= 0 else green_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"S{r5}", "format": {"backgroundColor": green_bg if today_put_chg >= 0 else red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"T{r5}", "format": {"backgroundColor": today_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"C{r7}:W{r7}", "format": {"backgroundColor": {"red": 0.92, "green": 0.92, "blue": 0.92}, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"M{r8}:M{last_row}", "format": {"textFormat": {"bold": True, "fontSize": 12}, "horizontalAlignment": "CENTER", "numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"E{r8}:G{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"L{r8}:L{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"N{r8}:N{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"S{r8}:U{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}}
    ]

    atm_row_num = r8 + atm_pos
    formats.append({"range": f"C{atm_row_num}:W{atm_row_num}", "format": {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}, "textFormat": {"bold": True}}})
    formats.append({"range": f"M{atm_row_num}", "format": {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}, "textFormat": {"bold": True, "fontSize": 12}}})

    max_c_idx = int(df['C_OI'].idxmax())
    max_p_idx = int(df['P_OI'].idxmax())
    formats.append({"range": f"K{r8 + max_c_idx}", "format": {"backgroundColor": dark_red_bg, "textFormat": {"bold": True}}})
    formats.append({"range": f"O{r8 + max_p_idx}", "format": {"backgroundColor": dark_green_bg, "textFormat": {"bold": True}}})

    for idx, row in df.iterrows():
        curr_r = r8 + idx
        if row['C_OI_Chg'] < 0:
            formats.append({"range": f"I{curr_r}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}}})
        elif row['C_OI_Chg'] > 0:
            formats.append({"range": f"I{curr_r}", "format": {"backgroundColor": red_bg}})
        if row['P_OI_Chg'] > 0:
            formats.append({"range": f"Q{curr_r}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}}})
        elif row['P_OI_Chg'] < 0:
            formats.append({"range": f"Q{curr_r}", "format": {"backgroundColor": red_bg}})
        if row['C_PrevHigh'] > 0 and row['C_LTP'] > row['C_PrevHigh']:
            formats.append({"range": f"L{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
        if row['C_PrevVol'] > 0 and row['C_Vol'] > row['C_PrevVol']:
            formats.append({"range": f"C{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
        if row['P_PrevHigh'] > 0 and row['P_LTP'] > row['P_PrevHigh']:
            formats.append({"range": f"N{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
        if row['P_PrevVol'] > 0 and row['P_Vol'] > row['P_PrevVol']:
            formats.append({"range": f"W{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})

    target_sheet.batch_format(formats)

def run_fno():
    ist_now = dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)
    # mins = ist_now.hour * 60 + ist_now.minute
    # if ist_now.weekday() >= 5 or mins < 540 or mins > 945:
    #     print("⏸️ Market closed. Skipping FNO update.")
    #     return

    token = (token_sheet.acell(TOKEN_CELL).value or "").strip()
    if not token:
        print("❌ B1 માં access_token નથી.")
        return

    headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
    prev_store = load_prev_store()

    all_stocks_data = []
    for stock_name, inst_key in STOCKS.items():
        s_data = fetch_stock_data(stock_name, inst_key, headers, ist_now, prev_store)
        if s_data:
            all_stocks_data.append(s_data)

    # Bullish સ્ટોક્સ સૌથી ઉપર (અને તેમાં વધુ PCR વાળા સૌથી પહેલા) ગોઠવો
    all_stocks_data.sort(key=lambda x: (x["is_bullish"], x["pcr_val"]), reverse=True)

    fno_sheet = get_or_create_tab("FNO_Stocks", rows="600", cols="25")
    for idx, s_data in enumerate(all_stocks_data):
        write_stock_block(fno_sheet, s_data, ist_now, offset=idx * 20)
        print(f"✅ #{idx+1} {s_data['stock_name']} ({'BULLISH' if s_data['is_bullish'] else 'BEARISH'} | PCR={s_data['pcr_val']})")

    try:
        fno_sheet.columns_auto_resize(2, 23)
    except:
        pass

    save_prev_store(prev_store)

if __name__ == "__main__":
    run_fno()
