from datetime import datetime
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import pandas as pd
import pytz

# ====== CONFIG ======
JSON_KEY_FILE = "upstox-to-python090725-2820fd213f5f.json"

SOURCE_SHEET_NAME = "yogi_3000"
SOURCE_TAB_NAME = "Dashboard"

TOKEN_SHEET_NAME = "Upstox_Option_Chain"
TOKEN_TAB_NAME = "CurrentExp.Dec15"
TOKEN_CELL = "B1"

FNO_SHEET_NAME = "Upstox_FNO_Stocks"
FNO_LIVE_TAB_NAME = "FNO_LIVE_TAB_NAME"  # તમારા સ્ક્રીનશોટ મુજબની પહેલી ટેબ
PREV_DATA_TAB_NAME = "FNO_PrevDay_Backup"  # બેકઅપ ટેબ
# ====================

scope = [
    "https://google.com",
    "https://googleapis.com",
]
creds = ServiceAccountCredentials.from_json_keyfile_name(JSON_KEY_FILE, scope)
client = gspread.authorize(creds)

source_ws = client.open(SOURCE_SHEET_NAME).worksheet(SOURCE_TAB_NAME)
all_values = source_ws.get_all_values()

headers = all_values[6][:15]
rows = [row[:15] for row in all_values[7:] if len(row) >= 15]

df = pd.DataFrame(rows, columns=headers)

numeric_cols = [
    "Price",
    "Open",
    "High",
    "Low",
    "Change in Rs",
    "Change %",
    "Volume",
    "Volume X",
    "Day Recovery %",
]
for col in numeric_cols:
  if col in df.columns:
    df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

fno_upside = df[
    (df["FNO"].str.strip() == "FNO")
    & (df["Change %"] >= 0.5)
    & ((df["Day Recovery %"] >= 65) | (df["Volume X"] >= 1.2))
].copy()

fno_upside = fno_upside.sort_values(by="Change %", ascending=False)

target_spreadsheet = client.open(FNO_SHEET_NAME)
live_ws = target_spreadsheet.worksheet(FNO_LIVE_TAB_NAME)
backup_ws = target_spreadsheet.worksheet(PREV_DATA_TAB_NAME)

ist = pytz.timezone("Asia/Kolkata")
now_str = datetime.now(ist).strftime("%d-%b-%Y %H:%M:%S")

output_data = (
    [[f"Last Updated: {now_str}", f"Total Stocks: {len(fno_upside)}"]]
    + [headers]
    + fno_upside.astype(str).values.tolist()
)

live_ws.clear()
live_ws.update(output_data)

current_time = datetime.now(ist).time()
if current_time.hour == 15 and current_time.minute >= 25:
  backup_ws.clear()
  backup_ws.update(output_data)

print(f"Success: {len(fno_upside)} stocks updated!")

