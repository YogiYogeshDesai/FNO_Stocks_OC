import os
import json
import requests
import pandas as pd
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import datetime as dt

# ====== CONFIG ======
TOKEN_SHEET_NAME = "Upstox_Option_Chain"   # જ્યાં B1 માં Token છે
TOKEN_TAB_NAME = "CurrentExp.Dec15"
TOKEN_CELL = "B1"

FNO_SHEET_NAME = "Upstox_FNO_Stocks"       # નવી Google Sheet નું નામ
PREV_DATA_TAB_NAME = "FNO_PrevDay_Backup"

# અહીં તમે નવા F&O સ્ટોક્સ ઉમેરી શકો છો (Name: Instrument_Key)
STOCKS = {
    "MARUTI": "NSE_EQ|INE585B01010",
    "TCS": "NSE_EQ|INE467B01029",
}
# ====================

p1 = "https:" + "//spreadsheets." + "google." + "com/feeds"
p2 = "https:" + "//www." + "googleapis." + "com/auth/drive"
scope = [p1, p2]

creds_dict = json.loads(os.environ.get("GCP_CREDENTIALS"))
creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
client = gspread.authorize(creds)

# Token પહેલી શીટમાંથી વાંચો
token_sheet = client.open(TOKEN_SHEET_NAME).worksheet(TOKEN_TAB_NAME)
fno_spreadsheet = client.open(FNO_SHEET_NAME)

def get_or_create_tab(tab_title, rows="60", cols="25"):
    try:
        return fno_spreadsheet.worksheet(tab_title)
    except gspread.exceptions.WorksheetNotFound:
        return fno_spreadsheet.add_worksheet(title=tab_title, rows=rows, cols=cols)

prev_data_sheet = get_or_create_tab(PREV_DATA_TAB_NAME, rows="500", cols="25")

COLUMNS = [
    'call_vol Today', 'call_vol Prevday', 'call_prevclose', 'call_prevlow',
    'call_prevhigh', 'call_delta', 'call_oi_chg', 'call_prev_oi', 'call_oi', 'call_ltp',
    'strike',
    'put_ltp', 'put_oi', 'put_prev_oi', 'put_oi_chg', 'put_delta', 'put_prevhigh',
    'put_prevlow', 'put_prevclose', 'put_vol Prevday', 'put_vol Today'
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
    strikes = df['strike'].tolist()
    min_pain = float('inf')
    mp_strike = strikes[0]
    for test_s in strikes:
        call_pain = sum(max(0.0, test_s - s) * oi for s, oi in zip(df['strike'], df['call_oi']))
        put_pain = sum(max(0.0, s - test_s) * oi for s, oi in zip(df['strike'], df['put_oi']))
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

def update_single_stock(stock_name, inst_key, headers, ist_now, prev_store):
    expiry_date = get_nearest_expiry(headers, inst_key, ist_now)
    if not expiry_date:
        print(f"⚠️ Expiry not found for {stock_name}")
        return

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
        return
    if resp.status_code != 200:
        print(f"❌ HTTP {resp.status_code} for {stock_name}")
        return

    oc = resp.json().get("data", []) or []
    if not oc:
        return

    oc_spot = 0
    for item in oc:
        if item.get('underlying_spot_price', 0):
            oc_spot = float(item.get('underlying_spot_price', 0))
            break
    final_spot = spot if spot > 0 else oc_spot

    # Current Price થી 5 ઉપર અને 5 નીચે (કુલ 11 સ્ટ્રાઈક)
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
    df = pd.DataFrame(rows, columns=COLUMNS).fillna(0).sort_values('strike').reset_index(drop=True)
    max_pain_val = calculate_max_pain(df)
    target_sheet = get_or_create_tab(stock_name, rows="40", cols="25")

    last_row = 7 + len(df)
    target_sheet.batch_clear([f"A1:W{last_row + 2}"])
    try:
        target_sheet.unmerge_cells("A4:W4")
    except:
        pass

    now_str = ist_now.strftime("%I:%M:%S %p")
    change_str = f"{net_change:+.2f}"

    near_call_oi = int(df['call_oi'].sum())
    near_put_oi = int(df['put_oi'].sum())
    today_call_chg = int(df['call_oi_chg'].sum())
    today_put_chg = int(df['put_oi_chg'].sum())

    is_bullish = near_put_oi > near_call_oi
    is_today_bullish = today_put_chg > today_call_chg
    today_trend_text = "TODAY BULLISH (PUT ADD)" if is_today_bullish else "TODAY BEARISH (CALL ADD)"

    try:
        target_sheet.merge_cells("L4:N4")
    except:
        pass

    updates = [
        {"range": "C1", "values": [[stock_name]]},
        {"range": "F1", "values": [["Last Update:"]]},
        {"range": "G1", "values": [[now_str]]},
        {"range": "C2", "values": [[expiry_date]]},
        {"range": "E2", "values": [["Max Pain:"]]},
        {"range": "F2", "values": [[max_pain_val]]},
        {"range": "C3", "values": [[f"{float(final_spot):.2f}"]]},
        {"range": "C4", "values": [[change_str]]},
        {"range": "I4", "values": [["Call Writing:"]]},
        {"range": "K4", "values": [[f"=SUM(K8:K{last_row})"]]},
        {"range": "L4", "values": [['=IF(O4>K4, "PUT WRITING (BULLISH)", "CALL WRITING (BEARISH)")']]},
        {"range": "O4", "values": [[f"=SUM(O8:O{last_row})"]]},
        {"range": "P4", "values": [["Put Writing:"]]},
        {"range": "M5", "values": [["PCR"]]},
        {"range": "O5", "values": [[f"=IFERROR(ROUND(O4/K4, 2), 0)"]]},
        {"range": "Q5", "values": [["Today OI Chg:"]]},
        {"range": "R5", "values": [[f"{today_call_chg:+}"]]},
        {"range": "S5", "values": [[f"{today_put_chg:+}"]]},
        {"range": "T5", "values": [[today_trend_text]]},
        {"range": "C6", "values": [[f"=SUM(C8:C{last_row})"]]},
        {"range": "K6", "values": [[f"=SUM(K8:K{last_row})"]]},
        {"range": "M6", "values": [["TOTAL OI"]]},
        {"range": "O6", "values": [[f"=SUM(O8:O{last_row})"]]},
        {"range": "W6", "values": [[f"=SUM(W8:W{last_row})"]]},
        {"range": "C7", "values": [COLUMNS] + df.values.tolist()}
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
        {"range": "C1", "format": {"backgroundColor": {"red": 0.85, "green": 0.92, "blue": 1.0}, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "E2", "format": {"textFormat": {"bold": True}, "horizontalAlignment": "RIGHT"}},
        {"range": "F2", "format": {"backgroundColor": mp_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "C3", "format": {"backgroundColor": red_bg, "textFormat": {"bold": True}}},
        {"range": "C4", "format": {"backgroundColor": green_bg if net_change >= 0 else red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "I4:P4", "format": {"textFormat": {"bold": True}}},
        {"range": "K4", "format": {"backgroundColor": red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "O4", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "L4:N4", "format": {"backgroundColor": banner_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "C6", "format": {"backgroundColor": red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "W6", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "R5", "format": {"backgroundColor": red_bg if today_call_chg >= 0 else green_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "S5", "format": {"backgroundColor": green_bg if today_put_chg >= 0 else red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "T5", "format": {"backgroundColor": today_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": "C7:W7", "format": {"backgroundColor": {"red": 0.92, "green": 0.92, "blue": 0.92}, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"E8:G{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"L8:N{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"S8:U{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}}
    ]

    if final_spot > 0 and not df.empty:
        df['strike'] = pd.to_numeric(df['strike'], errors='coerce')
        atm_row_num = 8 + int((df['strike'] - float(final_spot)).abs().idxmin())
        formats.append({"range": f"C{atm_row_num}:W{atm_row_num}", "format": {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}, "textFormat": {"bold": True}}})

    if not df.empty:
        max_c_idx = int(df['call_oi'].idxmax())
        max_p_idx = int(df['put_oi'].idxmax())
        formats.append({"range": f"K{8 + max_c_idx}", "format": {"backgroundColor": dark_red_bg, "textFormat": {"bold": True}}})
        formats.append({"range": f"O{8 + max_p_idx}", "format": {"backgroundColor": dark_green_bg, "textFormat": {"bold": True}}})

        for idx, row in df.iterrows():
            curr_r = 8 + idx
            if row['call_oi_chg'] < 0:
                formats.append({"range": f"I{curr_r}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}}})
            elif row['call_oi_chg'] > 0:
                formats.append({"range": f"I{curr_r}", "format": {"backgroundColor": red_bg}})
            if row['put_oi_chg'] > 0:
                formats.append({"range": f"Q{curr_r}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}}})
            elif row['put_oi_chg'] < 0:
                formats.append({"range": f"Q{curr_r}", "format": {"backgroundColor": red_bg}})
            if row['call_prevhigh'] > 0 and row['call_ltp'] > row['call_prevhigh']:
                formats.append({"range": f"L{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
            if row['call_vol Prevday'] > 0 and row['call_vol Today'] > row['call_vol Prevday']:
                formats.append({"range": f"C{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
            if row['put_prevhigh'] > 0 and row['put_ltp'] > row['put_prevhigh']:
                formats.append({"range": f"N{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
            if row['put_vol Prevday'] > 0 and row['put_vol Today'] > row['put_vol Prevday']:
                formats.append({"range": f"W{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})

    target_sheet.batch_format(formats)
    try:
        target_sheet.freeze(rows=7)
    except:
        pass
    print(f"✅ {stock_name} Updated @ {now_str}")

def run_fno():
    ist_now = dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)
    #mins = ist_now.hour * 60 + ist_now.minute
    #if ist_now.weekday() >= 5 or mins < 540 or mins > 945:
        #print("⏸️ Market closed. Skipping FNO update.")
        #return

    token = (token_sheet.acell(TOKEN_CELL).value or "").strip()
    if not token:
        print("❌ B1 માં access_token નથી.")
        return

    headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
    prev_store = load_prev_store()

    for stock_name, inst_key in STOCKS.items():
        update_single_stock(stock_name, inst_key, headers, ist_now, prev_store)

    save_prev_store(prev_store)

if __name__ == "__main__":
    run_fno()

