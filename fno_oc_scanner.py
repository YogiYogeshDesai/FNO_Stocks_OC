import datetime as dt
import gzip
import io
import json
import os
import gspread
import pandas as pd
import requests

# ====== CONFIG ======
TOKEN_SHEET_NAME = "Upstox_Option_Chain"
TOKEN_TAB_NAME = "CurrentExp.Dec15"
TOKEN_CELL = "B1"

# અહીં તમારી Todatupside_fno શીટનો ID પેસ્ટ કરજો (જે તમે fno_upside.py માં નાખ્યો હતો)
FNO_SHEET_ID = "18JQJ84cl8DusMQZwaG5-llaMg6nltl0dBsFpr91DqZo"
UPSIDE_TAB_NAME = "FNO_Upside"
TARGET_OC_TAB_NAME = "FNO_Stocks"
PREV_DATA_TAB_NAME = "FNO_OC_PrevDay_Backup"
MAX_STOCKS = 22
# ====================

creds_dict = json.loads(os.environ.get("GCP_CREDENTIALS"))
client = gspread.service_account_from_dict(creds_dict)

token_sheet = client.open(TOKEN_SHEET_NAME).worksheet(TOKEN_TAB_NAME)
fno_spreadsheet = client.open_by_key(FNO_SHEET_ID)


def get_or_create_tab(tab_title, rows="800", cols="25"):
  try:
    return fno_spreadsheet.worksheet(tab_title)
  except gspread.exceptions.WorksheetNotFound:
    return fno_spreadsheet.add_worksheet(title=tab_title, rows=rows, cols=cols)


prev_data_sheet = get_or_create_tab(PREV_DATA_TAB_NAME, rows="800", cols="25")

COLUMNS = [
    "C_Vol",
    "C_PrevVol",
    "C_PrevCls",
    "C_PrevLow",
    "C_PrevHigh",
    "C_Delta",
    "C_OI_Chg",
    "C_PrevOI",
    "C_OI",
    "C_LTP",
    "STRIKE",
    "P_LTP",
    "P_OI",
    "P_PrevOI",
    "P_OI_Chg",
    "P_Delta",
    "P_PrevHigh",
    "P_PrevLow",
    "P_PrevCls",
    "P_PrevVol",
    "P_Vol",
]

PREV_HEADERS = [
    "date",
    "stock_exp",
    "strike",
    "c_prev_vol",
    "c_prev_high",
    "c_prev_low",
    "c_prev_close",
    "p_prev_vol",
    "p_prev_high",
    "p_prev_low",
    "p_prev_close",
    "c_today_vol",
    "c_today_high",
    "c_today_low",
    "c_today_last",
    "p_today_vol",
    "p_today_high",
    "p_today_low",
    "p_today_last",
]


def get_upstox_instruments_map():
  url = (
          url = "https://" + "https://upstox.com"
  )
  resp = requests.get(url, timeout=30)
  with gzip.GzipFile(fileobj=io.BytesIO(resp.content)) as f:
    instruments = json.loads(f.read().decode("utf-8"))

  eq_map = {}
  lot_map = {}
  for item in instruments:
    seg = item.get("segment")
    sym = item.get("trading_symbol") or item.get("name")
    if seg == "NSE_EQ" and item.get("instrument_type") == "EQ":
      eq_map[sym] = item.get("instrument_key")
    elif seg == "NSE_FO" and item.get("instrument_type") == "FUT":
      u_sym = item.get("underlying_symbol")
      lot = item.get("lot_size")
      if u_sym and lot and u_sym not in lot_map:
        lot_map[u_sym] = int(lot)
  return eq_map, lot_map


def get_filtered_upside_stocks():
  ws = fno_spreadsheet.worksheet(UPSIDE_TAB_NAME)
  vals = ws.get_all_values()
  if len(vals) < 3:
    return []
  headers = vals[1]
  rows = vals[2:]
  df = pd.DataFrame(rows, columns=headers)
  df["Price"] = pd.to_numeric(df["Price"], errors="coerce").fillna(0)
  filtered = df[df["Price"] > 500].head(MAX_STOCKS)
  return [s.strip() for s in filtered["Symbol"].tolist() if s.strip()]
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
              "c_prev_vol": float(r[5] or 0),
              "c_prev_high": float(r[6] or 0),
              "c_prev_low": float(r[7] or 0),
              "c_prev_close": float(r[8] or 0),
              "p_prev_vol": float(r[9] or 0),
              "p_prev_high": float(r[10] or 0),
              "p_prev_low": float(r[11] or 0),
              "p_prev_close": float(r[12] or 0),
              "c_today_vol": float(r[13] or 0),
              "c_today_high": float(r[14] or 0),
              "c_today_low": float(r[15] or 0),
              "c_today_last": float(r[16] or 0),
              "p_today_vol": float(r[17] or 0),
              "p_today_high": float(r[18] or 0),
              "p_today_low": float(r[19] or 0),
              "p_today_last": float(r[20] or 0),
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
        d["date"],
        st_exp,
        float(stk),
        d["c_prev_vol"],
        d["c_prev_high"],
        d["c_prev_low"],
        d["c_prev_close"],
        d["p_prev_vol"],
        d["p_prev_high"],
        d["p_prev_low"],
        d["p_prev_close"],
        d["c_today_vol"],
        d["c_today_high"],
        d["c_today_low"],
        d["c_today_last"],
        d["p_today_vol"],
        d["p_today_high"],
        d["p_today_low"],
        d["p_today_last"],
    ])
  prev_data_sheet.clear()
  prev_data_sheet.update("C7", rows, value_input_option="USER_ENTERED")
  prev_data_sheet.batch_format([{
      "range": "C7:U7",
      "format": {
          "backgroundColor": {"red": 0.92, "green": 0.92, "blue": 0.92},
          "textFormat": {"bold": True},
          "horizontalAlignment": "CENTER",
      },
  }])


BASE_UPSTOX = "https://" + "https://upstox.com"
URL_CONTRACT = BASE_UPSTOX + "/option/contract"
URL_CHAIN = BASE_UPSTOX + "/option/chain"
URL_QUOTE = BASE_UPSTOX + "/market-quote/quotes"
URL_CANDLE = BASE_UPSTOX + "/historical-candle"


def get_historical_hl_lines(headers, inst_key, ist_now, spot=0.0):
  to_date = ist_now.strftime("%Y-%m-%d")
  from_daily = (ist_now - dt.timedelta(days=25)).strftime("%Y-%m-%d")
  from_weekly = (ist_now - dt.timedelta(days=60)).strftime("%Y-%m-%d")
  from_monthly = (ist_now - dt.timedelta(days=220)).strftime("%Y-%m-%d")

  def fetch_candles(interval, f_date, limit=5):
    try:
      url = f"{URL_CANDLE}/{inst_key}/{interval}/{to_date}/{f_date}"
      r = requests.get(url, headers=headers, timeout=15)
      if r.status_code == 200:
        candles = r.json().get("data", {}).get("candles", []) or []
        return candles[:limit]
    except Exception as e:
      print(f"Candle error ({inst_key} {interval}): {e}")
    return []

  d_c_10 = fetch_candles("day", from_daily, limit=10)
  d_c = d_c_10[:5]
  w_c = fetch_candles("week", from_weekly, limit=5)
  m_c = fetch_candles("month", from_monthly, limit=5)

  if d_c_10:
    ranges = [float(c[2]) - float(c[3]) for c in d_c_10 if len(c) >= 4]
    avg_range = round(sum(ranges) / len(ranges), 2) if ranges else 0.0
  else:
    avg_range = 0.0

  tol = spot * 0.005 if spot > 0 else 50.0

  def fmt_val(val):
    v = float(val)
    if spot > 0 and v > 0 and abs(v - spot) <= tol:
      return f"🟢 {v:.2f}"
    return f"{v:.2f}"

  lines = []
  for i in range(5):
    dh, dl = (d_c[i][2], d_c[i][3]) if i < len(d_c) else (0.0, 0.0)
    wh, wl = (w_c[i][2], w_c[i][3]) if i < len(w_c) else (0.0, 0.0)
    mh, ml = (m_c[i][2], m_c[i][3]) if i < len(m_c) else (0.0, 0.0)
    line = (
        f"D{i+1} H: {fmt_val(dh)} | L: {fmt_val(dl)} / "
        f"W{i+1} H: {fmt_val(wh)} | L: {fmt_val(wl)} / "
        f"M{i+1} H: {fmt_val(mh)} | L: {fmt_val(ml)}"
    )
    lines.append(line)
  return lines, avg_range


def calculate_max_pain(df):
  if df.empty:
    return 0
  strikes = df["STRIKE"].tolist()
  min_pain = float("inf")
  mp_strike = strikes[0]
  for test_s in strikes:
    call_pain = sum(
        max(0.0, test_s - s) * oi for s, oi in zip(df["STRIKE"], df["C_OI"])
    )
    put_pain = sum(
        max(0.0, s - test_s) * oi for s, oi in zip(df["STRIKE"], df["P_OI"])
    )
    total_pain = call_pain + put_pain
    if total_pain < min_pain:
      min_pain = total_pain
      mp_strike = test_s
  return int(mp_strike) if float(mp_strike).is_integer() else mp_strike


def get_nearest_expiry(headers, inst_key, ist_now):
  try:
    resp = requests.get(
        URL_CONTRACT,
        params={"instrument_key": inst_key},
        headers=headers,
        timeout=15,
    )
    if resp.status_code == 200:
      contracts = resp.json().get("data", []) or []
      today_str = ist_now.strftime("%Y-%m-%d")
      expiries = sorted(
          list(
              set(
                  c.get("expiry")
                  for c in contracts
                  if c.get("expiry") and c.get("expiry") >= today_str
              )
          )
      )
      return expiries[0] if expiries else None
  except Exception as e:
    print(f"Expiry error ({inst_key}): {e}")
  return None
    elif final_spot <= sup_strike * 1.003 and sup_oi_chg < 0:
      alert_text = f"⚠️ SUP {sup_disp} WEAK (Put Unwind)"
      alert_bg = {"red": 1.0, "green": 0.88, "blue": 0.88}
    else:
      alert_text = "⏳ IN RANGE (No Breakout)"
      alert_bg = {"red": 0.94, "green": 0.94, "blue": 0.94}
    merges = [
        f"J{r5}:L{r5}",
        f"O{r7}:R{r7}",
        f"N{r4}:O{r4}",
        f"P{r1}:Q{r1}",
        f"R{r1}:S{r1}",
        f"N{r6}:O{r6}",
        f"R{r6}:U{r6}",
    ]
    updates = [
        {"range": f"A{r1}", "values": [[stock_name]]},
        {"range": f"A{r2}", "values": [[f"{expiry_date} | Lot: {lot_size}"]]},
        {"range": f"A{r3}", "values": [[round(float(final_spot), 2)]]},
        {"range": f"A{r4}", "values": [[round(float(net_change), 2)]]},
        {
            "range": f"A{r5}",
            "values": [[f"Avg:{avg_range:.2f} | {today_rng_val:.2f}"]],
        },
        {"range": f"B{r1}", "values": [[hl_lines[0]]]},
        {"range": f"B{r2}", "values": [[hl_lines[1]]]},
        {"range": f"B{r3}", "values": [[hl_lines[2]]]},
        {"range": f"B{r4}", "values": [[hl_lines[3]]]},
        {"range": f"B{r5}", "values": [[hl_lines[4]]]},
        {"range": f"P{r1}", "values": [["Last Update:"]]},
        {"range": f"R{r1}", "values": [[now_str]]},
        {"range": f"M{r3}", "values": [["Max Pain:"]]},
        {"range": f"N{r3}", "values": [[max_pain_val]]},
        {"range": f"M{r4}", "values": [["Day Range:"]]},
        {"range": f"N{r4}", "values": [[range_str]]},
        {"range": f"G{r5}", "values": [["Call Writing:"]]},
        {"range": f"I{r5}", "values": [[f"=SUM(I{sum_r1}:I{sum_r2})"]]},
        {"range": f"J{r5}", "values": [[f"SUP: {sup_disp} | RES: {res_disp}"]]},
        {"range": f"M{r5}", "values": [[f"=SUM(M{sum_r1}:M{sum_r2})"]]},
        {"range": f"N{r5}", "values": [["Put Writing:"]]},
        {"range": f"K{r6}", "values": [["PCR"]]},
        {"range": f"M{r6}", "values": [[f"=IFERROR(ROUND(M{r5}/I{r5}, 2), 0)"]]},
        {"range": f"N{r6}", "values": [["Today OI Chg:"]]},
        {"range": f"P{r6}", "values": [[f"{today_call_chg:+}"]]},
        {"range": f"Q{r6}", "values": [[f"{today_put_chg:+}"]]},
        {"range": f"R{r6}", "values": [[today_trend_text]]},
        {"range": f"A{r7}", "values": [[f"=SUM(A{r9}:A{last_row})"]]},
        {"range": f"I{r7}", "values": [[f"=SUM(I{r9}:I{last_row})"]]},
        {"range": f"K{r7}", "values": [["TOTAL OI"]]},
        {"range": f"M{r7}", "values": [[f"=SUM(M{r9}:M{last_row})"]]},
        {"range": f"O{r7}", "values": [[alert_text]]},
        {"range": f"U{r7}", "values": [[f"=SUM(U{r9}:U{last_row})"]]},
        {"range": f"A{r8}", "values": [COLUMNS] + df.values.tolist()},
    ]
    formats = [
        {"range": f"A{r1}", "format": {"backgroundColor": green_bg if is_bullish else {"red": 0.85, "green": 0.92, "blue": 1.0}, "textFormat": {"bold": True, "fontSize": 11}, "horizontalAlignment": "CENTER"}},
        {"range": f"A{r2}", "format": {"backgroundColor": {"red": 1.0, "green": 0.96, "blue": 0.80}, "textFormat": {"bold": True, "fontSize": 9}, "horizontalAlignment": "CENTER"}},
        {"range": f"B{r1}:B{r5}", "format": {"backgroundColor": hl_box_bg, "textFormat": {"fontSize": 9, "bold": False}, "horizontalAlignment": "LEFT"}},
        {"range": f"P{r1}:Q{r1}", "format": {"textFormat": {"bold": True}, "horizontalAlignment": "RIGHT"}},
        {"range": f"R{r1}:S{r1}", "format": {"textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"M{r3}:M{r4}", "format": {"textFormat": {"bold": True}, "horizontalAlignment": "RIGHT"}},
        {"range": f"N{r3}", "format": {"backgroundColor": mp_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"N{r4}:O{r4}", "format": {"backgroundColor": range_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"A{r3}", "format": {"backgroundColor": red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER", "numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"A{r4}", "format": {"backgroundColor": green_bg if net_change >= 0 else red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER", "numberFormat": {"type": "NUMBER", "pattern": "+0.00;-0.00;0.00"}}},
        {"range": f"A{r5}", "format": {"backgroundColor": range_bg, "textFormat": {"bold": True, "fontSize": 9}, "horizontalAlignment": "CENTER"}},
        {"range": f"G{r5}:N{r5}", "format": {"textFormat": {"bold": True}}},
        {"range": f"I{r5}", "format": {"backgroundColor": red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"M{r5}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"J{r5}:L{r5}", "format": {"backgroundColor": banner_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"A{r7}", "format": {"backgroundColor": red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"O{r7}:R{r7}", "format": {"backgroundColor": alert_bg, "textFormat": {"bold": True, "fontSize": 10}, "horizontalAlignment": "CENTER"}},
        {"range": f"U{r7}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"N{r6}:O{r6}", "format": {"textFormat": {"bold": True}, "horizontalAlignment": "RIGHT"}},
        {"range": f"P{r6}", "format": {"backgroundColor": red_bg if today_call_chg >= 0 else green_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"Q{r6}", "format": {"backgroundColor": green_bg if today_put_chg >= 0 else red_bg, "textFormat": {"bold": True}, "horizontalAlignment": "CENTER"}},
        {"range": f"R{r6}:U{r6}", "format": {"backgroundColor": today_bg, "textFormat": {"bold": True, "fontSize": 9}, "horizontalAlignment": "CENTER"}},
        {"range": f"A{r8}:U{r8}", "format": {"backgroundColor": {"red": 0.92, "green": 0.92, "blue": 0.92}, "textFormat": {"bold": True, "fontSize": 9}, "horizontalAlignment": "CENTER", "wrapStrategy": "WRAP"}},
        {"range": f"K{r9}:K{last_row}", "format": {"textFormat": {"bold": True, "fontSize": 12}, "horizontalAlignment": "CENTER", "numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"C{r9}:E{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"J{r9}:J{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"L{r9}:L{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}},
        {"range": f"Q{r9}:S{last_row}", "format": {"numberFormat": {"type": "NUMBER", "pattern": "0.00"}}}
    ]
    atm_row_num = r9 + atm_pos
    formats.append({"range": f"A{atm_row_num}:U{atm_row_num}", "format": {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}, "textFormat": {"bold": True}}})
    formats.append({"range": f"K{atm_row_num}", "format": {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}, "textFormat": {"bold": True, "fontSize": 12}}})
    formats.append({"range": f"I{r9 + max_c_idx}", "format": {"backgroundColor": dark_red_bg, "textFormat": {"bold": True}}})
    formats.append({"range": f"M{r9 + max_p_idx}", "format": {"backgroundColor": dark_green_bg, "textFormat": {"bold": True}}})
    for idx, row in df.iterrows():
        curr_r = r9 + idx
        if row['C_OI_Chg'] < 0:
            formats.append({"range": f"G{curr_r}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}}})
        elif row['C_OI_Chg'] > 0:
            formats.append({"range": f"G{curr_r}", "format": {"backgroundColor": red_bg}})
        if row['P_OI_Chg'] > 0:
            formats.append({"range": f"O{curr_r}", "format": {"backgroundColor": green_bg, "textFormat": {"bold": True}}})
        elif row['P_OI_Chg'] < 0:
            formats.append({"range": f"O{curr_r}", "format": {"backgroundColor": red_bg}})
        if row['C_PrevHigh'] > 0 and row['C_LTP'] > row['C_PrevHigh']:
            formats.append({"range": f"J{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
        if row['C_PrevVol'] > 0 and row['C_Vol'] > row['C_PrevVol']:
            formats.append({"range": f"A{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
        if row['P_PrevHigh'] > 0 and row['P_LTP'] > row['P_PrevHigh']:
            formats.append({"range": f"L{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
        if row['P_PrevVol'] > 0 and row['P_Vol'] > row['P_PrevVol']:
            formats.append({"range": f"U{curr_r}", "format": {"backgroundColor": bright_green_bg, "textFormat": {"bold": True}}})
    return updates, formats, merges
def run_fno():
  ist_now = dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)
  mins = ist_now.hour * 60 + ist_now.minute
  force_run = os.environ.get("FORCE_RUN", "false").lower() == "true"
  if not force_run and (ist_now.weekday() >= 5 or mins < 540 or mins > 945):
    print("⏸️ Market closed. Skipping FNO update.")
    return

  token = (token_sheet.acell(TOKEN_CELL).value or "").strip()
  if not token:
    print("❌ B1 માં access_token નથી.")
    return

  stock_symbols = get_filtered_upside_stocks()
  if not stock_symbols:
    print("⚠️ FNO_Upside ટેબમાં Price > 500 વાળા કોઈ સ્ટોક્સ મળ્યા નથી.")
    return

  print(
      f"📋 FNO_Upside માંથી મળેલા {len(stock_symbols)} સ્ટોક્સ: {stock_symbols}"
  )
  eq_map, lot_map = get_upstox_instruments_map()

  headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
  prev_store = load_prev_store()
  all_stocks_data = []

  for stock_name in stock_symbols:
    inst_key = eq_map.get(stock_name)
    lot_size = lot_map.get(stock_name, "N/A")
    if not inst_key:
      print(f"⚠️ Instrument key not found for {stock_name}")
      continue
    s_data = fetch_stock_data(
        stock_name, inst_key, lot_size, headers, ist_now, prev_store
    )
    if s_data:
      all_stocks_data.append(s_data)

  all_stocks_data.sort(
      key=lambda x: (x["is_bullish"], x["pcr_val"]), reverse=True
  )
  if not all_stocks_data:
    print("⚠️ No stock data fetched. Keeping old sheet data.")
    return

  total_rows_needed = len(all_stocks_data) * 21 + 20
  fno_sheet = get_or_create_tab(
      TARGET_OC_TAB_NAME, rows=str(total_rows_needed), cols="25"
  )
  if fno_sheet.row_count < total_rows_needed:
    fno_sheet.resize(rows=total_rows_needed, cols=25)

  fno_sheet.batch_clear([f"A1:W{total_rows_needed}"])
  try:
    fno_sheet.unmerge_cells(f"A1:W{total_rows_needed}")
  except:
    pass

  all_updates, all_formats, all_merges = [], [], []
  for idx, s_data in enumerate(all_stocks_data):
    u, f, m = prepare_stock_block(s_data, ist_now, offset=idx * 21)
    all_updates.extend(u)
    all_formats.extend(f)
    all_merges.extend(m)
    print(
        f"✅ #{idx+1} {s_data['stock_name']} (Lot: {s_data['lot_size']} |"
        f" {'BULLISH' if s_data['is_bullish'] else 'BEARISH'} |"
        f" PCR={s_data['pcr_val']})"
    )

  merge_reqs = [
      {
          "mergeCells": {
              "range": gspread.utils.a1_range_to_grid_range(m_r, fno_sheet.id),
              "mergeType": "MERGE_ALL",
          }
      }
      for m_r in all_merges
  ]
  if merge_reqs:
    fno_spreadsheet.batch_update({"requests": merge_reqs})
  if all_updates:
    fno_sheet.batch_update(all_updates, value_input_option="USER_ENTERED")
  if all_formats:
    fno_sheet.batch_format(all_formats)
  save_prev_store(prev_store)
  print("🎉 All FNO Stocks Option Chain updated successfully!")


if __name__ == "__main__":
  run_fno()
