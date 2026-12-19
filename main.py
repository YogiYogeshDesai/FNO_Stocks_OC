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

    df = pd.DataFrame(rows, columns=COLUMNS).fillna(0).sort_values('STRIKE').reset_index(drop=True)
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

    near_call_oi = int(df['C_OI'].sum())
    near_put_oi = int(df['P_OI'].sum())
    today_call_chg = int(df['C_OI_Chg'].sum())
    today_put_chg = int(df['P_OI_Chg'].sum())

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
        df['STRIKE'] = pd.to_numeric(df['STRIKE'], errors='coerce')
        atm_row_num = 8 + int((df['STRIKE'] - float(final_spot)).abs().idxmin())
        formats.append({"range": f"C{atm_row_num}:W{atm_row_num}", "format": {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}, "textFormat": {"bold": True}}})

    if not df.empty:
        max_c_idx = int(df['C_OI'].idxmax())
        max_p_idx = int(df['P_OI'].idxmax())
        formats.append({"range": f"K{8 + max_c_idx}", "format": {"backgroundColor": dark_red_bg, "textFormat": {"bold": True}}})
        formats.append({"range": f"O{8 + max_p_idx}", "format": {"backgroundColor": dark_green_bg, "textFormat": {"bold": True}}})

        for idx, row in df.iterrows():
            curr_r = 8 + idx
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

    # C થી W સુધીની બધી 21 કોલમની પહોળાઈ ઓટોમેટિક નાની (Auto-Resize) કરવી
    try:
        target_sheet.columns_auto_resize(2, 23)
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

