"""
Radon & Earthquake Hazard Dashboard
Real-time — Google Sheets (Radon) + Excel URL (Earthquake)
"""

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
from scipy.stats import mannwhitneyu
from lifelines import KaplanMeierFitter, NelsonAalenFitter
import time
from datetime import datetime, timedelta
import warnings
import json
import gspread
from google.oauth2.service_account import Credentials
warnings.filterwarnings("ignore")

# ─── Page Config ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Radon & Earthquake Hazard Dashboard",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ─── CSS Theme ───────────────────────────────────────────────────────────────
st.markdown("""
<style>
  /* Light (white) Theme */
  .stApp { background-color: #ffffff; color: #1f2328; }
  [data-testid="stSidebar"] { background-color: #f6f8fa; border-right: 1px solid #d0d7de; color: #1f2328 !important; }
  [data-testid="stSidebar"] * { color: #1f2328 !important; }
  [data-testid="stSidebar"] label { color: #1f2328 !important; }
  [data-testid="stSidebar"] p { color: #1f2328 !important; }
  [data-testid="stSidebar"] span { color: #1f2328 !important; }
  [data-testid="stSidebar"] input { color: #1f2328 !important; background-color: #ffffff !important; border: 1px solid #d0d7de !important; }
  [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] { color: #1f2328 !important; }
  /* Download buttons */
  [data-testid="stDownloadButton"] button { color: #ffffff !important; background-color: #0969da !important; border: 1px solid #0969da !important; }
  [data-testid="stDownloadButton"] button:hover { background-color: #0550ae !important; }
  /* Metric cards */
  div[data-testid="stMetric"] { background:#ffffff; border:1px solid #d0d7de; border-radius:10px; padding:12px; box-shadow:0 1px 2px rgba(31,35,40,0.06); }
  div[data-testid="stMetric"] label { color:#57606a !important; font-size:0.72rem !important; }
  div[data-testid="stMetric"] [data-testid="stMetricValue"] { font-size:1.6rem !important; color:#1f2328 !important; }
  .block-container { padding-top: 1rem; padding-bottom: 1rem; }

  /* Metric cards */
  .metric-card {
    background: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 12px;
    padding: 16px 20px;
    text-align: center;
  }
  .metric-value { font-size: 2rem; font-weight: 700; }
  .metric-label { font-size: 0.75rem; color: #8b949e; text-transform: uppercase; letter-spacing: 0.08em; margin-top: 4px; }

  /* Risk badges */
  .badge-low      { background:#e3f4e8; color:#1e7a3c; border:1px solid #2e8b57; border-radius:6px; padding:2px 10px; font-size:0.75rem; font-weight:600; }
  .badge-moderate { background:#fdf1d0; color:#8a6100; border:1px solid #b7791f; border-radius:6px; padding:2px 10px; font-size:0.75rem; font-weight:600; }
  .badge-high     { background:#fde6d6; color:#a8480f; border:1px solid #d9622b; border-radius:6px; padding:2px 10px; font-size:0.75rem; font-weight:600; }
  .badge-veryhigh { background:#fbdcd8; color:#a02318; border:1px solid #c0392b; border-radius:6px; padding:2px 10px; font-size:0.75rem; font-weight:600; }

  /* Section headers */
  .section-header {
    font-size: 1.05rem; font-weight: 700; color: #0a3069;
    border-left: 4px solid #0969da; padding-left: 10px;
    margin: 8px 0 4px 0;
  }

  /* Live indicator */
  .live-dot {
    display:inline-block; width:8px; height:8px;
    background:#3fb950; border-radius:50%;
    animation: pulse 1.5s infinite;
    margin-right:6px;
  }
  @keyframes pulse {
    0%,100%{opacity:1;} 50%{opacity:0.3;}
  }

  /* Scrollable table */
  .risk-table { max-height:260px; overflow-y:auto; }
  .risk-table table { width:100%; border-collapse:collapse; font-size:0.8rem; }
  .risk-table th { background:#eaeef2; color:#57606a; padding:6px 10px; text-align:left; position:sticky;top:0; }
  .risk-table td { padding:6px 10px; border-bottom:1px solid #d8dee4; color:#1f2328; }

</style>
""", unsafe_allow_html=True)

# ─── Config ──────────────────────────────────────────────────────────────────
SHEET_URL   = "https://docs.google.com/spreadsheets/d/1NtKV_9fanjFD-mm-qVkUWQ-LGIv_0hD4d5A8dSuwdOk/edit?gid=0#gid=0"
XLSX_URL    = "https://docs.google.com/spreadsheets/d/1ZXCX5H5YJzFdYyuIGZnpYmCBuKRbfz8rx9qT_ZXc8bc/export?format=xlsx&gid=2058199297"  # fallback only
EQ_SHEET_ID = "1ZXCX5H5YJzFdYyuIGZnpYmCBuKRbfz8rx9qT_ZXc8bc"
EQ_GID      = "2058199297"
RADON_SHEET_NAME  = "Radon_Validated"   # แท็บหลัก (ผ่านการตรวจยืนยัน)
LEGACY_SHEET_NAME = "ชีต1"              # แท็บเก่า (OCR ดิบ) ใช้เมื่อเปิด "รวมข้อมูลเก่า"
RADON_COL   = "Short Term (pCi/L)"
TIME_COL    = "Timestamp"
CACHE_TTL   = 300   # cache 5 นาที

# ─── Language (ไทย / English) ─────────────────────────────────────────────────
LANG = "th"
def tr(th, en, zh=None):
    """เลือกข้อความตามภาษาที่ผู้ใช้เลือกใน sidebar (ไทย / English / 中文)
    เพิ่มภาษาใหม่: เพิ่มพารามิเตอร์ใน tr() เพิ่มตัวเลือกในตัวเลือกภาษา แล้วใส่คำแปลในทุกจุดที่เรียก tr()"""
    if LANG == "th":
        return th
    if LANG == "zh":
        return zh if zh is not None else en
    return en


import traceback
from contextlib import contextmanager

@contextmanager
def safe_tab(tab, name):
    """แสดงเนื้อหาในแท็บ ถ้าส่วนใดพังจะแสดงข้อความ error ในแท็บนั้นแทน ไม่ให้ทั้งหน้าล่ม"""
    with tab:
        try:
            yield
        except Exception as e:
            if type(e).__name__ in ("RerunException", "StopException"):
                raise
            st.error(tr(f"⚠️ ส่วน '{name}' แสดงผลไม่ได้: {type(e).__name__}: {e}",
                        f"⚠️ The '{name}' section could not be displayed: {type(e).__name__}: {e}",
                        f"⚠️ '{name}' 部分无法显示: {type(e).__name__}: {e}"))
            with st.expander(tr("รายละเอียดข้อผิดพลาด (ส่งภาพนี้ให้ผู้พัฒนา)", "Error details (send this to the developer)", "错误详情（请发给开发者）")):
                st.code(traceback.format_exc())

# ─── Google Sheets Auth (Streamlit Secrets) ───────────────────────────────────
@st.cache_resource
def get_gspread_client():
    """
    อ่าน Service Account จาก st.secrets
    ใส่ทั้ง dict ของ credentials.json ไว้ใน [gcp_service_account]
    ใน Streamlit Cloud → Settings → Secrets
    """
    info = dict(st.secrets["gcp_service_account"])
    scopes = [
        "https://spreadsheets.google.com/feeds",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(info, scopes=scopes)
    return gspread.authorize(creds)

# ─── Real Data Loaders ────────────────────────────────────────────────────────
def _parse_be_datetime(x):
    """'2569-10-17 12:34:19' (พ.ศ.) → Timestamp ค.ศ. (ใช้สำรองเมื่อไม่มี Captured UTC)"""
    try:
        d, t = str(x).strip().split(" ")[:2]
        y, m, dd = d.split("-")
        y = int(y)
        y = y - 543 if y > 2400 else y
        return pd.Timestamp(f"{y:04d}-{m}-{dd} {t}")
    except Exception:
        return pd.NaT


@st.cache_data(ttl=CACHE_TTL)
def load_radon_data(days_avg=1, include_legacy=False, lang="th"):
    """ดึงเรดอนจากแท็บ Radon_Validated (ผ่านการตรวจยืนยันแล้ว) → pd.Series index=เวลาไทย (ค.ศ.)

    Radon_Validated: 1 ครั้งที่วัดมี 2 แถว คือ Days=1 (เฉลี่ย 1 วัน / Short Term) และ Days=7 (เฉลี่ย 7 วัน)
      คอลัมน์ที่ใช้: Captured UTC (+7 ชม.), Days, Short (pCi/L), Record ID, Revision
    include_legacy=True: เติมข้อมูลก่อนวันเริ่มของ Radon_Validated จากแท็บ ชีต1 (OCR ดิบ ยังไม่ผ่านการตรวจ)
      โดยกรอง Days ตรงกับที่เลือก, ค่า 0 < x ≤ 100 และตัดเวลาซ้ำ
    """
    try:
        gc = get_gspread_client()
        sh = gc.open_by_url(SHEET_URL)
        try:
            ws = sh.worksheet(RADON_SHEET_NAME)
        except Exception:
            raise ValueError(tr(f"ไม่พบแท็บ '{RADON_SHEET_NAME}' — แท็บที่มี: {[w.title for w in sh.worksheets()]}",
                                f"Worksheet '{RADON_SHEET_NAME}' not found — available: {[w.title for w in sh.worksheets()]}", f"未找到工作表 '{RADON_SHEET_NAME}' — 现有工作表: {[w.title for w in sh.worksheets()]}"))
        v = pd.DataFrame(ws.get_all_records())
        v.columns = v.columns.astype(str).str.strip()
        missing = [c for c in ("Days", "Short (pCi/L)") if c not in v.columns]
        if missing:
            raise ValueError(tr(f"แท็บ {RADON_SHEET_NAME} ไม่มีคอลัมน์ {missing} — คอลัมน์ที่เจอ: {list(v.columns)}",
                                f"Worksheet {RADON_SHEET_NAME} is missing columns {missing} — found: {list(v.columns)}", f"工作表 {RADON_SHEET_NAME} 缺少列 {missing} — 现有列: {list(v.columns)}"))

        # เวลา: ใช้ Captured UTC (+7 ชม.) เป็นหลัก เพราะเป็น ISO ค.ศ. ชัดเจน
        if "Captured UTC" in v.columns:
            ts = pd.to_datetime(v["Captured UTC"], utc=True, errors="coerce").dt.tz_convert("Asia/Bangkok").dt.tz_localize(None)
        elif "Captured Thailand" in v.columns:
            ts = v["Captured Thailand"].apply(_parse_be_datetime)
        else:
            raise ValueError(tr(f"ไม่พบคอลัมน์เวลา — คอลัมน์ที่เจอ: {list(v.columns)}",
                                f"Time column not found — found: {list(v.columns)}", f"未找到时间列 — 现有列: {list(v.columns)}"))
        v["_ts"] = ts
        v["_days"] = pd.to_numeric(v["Days"], errors="coerce")
        v["_val"]  = pd.to_numeric(v["Short (pCi/L)"], errors="coerce")

        # ถ้ามีหลาย Revision ของ Record เดียวกัน ใช้ revision ล่าสุด
        if "Record ID" in v.columns and "Revision" in v.columns:
            v["_rev"] = pd.to_numeric(v["Revision"], errors="coerce").fillna(0)
            v = v.sort_values("_rev").drop_duplicates("Record ID", keep="last")

        n_all = len(v)
        v = v.dropna(subset=["_ts"])
        v = v[v["_days"] == days_avg]
        radon = pd.Series(v["_val"].values, index=pd.DatetimeIndex(v["_ts"]), name=RADON_COL).sort_index()
        radon = radon.replace(0, np.nan).dropna()
        radon = radon[radon <= 100]
        radon = radon[~radon.index.duplicated(keep="last")]
        valid_start = radon.index.min() if len(radon) else None

        n_legacy = 0
        if include_legacy and valid_start is not None:
            lg = pd.DataFrame(sh.worksheet(LEGACY_SHEET_NAME).get_all_records())
            lg.columns = lg.columns.astype(str).str.strip()
            lt = pd.to_datetime(lg[TIME_COL], format="%d/%m/%Y %H:%M:%S", errors="coerce")
            ld = pd.to_numeric(lg.get("Days"), errors="coerce")
            lv = pd.to_numeric(lg[RADON_COL], errors="coerce")
            m = lt.notna() & (ld == days_avg) & (lv > 0) & (lv <= 100) & (lt < valid_start)
            old = pd.Series(lv[m].values, index=pd.DatetimeIndex(lt[m]), name=RADON_COL).sort_index()
            old = old[~old.index.duplicated(keep="first")]
            n_legacy = len(old)
            radon = pd.concat([old, radon]).sort_index()

        label = tr("เฉลี่ย 1 วัน", "1-day avg", "1 天均值") if days_avg == 1 else tr("เฉลี่ย 7 วัน", "7-day avg", "7 天均值")
        st.sidebar.markdown(
            tr(f"📡 แท็บ: `{RADON_SHEET_NAME}` ({label}) | แถว: `{len(radon) - n_legacy:,}`",
               f"📡 Sheet: `{RADON_SHEET_NAME}` ({label}) | rows: `{len(radon) - n_legacy:,}`", f"📡 工作表: `{RADON_SHEET_NAME}` ({label}) | 行数: `{len(radon) - n_legacy:,}`")
            + (tr(f" + ชีต1 เก่า `{n_legacy:,}`", f" + legacy `{n_legacy:,}`", f" + 旧数据 `{n_legacy:,}`") if include_legacy else ""))
        return radon

    except Exception as e:
        st.warning(tr(f"⚠️ ไม่สามารถดึงข้อมูล Radon ได้: {e}\n→ ใช้ Mock Data แทน",
                      f"⚠️ Could not load radon data: {e}\n→ using mock data instead", f"⚠️ 无法加载氡数据: {e}\n→ 改用模拟数据"))
        return _mock_radon()

@st.cache_data(ttl=CACHE_TTL)
def load_eq_data(lang="th"):
    """ดึง Earthquake จาก Google Sheets ผ่าน gspread (ใช้ Service Account เดิม)"""
    try:
        gc  = get_gspread_client()
        sh  = gc.open_by_key(EQ_SHEET_ID)
        # หา worksheet จาก gid
        ws  = None
        for w in sh.worksheets():
            if str(w.id) == EQ_GID:
                ws = w
                break
        if ws is None:
            ws = sh.get_worksheet(0)

        records = ws.get_all_records()
        eq = pd.DataFrame(records)

        if eq.empty:
            raise ValueError(tr("ไม่มีข้อมูลใน sheet", "No data in sheet", "工作表中没有数据"))

        # หาคอลัมน์เวลา
        time_col = next((c for c in eq.columns if "time" in c.lower() or "วัน" in c.lower()), None)
        if time_col is None:
            raise ValueError(tr(f"ไม่พบคอลัมน์เวลา columns={list(eq.columns)}", f"Time column not found, columns={list(eq.columns)}", f"未找到时间列, columns={list(eq.columns)}"))
        eq = eq.rename(columns={time_col: "Time (Thailand)"})

        eq["Time (Thailand)"] = pd.to_datetime(eq["Time (Thailand)"], errors="coerce")
        eq = eq.dropna(subset=["Time (Thailand)"]).sort_values("Time (Thailand)").reset_index(drop=True)
        eq["Magnitude"] = pd.to_numeric(eq["Magnitude"], errors="coerce")
        eq = eq.dropna(subset=["Magnitude"])

        def parse_lat(x):
            s = str(x).strip()
            if s.endswith("°N"): return float(s.replace("°N",""))
            if s.endswith("°S"): return -float(s.replace("°S",""))
            try: return float(s)
            except: return np.nan

        def parse_lon(x):
            s = str(x).strip()
            if s.endswith("°E"): return float(s.replace("°E",""))
            if s.endswith("°W"): return -float(s.replace("°W",""))
            try: return float(s)
            except: return np.nan

        eq["Latitude"]  = eq["Latitude"].apply(parse_lat)
        eq["Longitude"] = eq["Longitude"].apply(parse_lon)
        eq = eq.dropna(subset=["Latitude","Longitude"])
        return eq

    except Exception as e:
        st.warning(tr(f"⚠️ ไม่สามารถดึงข้อมูล Earthquake ได้: {e}\n→ ใช้ Mock Data แทน",
                      f"⚠️ Could not load earthquake data: {e}\n→ using mock data instead", f"⚠️ 无法加载地震数据: {e}\n→ 改用模拟数据"))
        return _mock_eq()

# ─── Fallback Mock Data (ใช้เมื่อเชื่อมไม่ได้) ────────────────────────────────
def _mock_radon(start="2025-01-23", end="2026-05-17"):
    np.random.seed(42)
    idx   = pd.date_range(start, end, freq="1h")
    base  = 2.5 + np.sin(np.linspace(0, 6*np.pi, len(idx))) * 0.8
    radon = base * np.random.lognormal(0, 0.35, len(idx))
    anom  = np.random.choice(len(idx), 120, replace=False)
    radon[anom] *= np.random.uniform(2.5, 5.0, 120)
    return pd.Series(radon, index=idx, name=RADON_COL).replace(0, np.nan).dropna()

def _mock_eq(start="2025-01-23", end="2026-05-17"):
    np.random.seed(7)
    n     = 1800
    times = pd.date_range(start, end, periods=n) + pd.to_timedelta(np.random.randint(0,86400,n), unit="s")
    mags  = np.clip(np.random.exponential(1.0, n) + 2.5, 2.5, 7.5)
    return pd.DataFrame({"Time (Thailand)": times, "Magnitude": mags,
                         "Latitude": np.random.uniform(5,30,n),
                         "Longitude": np.random.uniform(88,110,n)})

def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0088
    lat1,lon1,lat2,lon2 = map(np.radians,[lat1,lon1,lat2,lon2])
    dlat, dlon = lat2-lat1, lon2-lon1
    a = np.sin(dlat/2)**2 + np.cos(lat1)*np.cos(lat2)*np.sin(dlon/2)**2
    return R * 2 * np.arcsin(np.sqrt(a))

def compute_iqr_anomaly(radon):
    """Global IQR — ใช้สำหรับ display stats เท่านั้น"""
    Q1, Q3 = radon.quantile(0.25), radon.quantile(0.75)
    IQR = Q3 - Q1
    upper = Q3 + 1.5 * IQR
    anomalies = radon[radon > upper].dropna()
    return Q1, Q3, IQR, upper, anomalies

def compute_rolling_iqr_anomaly(radon, window_days=30):
    """
    Rolling IQR Anomaly Detection
    คำนวณ Q1, Q3, IQR ใหม่ทุก window_days วัน
    สะท้อนพฤติกรรมปัจจุบันได้แม่นยำกว่า Global IQR
    อ้างอิง: Sliding Window Analysis (Non-stationary Time Series)
    """
    radon_daily = radon.resample("D").median()  # รวมเป็นรายวัน
    anomaly_flags = pd.Series(False, index=radon.index)
    upper_series  = pd.Series(np.nan, index=radon.index)

    # คำนวณ rolling IQR ทีละ window
    dates = radon_daily.index
    for i in range(window_days, len(dates)+1):
        window = radon_daily.iloc[i-window_days:i]
        Q1_w = window.quantile(0.25)
        Q3_w = window.quantile(0.75)
        IQR_w = Q3_w - Q1_w
        upper_w = Q3_w + 1.5 * IQR_w

        # ใช้กับข้อมูลในวันสุดท้ายของ window
        day = dates[i-1]
        mask = radon.index.normalize() == day
        upper_series[mask] = upper_w
        anomaly_flags[mask] = radon[mask] > upper_w

    anomalies = radon[anomaly_flags].dropna()
    # Global stats สำหรับแสดงผล
    Q1, Q3 = radon.quantile(0.25), radon.quantile(0.75)
    IQR = Q3 - Q1
    upper_global = Q3 + 1.5 * IQR
    return Q1, Q3, IQR, upper_global, anomalies, upper_series

def time_to_first_eq(anomaly_time, eq_near, days_ahead=30, min_mag=4.0):
    t0 = pd.to_datetime(anomaly_time)
    t1 = t0 + pd.Timedelta(days=days_ahead)
    sub = eq_near[(eq_near["Time (Thailand)"] > t0) &
                  (eq_near["Time (Thailand)"] <= t1) &
                  (eq_near["Magnitude"] >= min_mag)]
    if sub.empty:
        return float(days_ahead), 0
    return float((sub["Time (Thailand)"].min() - t0).total_seconds() / 86400), 1

def piecewise_hazard(T, E, max_day=30):
    T, E = np.asarray(T, float), np.asarray(E, int)
    rows = []
    for d in range(1, max_day+1):
        at_risk = int(np.sum(T >= (d-1)))
        events  = int(np.sum((E==1) & (T>(d-1)) & (T<=d)))
        haz = events/at_risk if at_risk > 0 else np.nan
        rows.append({"day":d,"at_risk":at_risk,"events":events,"hazard":haz})
    return pd.DataFrame(rows)

def risk_level(h):
    if pd.isna(h): return "LOW"
    if h >= 0.20:  return "VERY HIGH"
    if h >= 0.10:  return "HIGH"
    if h >= 0.05:  return "MODERATE"
    return "LOW"

RISK_COLOR = {"LOW":"#3fb950","MODERATE":"#e3b341","HIGH":"#f0883e","VERY HIGH":"#ff7b72"}
PLOT_BG    = "#ffffff"
GRID_COLOR = "#d0d7de"
FONT_COLOR = "#1f2328"

def dark_layout(fig, title="", height=380):
    fig.update_layout(
        title=dict(text=title, font=dict(color=FONT_COLOR, size=15), x=0.01),
        paper_bgcolor=PLOT_BG, plot_bgcolor="#ffffff",
        font=dict(color=FONT_COLOR, family="Inter, sans-serif"),
        height=height, margin=dict(l=50,r=20,t=40,b=40),
        legend=dict(bgcolor="rgba(0,0,0,0)", bordercolor="#d0d7de",
                    borderwidth=1, font=dict(size=11)),
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR,
                   showline=True, linecolor="#d0d7de"),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR,
                   showline=True, linecolor="#d0d7de"),
    )
    return fig

# ─── Sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    _lang_choice = st.radio("🌐 Language / ภาษา / 语言", ["ไทย", "English", "中文"], horizontal=True, key="lang_radio")
    LANG = {"ไทย": "th", "English": "en", "中文": "zh"}[_lang_choice]
    st.markdown(tr("### 🔬 ตั้งค่าแดชบอร์ด", "### 🔬 Dashboard Controls", "### 🔬 仪表板设置"))
    st.markdown("---")

    _today = datetime.today().date()
    _start_default = datetime(2026,1,23).date()
    date_range = st.date_input(
        tr("📅 ช่วงวันที่", "📅 Date Range", "📅 日期范围"),
        value=(_start_default, _today),
        min_value=datetime(2025,1,1).date(),
        max_value=_today
    )
    start_date = pd.to_datetime(date_range[0]) if len(date_range)==2 else pd.to_datetime("2026-01-23")
    end_date   = pd.to_datetime(date_range[1]) if len(date_range)==2 else pd.to_datetime(_today)

    mag_threshold = st.slider(
        tr("⚡ เกณฑ์ขนาดแผ่นดินไหว (พยากรณ์)", "⚡ Magnitude Threshold (Forecast)", "⚡ 震级阈值（预测）"),
        min_value=1.0, max_value=10.0, value=4.0, step=0.5
    )
    radius_km = st.slider(tr("📡 รัศมี (กม.)", "📡 Radius (km)", "📡 半径（公里）"), 100, 1000, 1000, step=100)
    days_ahead = st.slider(tr("📆 ช่วงพยากรณ์ (วัน)", "📆 Forecast Window (days)", "📆 预测窗口（天）"), 7, 60, 30)

    st.markdown("---")
    radon_days = st.radio(tr("📊 ค่าเรดอนที่ใช้", "📊 Radon value used", "📊 使用的氡值"), [1, 7],
                          format_func=lambda d: tr("เฉลี่ย 1 วัน (Short Term)", "1-day average (Short Term)", "1 天平均（短期）") if d == 1
                                                else tr("เฉลี่ย 7 วัน", "7-day average", "7 天平均"))
    use_legacy = st.toggle(tr("รวมข้อมูลเก่าก่อน 17 ต.ค. 2026", "Include legacy data before 17 Oct 2026", "包含 2026 年 10 月 17 日之前的旧数据"), value=False,
                           help=tr("เติมข้อมูลช่วงก่อนที่แท็บ Radon_Validated เริ่มบันทึก จากแท็บ ชีต1 (OCR ดิบ ยังไม่ผ่านการตรวจยืนยัน) "
                                "ใช้เมื่อต้องการช่วงเวลายาวขึ้นสำหรับวิเคราะห์",
                                "Fills the period before Radon_Validated starts, from the legacy sheet (raw OCR, not yet validated). "
                                "Use it when you need a longer period for analysis.", "补充 Radon_Validated 开始记录之前的时段，数据来自旧工作表（原始 OCR，尚未验证）。需要更长的分析时段时使用。"))

    st.markdown("---")
    realtime = st.toggle(tr("🔴 จำลองเรียลไทม์", "🔴 Real-time Simulation", "🔴 实时模拟"), value=True)
    refresh_sec = st.slider(tr("รีเฟรชทุก (วินาที)", "Refresh every (sec)", "刷新间隔（秒）"), 5, 60, 10, disabled=not realtime)

    st.markdown("---")
    st.markdown(tr("**📍 ข้อมูลสถานี**", "**📍 Station Info**", "**📍 站点信息**"))
    st.markdown(tr("<span>ละติจูด: <b>18.795°N</b> &nbsp; ลองจิจูด: <b>98.953°E</b></span>",
                   "<span>Lat: <b>18.795°N</b> &nbsp; Lon: <b>98.953°E</b></span>", "<span>纬度: <b>18.795°N</b> &nbsp; 经度: <b>98.953°E</b></span>"), unsafe_allow_html=True)
    st.markdown(tr("ที่ตั้ง: เชียงใหม่", "Location: Chiang Mai, TH", "位置: 泰国清迈"))

# ─── Load data ───────────────────────────────────────────────────────────────
station = (18.795, 98.953)

with st.spinner(tr("🔄 กำลังดึงข้อมูลจาก Google Sheets และ Earthquake database...", "🔄 Loading data from Google Sheets and the earthquake database...", "🔄 正在从 Google Sheets 和地震数据库加载数据...")):
    radon_full = load_radon_data(radon_days, use_legacy, LANG)
    eq_full    = load_eq_data(LANG)

# สถานะข้อมูลใน sidebar
data_ok   = len(radon_full) > 100 and len(eq_full) > 10
src_label = tr("🟢 ข้อมูลจริง", "🟢 Live Data", "🟢 实时数据") if data_ok else tr("🟡 ข้อมูลจำลอง (สำรอง)", "🟡 Mock Data (fallback)", "🟡 模拟数据（备用）")
st.sidebar.markdown(tr(f"**แหล่งข้อมูล:** {src_label}", f"**Data source:** {src_label}", f"**数据来源:** {src_label}"))
st.sidebar.markdown(tr(f"<span>เรดอน: <b>{len(radon_full):,}</b> แถว | แผ่นดินไหว: <b>{len(eq_full):,}</b> แถว</span>",
                       f"<span>Radon: <b>{len(radon_full):,}</b> rows | EQ: <b>{len(eq_full):,}</b> rows</span>", f"<span>氡: <b>{len(radon_full):,}</b> 行 | 地震: <b>{len(eq_full):,}</b> 行</span>"), unsafe_allow_html=True)

# Filter by date range
radon = radon_full.loc[start_date:end_date].copy()
eq_sel = eq_full[(eq_full["Time (Thailand)"] >= start_date) &
                 (eq_full["Time (Thailand)"] <= end_date)].copy()

# Distance filter
eq_sel["distance_km"] = haversine_km(
    station[0], station[1], eq_sel["Latitude"].values, eq_sel["Longitude"].values)
eq_near = eq_sel[eq_sel["distance_km"] <= radius_km].copy()

# Rolling IQR (30-day window) — สะท้อนพฤติกรรมปัจจุบัน
Q1, Q3, IQR, upper, radon_anom, upper_rolling = compute_rolling_iqr_anomaly(radon, window_days=30)

# Time-to-EQ survival data — ใช้ 1,000 anomaly ล่าสุด
# อ้างอิง: Recency Bias in Precursor Studies + Sliding Window Analysis
sample_anom = radon_anom.iloc[-1000:] if len(radon_anom) > 1000 else radon_anom
min_mag_list = [3.0, 4.0, 5.0]
rows = []
for t in sample_anom.index:
    row = {"Anomaly_Time": t, "pCi/L": float(sample_anom.loc[t] if not isinstance(sample_anom.loc[t], pd.Series) else sample_anom.loc[t].iloc[0])}
    for m in min_mag_list:
        dt, ev = time_to_first_eq(t, eq_near, days_ahead=days_ahead, min_mag=m)
        row[f"dt_M{str(m).replace('.','')}"]=dt
        row[f"ev_M{str(m).replace('.','')}"]=ev
    rows.append(row)
if not rows:
    dt_df = pd.DataFrame(columns=["pCi/L","dt_M30","ev_M30","dt_M40","ev_M40","dt_M50","ev_M50"])
    dt_df.index.name = "Anomaly_Time"
else:
    dt_df = pd.DataFrame(rows).set_index("Anomaly_Time")

T3,E3 = dt_df["dt_M30"], dt_df["ev_M30"]
T4,E4 = dt_df["dt_M40"], dt_df["ev_M40"]
T5,E5 = dt_df["dt_M50"], dt_df["ev_M50"]

dt_3_4 = dt_df.loc[(E3==1)&(E4==0),"dt_M30"].dropna()
dt_4_5 = dt_df.loc[(E4==1)&(E5==0),"dt_M40"].dropna()
dt_5up = dt_df.loc[E5==1,"dt_M50"].dropna()

# Hazard (for selected mag threshold)
# snap mag_threshold ให้ตรงกับ min_mag_list ที่มีอยู่
_snap = min(min_mag_list, key=lambda x: abs(x - mag_threshold))
key = str(_snap).replace(".","")
T_sel = dt_df[f"dt_M{key}"]; E_sel = dt_df[f"ev_M{key}"]
haz_df = piecewise_hazard(T_sel.values, E_sel.values, max_day=days_ahead)
tail_start = max(1, int(days_ahead*0.7))
tail = haz_df.loc[haz_df["day"]>=tail_start,"hazard"].dropna()
baseline = float(tail.mean()) if len(tail) else 0.01
baseline_safe = max(baseline, 1e-6)
haz_df["risk_level"] = haz_df["hazard"].apply(risk_level)
anchor = radon_anom.index[-1] if len(radon_anom) else end_date
haz_df["forecast_date"] = [anchor + timedelta(days=int(d)-1) for d in haz_df["day"]]

# ─── Header ──────────────────────────────────────────────────────────────────
now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
_last_radon = radon_full.index.max()
_stale_days = (pd.Timestamp.now() - _last_radon).total_seconds() / 86400
_last_eq = eq_full["Time (Thailand)"].max()
_eq_age_days = (pd.Timestamp.now() - _last_eq).total_seconds() / 86400
# ตรวจคุณภาพข้อมูลแผ่นดินไหว: พิกัด/ขนาดที่เป็นไปไม่ได้ มักเกิดจากคอลัมน์เลื่อนหรือพิมพ์ผิด
_bad_eq = eq_full[(eq_full["Longitude"] < 60) | (eq_full["Longitude"] > 180) |
                  (eq_full["Latitude"].abs() > 90) | (eq_full["Magnitude"] < 0) | (eq_full["Magnitude"] > 10)]
st.markdown(f"""
<div style="background:#ffffff;border:1px solid #d0d7de;border-radius:12px;padding:12px 20px;
            margin-bottom:12px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
  <div>
    <span style="font-size:1.3rem;font-weight:700;color:#1f2328;">🔬 Radon & Earthquake Hazard Dashboard</span>
    <span style="margin-left:8px;background:#eaeef2;border:1px solid #d0d7de;border-radius:999px;padding:2px 10px;font-size:0.7rem;font-weight:600;color:#0a3069;">{tr("ต้นแบบเชิงวิจัย", "Research prototype", "研究原型")}</span>
    <div style="font-size:0.78rem;color:#57606a;margin-top:2px;">
      iRES-MCM · RMUTI &nbsp;|&nbsp; {tr("สถานีเชียงใหม่", "Chiang Mai Station", "清迈站")} ({station[0]}°N, {station[1]}°E) &nbsp;|&nbsp; {tr(f"รัศมี {radius_km} กม.", f"Radius {radius_km} km", f"半径 {radius_km} 公里")}
    </div>
  </div>
  <div style="text-align:right;font-size:0.78rem;color:#57606a;">
    <span class="live-dot"></span><b style="color:#2e8b57;">LIVE</b> &nbsp;{now_str}<br>
    {tr("เรดอนล่าสุด", "Latest radon", "最新氡数据")}: <b style="color:{'#2e8b57' if _stale_days <= 1 else '#c0392b'};">{_last_radon:%d/%m/%Y %H:%M}</b>
    &nbsp;|&nbsp; {tr("แผ่นดินไหวล่าสุด", "Latest EQ", "最新地震")}: <b style="color:{'#2e8b57' if _eq_age_days <= 7 else '#b7791f'};">{_last_eq:%d/%m/%Y}</b>
  </div>
</div>
""", unsafe_allow_html=True)
st.info(tr("ℹ️ แดชบอร์ดนี้เป็นต้นแบบเชิงวิจัยสำหรับเฝ้าระวังและศึกษาความสัมพันธ์ระหว่างเรดอนกับแผ่นดินไหว "
           "ไม่ใช่ระบบเตือนภัยและไม่ใช่คำพยากรณ์ — โปรดติดตามประกาศอย่างเป็นทางการจากกรมอุตุนิยมวิทยา",
           "ℹ️ This dashboard is a research prototype for monitoring and studying the relationship between radon and earthquakes. "
           "It is not an early-warning system and not a prediction — please follow official announcements from the Thai Meteorological Department.", "ℹ️ 本仪表板是用于监测并研究氡与地震关系的研究原型，不是预警系统，也不是预测 —— 请以泰国气象厅的官方公告为准。"))
if len(_bad_eq) > 0:
    st.error(tr(f"🚩 พบข้อมูลแผ่นดินไหว {len(_bad_eq)} แถวที่พิกัดหรือขนาดผิดปกติ (เช่น คอลัมน์เลื่อน) "
                f"ล่าสุดที่ {_bad_eq['Time (Thailand)'].max():%d/%m/%Y %H:%M} — ตรวจสอบชีต earthquakes_info "
                "ผลวิเคราะห์อาจคลาดเคลื่อนจนกว่าจะแก้",
                f"🚩 Found {len(_bad_eq)} earthquake rows with impossible coordinates or magnitude (e.g. shifted columns), "
                f"latest at {_bad_eq['Time (Thailand)'].max():%d/%m/%Y %H:%M} — check the earthquakes_info sheet. "
                "Results may be inaccurate until fixed.", f"🚩 发现 {len(_bad_eq)} 行地震数据的坐标或震级不可能（如列错位），最新一条为 {_bad_eq['Time (Thailand)'].max():%d/%m/%Y %H:%M} —— 请检查 earthquakes_info 工作表。在修复之前分析结果可能不准确。"))
if _eq_age_days > 7:
    st.warning(tr(f"⚠️ ข้อมูลแผ่นดินไหวล่าสุดคือ {_last_eq:%d/%m/%Y} (เก่า {_eq_age_days:.0f} วัน) — อัปเดตชีต earthquakes_info เพื่อให้ผลเป็นปัจจุบัน",
                  f"⚠️ Latest earthquake record is {_last_eq:%d/%m/%Y} ({_eq_age_days:.0f} days old) — update the earthquakes_info sheet to keep results current", f"⚠️ 最新地震记录为 {_last_eq:%d/%m/%Y}（已过 {_eq_age_days:.0f} 天）—— 请更新 earthquakes_info 工作表以保持结果最新"))
if _stale_days > 1:
    st.warning(tr(f"⚠️ ข้อมูลเรดอนไม่ได้อัปเดตมา {_stale_days:.1f} วัน (ล่าสุด {_last_radon:%d/%m/%Y %H:%M}) — โปรดตรวจสอบเครื่องวัดหรือระบบส่งข้อมูล",
                  f"⚠️ Radon data has not been updated for {_stale_days:.1f} days (latest {_last_radon:%d/%m/%Y %H:%M}) — please check the sensor or data pipeline", f"⚠️ 氡数据已 {_stale_days:.1f} 天未更新（最新 {_last_radon:%d/%m/%Y %H:%M}）—— 请检查传感器或数据传输系统"))

# ─── KPI Row ─────────────────────────────────────────────────────────────────
c1,c2,c3,c4,c5 = st.columns(5)
peak_day = int(haz_df.loc[haz_df["hazard"].idxmax(),"day"]) if haz_df["hazard"].notna().any() else 0
n_high = int((haz_df["risk_level"].isin(["HIGH","VERY HIGH"])).sum())
latest_radon = float(radon_anom.iloc[-1]) if len(radon_anom) else 0.0
eq_count = len(eq_near[eq_near["Magnitude"]>=mag_threshold])

_h0 = float(haz_df["hazard"].iloc[0]) if len(haz_df) and pd.notna(haz_df["hazard"].iloc[0]) else 0.0
_lvl = risk_level(_h0)
_lvl_color = {"LOW":"#2e8b57","MODERATE":"#b7791f","HIGH":"#d9622b","VERY HIGH":"#c0392b"}.get(_lvl,"#2e8b57")
_lvl_bg    = {"LOW":"#e3f4e8","MODERATE":"#fdf1d0","HIGH":"#fde6d6","VERY HIGH":"#fbdcd8"}.get(_lvl,"#e3f4e8")
c1.markdown(f"""
<div style="background:{_lvl_bg};border:2px solid {_lvl_color};border-radius:10px;padding:10px 14px;min-height:112px;">
  <div style="font-size:0.72rem;color:#57606a;">{tr("ความเสี่ยงวันนี้", "Today's risk", "今日风险")} (M≥{mag_threshold})</div>
  <div style="font-size:1.9rem;font-weight:800;color:{_lvl_color};line-height:1.2;">● {_lvl}</div>
  <div style="font-size:0.72rem;color:#57606a;">hazard {_h0:.3f} · {tr(f"ใน {days_ahead} วัน เสี่ยงสูง {n_high} วัน", f"{n_high} high-risk days in {days_ahead}", f"{days_ahead} 天内有 {n_high} 个高风险日")}</div>
</div>""", unsafe_allow_html=True)
c2.metric(tr("🌫️ Anomaly ล่าสุด", "🌫️ Latest anomaly", "🌫️ 最新异常"), f"{latest_radon:.2f} pCi/L", f"{latest_radon-upper:+.1f} " + tr("เทียบขอบ IQR", "vs IQR bound", "相对 IQR 上界"))
c3.metric(tr("⚠️ Anomaly ทั้งหมด", "⚠️ Total anomalies", "⚠️ 异常总数"), f"{len(radon_anom):,}", tr(f"ขอบบน IQR: {upper:.2f}", f"IQR upper: {upper:.2f}", f"IQR 上界: {upper:.2f}"))
c4.metric(tr("🌍 แผ่นดินไหวใกล้สถานี", "🌍 Nearby earthquakes", "🌍 附近地震"), tr(f"{eq_count} ครั้ง", f"{eq_count} events", f"{eq_count} 次"), tr(f"M≥{mag_threshold}, R≤{radius_km} กม.", f"M≥{mag_threshold}, R≤{radius_km} km", f"M≥{mag_threshold}, R≤{radius_km} 公里"))
c5.metric(tr("📈 วัน hazard สูงสุด", "📈 Peak hazard day", "📈 最大 hazard 日"), f"Day {peak_day}", tr(f"สูงสุด: {haz_df['hazard'].max():.3f}", f"Max: {haz_df['hazard'].max():.3f}", f"最大: {haz_df['hazard'].max():.3f}"))

st.markdown("<br>", unsafe_allow_html=True)

# ─── Tab styling (white theme) ───────────────────────────────────────────────
st.markdown("""
<style>
  div[role="tablist"] { gap:8px !important; border-bottom:none !important; overflow-x:auto; padding-bottom:6px; }
  [role="tab"], button[data-baseweb="tab"] { background:#ffffff !important; border:1px solid #d0d7de !important;
      border-radius:999px !important; padding:6px 18px !important; color:#57606a !important; white-space:nowrap; height:auto !important; }
  [role="tab"][aria-selected="true"], button[data-baseweb="tab"][aria-selected="true"] {
      background:#0969da !important; color:#ffffff !important; border-color:#0969da !important; }
  div[data-baseweb="tab-highlight"], div[data-baseweb="tab-border"] { display:none !important; }
  [role="tab"] p, [role="tab"] div { color:inherit !important; font-weight:600 !important; }
  div[data-baseweb="tab-panel"] { padding-top:10px; }
</style>
""", unsafe_allow_html=True)

tab_radon, tab_map, tab_fc, tab_stats, tab_verify = st.tabs([
    tr("📡 เรดอน", "📡 Radon", "📡 氡"), tr("🌍 แผ่นดินไหว", "🌍 Earthquakes", "🌍 地震"), tr("🚨 พยากรณ์ความเสี่ยง", "🚨 Risk forecast", "🚨 风险预测"), tr("📈 สถิติ Precursor", "📈 Precursor stats", "📈 前兆统计"), tr("✅ ตรวจสอบย้อนหลัง", "✅ Back-testing", "✅ 回溯检验")
])
tab_surv = tab_corr = tab_stats   # Section 3,4,6 อยู่แท็บสถิติ
tab_opt = tab_verify              # Section 7,8 อยู่แท็บตรวจสอบย้อนหลัง

with safe_tab(tab_radon, "Radon"):
    # ═══════════════════════════════════════════════════════════════════════════
    # SECTION 1 — Radon Time Series
    # ═══════════════════════════════════════════════════════════════════════════
    st.markdown(f'<div class="section-header">{tr("📊 กราฟเรดอนและจุดผิดปกติ (Anomaly)", "📊 Radon time series & anomalies", "📊 氡时间序列与异常")}</div>', unsafe_allow_html=True)
    st.caption(tr("Anomaly = ค่าที่สูงกว่าขอบบน Rolling IQR (Q3 + 1.5×IQR ของ 30 วันย้อนหลัง) · ลากบนกราฟเพื่อซูมได้", "Anomaly = a value above the Rolling IQR upper bound (Q3 + 1.5×IQR over the previous 30 days) · drag on the chart to zoom", "异常 = 超过 Rolling IQR 上界的值（过去 30 天的 Q3 + 1.5×IQR）· 在图上拖动可缩放"))

    # downsample for display (max 2000 pts)
    step = max(1, len(radon)//2000)
    radon_plot = radon.iloc[::step]
    anom_plot  = radon_anom

    fig1 = go.Figure()
    fig1.add_trace(go.Scatter(
        x=radon_plot.index, y=radon_plot.values,
        mode="lines", name=tr("เรดอน (pCi/L)", "Radon (pCi/L)", "氡 (pCi/L)"),
        line=dict(color="#388bfd", width=1.2), opacity=0.85
    ))
    fig1.add_trace(go.Scatter(
        x=anom_plot.index, y=anom_plot.values,
        mode="markers", name="Anomaly",
        marker=dict(color="#ff7b72", size=6, symbol="circle",
                    line=dict(color="#ff7b72", width=1))
    ))
    fig1.add_hline(y=float(upper), line_dash="dash", line_color="#f0883e",
                   annotation_text=tr(f"ขอบบน IQR (ทั้งช่วง) = {upper:.2f}", f"Global IQR Upper = {upper:.2f}", f"整体 IQR 上界 = {upper:.2f}"), annotation_font_color="#f0883e")
    # Rolling IQR upper bound
    upper_r = upper_rolling.dropna()
    if len(upper_r) > 0:
        step_r = max(1, len(upper_r)//500)
        fig1.add_trace(go.Scatter(
            x=upper_r.iloc[::step_r].index,
            y=upper_r.iloc[::step_r].values,
            mode="lines", name=tr("ขอบบน Rolling IQR (30 วัน)", "Rolling IQR Upper (30d)", "Rolling IQR 上界 (30 天)"),
            line=dict(color="#e3b341", width=1.2, dash="dot"), opacity=0.8
        ))
    fig1.add_hline(y=float(Q3), line_dash="dot", line_color="#3fb950",
                   annotation_text=f"Q3={Q3:.2f}", annotation_font_color="#3fb950")
    dark_layout(fig1, tr(f"เรดอน Short Term — พบ Anomaly {len(radon_anom)} จุด", f"Radon Short Term — {len(radon_anom)} anomalies detected", f"氡短期值 — 检测到 {len(radon_anom)} 个异常"), height=300)
    st.plotly_chart(fig1, use_container_width=True)


with safe_tab(tab_map, "Map"):
    # ═══════════════════════════════════════════════════════════════════════════
    # SECTION 2 — Earthquake Map
    # ═══════════════════════════════════════════════════════════════════════════
    st.markdown(f'<div class="section-header">{tr("🗺️ แผนที่แผ่นดินไหว", "🗺️ Earthquake map", "🗺️ 地震地图")}</div>', unsafe_allow_html=True)
    st.caption(tr("จุดแต่ละจุดคือแผ่นดินไหวในรัศมีที่เลือก สีและขนาดตามความแรง (Magnitude)", "Each dot is an earthquake within the selected radius; colour and size follow magnitude", "每个点是所选半径内的一次地震；颜色和大小随震级变化"))

    col_map, col_eq_stats = st.columns([3,1])
    with col_map:
        eq_map = eq_near.copy()
        eq_map["mag_size"] = (eq_map["Magnitude"] - 2) * 5
        eq_map["label"] = "" if eq_map.empty else eq_map.apply(
            lambda r: f"M{r['Magnitude']:.1f} | {r['Time (Thailand)'].strftime('%Y-%m-%d')}<br>{tr('ระยะ', 'Dist', '距离')}: {r['distance_km']:.0f} {tr('กม.', 'km', '公里')}",
            axis=1)
        fig_map = go.Figure()
        # EQ scatter
        fig_map.add_trace(go.Scattergeo(
            lat=eq_map["Latitude"].tolist(),
            lon=eq_map["Longitude"].tolist(),
            mode="markers",
            marker=dict(
                size=eq_map["mag_size"].clip(3,25).tolist(),
                color=eq_map["Magnitude"].tolist(),
                colorscale=[[0,"#3fb950"],[0.4,"#e3b341"],[0.7,"#f0883e"],[1,"#ff7b72"]],
                colorbar=dict(title=tr("ขนาด", "Mag", "震级"), thickness=10, len=0.6),
                opacity=0.75, line=dict(width=0)
            ),
            text=eq_map["label"].tolist(), hoverinfo="text", name=tr("แผ่นดินไหว", "Earthquakes", "地震")
        ))
        # Station
        fig_map.add_trace(go.Scattergeo(
            lat=[station[0]], lon=[station[1]],
            mode="markers+text",
            marker=dict(size=14, color="#f1c40f", symbol="star"),
            text=[tr("📡 สถานี", "📡 Station", "📡 站点")], textposition="top center",
            textfont=dict(color="#f1c40f", size=11),
            name=tr("สถานีวัดเรดอน", "Radon Station", "氡监测站"), hoverinfo="name"
        ))
        fig_map.update_geos(
            center=dict(lat=station[0], lon=station[1]),
            projection_scale=4,
            showland=True, landcolor="#1c2230",
            showocean=True, oceancolor="#0d1117",
            showcoastlines=True, coastlinecolor="#30363d",
            showframe=False, showcountries=True, countrycolor="#30363d",
            bgcolor=PLOT_BG
        )
        fig_map.update_layout(
            paper_bgcolor=PLOT_BG, font=dict(color=FONT_COLOR),
            height=380, margin=dict(l=0,r=0,t=30,b=0),
            legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=10)),
            title=dict(text=tr(f"ตำแหน่งแผ่นดินไหวในรัศมี {radius_km} กม. (N={len(eq_near)})", f"EQ locations within {radius_km} km (N={len(eq_near)})", f"{radius_km} 公里内的地震位置 (N={len(eq_near)})"),
                       font=dict(color=FONT_COLOR, size=12), x=0.01)
        )
        st.plotly_chart(fig_map, use_container_width=True)

    with col_eq_stats:
        st.markdown(tr("**📊 สถิติแผ่นดินไหว**", "**📊 EQ Stats**", "**📊 地震统计**"))
        for m, color in [(3.0,"#2e8b57"),(4.0,"#c8860a"),(5.0,"#c05000"),(6.0,"#c0392b")]:
            cnt = int((eq_near["Magnitude"]>=m).sum())
            st.markdown(f"""
            <div style="background:#ffffff;border:1px solid #d0d7de;border-radius:8px;
                        padding:10px;margin-bottom:8px;text-align:center;">
              <div style="font-size:1.4rem;font-weight:700;color:{color};">{cnt}</div>
              <div style="font-size:0.72rem;color:#8b949e;">M ≥ {m}</div>
            </div>""", unsafe_allow_html=True)
        max_mag = eq_near["Magnitude"].max() if len(eq_near) else 0
        st.markdown(f"""
        <div style="background:#ffffff;border:1px solid #d0d7de;border-radius:8px;
                    padding:10px;margin-bottom:8px;text-align:center;">
          <div style="font-size:1.4rem;font-weight:700;color:#c0392b;">{max_mag:.1f}</div>
          <div style="font-size:0.72rem;color:#57606a;">{tr("ขนาดสูงสุด", "Max Magnitude", "最大震级")}</div>
        </div>""", unsafe_allow_html=True)

        # Detection capability
        total_eq = len(eq_near)
        eq_before_anom = 0
        for t in radon_anom.index:
            window_start = t - pd.Timedelta(days=30)
            matched = eq_near[
                (eq_near["Time (Thailand)"] >= t) &
                (eq_near["Time (Thailand)"] <= t + pd.Timedelta(days=30)) &
                (eq_near["Magnitude"] >= mag_threshold)
            ]
            eq_before_anom += len(matched)
        detect_pct = min(100.0, (eq_before_anom / total_eq * 100)) if total_eq > 0 else 0
        detect_color = "#2e8b57" if detect_pct >= 60 else "#c8860a" if detect_pct >= 30 else "#c0392b"
        st.markdown(f"""
        <div style="background:#ffffff;border:1px solid #d0d7de;border-radius:8px;
                    padding:10px;margin-bottom:8px;text-align:center;">
          <div style="font-size:1.4rem;font-weight:700;color:{detect_color};">{detect_pct:.1f}%</div>
          <div style="font-size:0.72rem;color:#57606a;">{tr("🎯 จับสัญญาณ EQ ได้", "🎯 EQ signals detected", "🎯 检测到的地震信号")}</div>
          <div style="font-size:0.65rem;color:#6e7781;">{tr(f"M≥{mag_threshold} ใน 30 วันหลัง Anomaly", f"M≥{mag_threshold} within 30 days after an anomaly", f"异常后 30 天内 M≥{mag_threshold}")}</div>
        </div>""", unsafe_allow_html=True)


with safe_tab(tab_surv, "Survival"):
    # ═══════════════════════════════════════════════════════════════════════════
    # SECTION 3 & 4 — Precursor + Survival (side by side)
    # ═══════════════════════════════════════════════════════════════════════════
    col3, col4 = st.columns(2)

    with col3:
        st.markdown(f'<div class="section-header">{tr("📦 ระยะเวลาก่อนเกิดแผ่นดินไหว (Δt)", "📦 Lead time before earthquakes (Δt)", "📦 地震前的提前时间 (Δt)")}</div>', unsafe_allow_html=True)
        st.caption(tr("แต่ละกล่องคือจำนวนวันจากที่เรดอนผิดปกติจนเกิดแผ่นดินไหว แยกตามความแรง", "Each box shows the days from a radon anomaly until an earthquake, grouped by magnitude", "每个箱体表示从氡异常到发生地震的天数，按震级分组"))

        groups_data = {"3≤M<4": dt_3_4.values, "4≤M<5": dt_4_5.values, "M≥5": dt_5up.values}
        groups_data = {k: v for k, v in groups_data.items() if len(v) > 0}

        if groups_data:
            colors = {"3≤M<4":"#3fb950","4≤M<5":"#e3b341","M≥5":"#ff7b72"}
            fig3 = go.Figure()
            rng = np.random.default_rng(0)
            for i,(gname, gdata) in enumerate(groups_data.items()):
                fig3.add_trace(go.Box(
                    y=gdata, name=gname,
                    marker_color=colors.get(gname,"#58a6ff"),
                    boxmean=True, jitter=0.4, pointpos=-1.8,
                    marker=dict(size=4, opacity=0.5)
                ))

            # Mann-Whitney annotation
            if len(dt_4_5)>1 and len(dt_5up)>1:
                stat, p = mannwhitneyu(dt_4_5, dt_5up, alternative="two-sided")
                annot = f"M-W U test (M4 vs M5): p={p:.4f} {tr('✓ มีนัยสำคัญ', '✓ sig', '✓ 显著') if p<0.05 else tr('✗ ไม่มีนัยสำคัญ', '✗ n.s.', '✗ 不显著')}"
            else:
                annot = tr("ข้อมูลไม่พอสำหรับ M-W U test", "Not enough data for M-W U test", "数据不足，无法进行 M-W U 检验")

            dark_layout(fig3, tr("Δt ก่อนแผ่นดินไหว แยกตามขนาด", "Precursor Δt by Magnitude Group", "按震级分组的前兆 Δt"), height=360)
            fig3.update_layout(
                yaxis_title=tr("จำนวนวันก่อนแผ่นดินไหว (Δt)", "Days before EQ (Δt)", "地震前天数 (Δt)"),
                annotations=[dict(text=annot, xref="paper", yref="paper",
                                  x=0.01, y=1.05, showarrow=False,
                                  font=dict(size=10, color="#8b949e"))]
            )
            st.plotly_chart(fig3, use_container_width=True)
        else:
            st.info(tr("ข้อมูลเหตุการณ์ไม่เพียงพอสำหรับการวิเคราะห์ Precursor", "Insufficient event data for precursor analysis.", "事件数据不足，无法进行前兆分析。"))

    with col4:
        st.markdown(f'<div class="section-header">{tr("📈 โอกาสที่ยังไม่เกิดแผ่นดินไหว (Kaplan-Meier)", "📈 Chance of no earthquake yet (Kaplan-Meier)", "📈 尚未发生地震的概率 (Kaplan-Meier)")}</div>', unsafe_allow_html=True)
        st.caption(tr("เส้นลดลงเร็ว = แผ่นดินไหวเกิดตามหลัง Anomaly เร็วหรือบ่อย · S(t) = โอกาสที่ยังไม่เกิด", "A fast-falling curve = earthquakes follow anomalies quickly or often · S(t) = probability of no earthquake yet", "曲线下降越快 = 异常之后地震发生得越快或越频繁 · S(t) = 尚未发生地震的概率"))

        fig4 = go.Figure()
        km_configs = [(T3,E3,"M≥3","#3fb950"),(T4,E4,"M≥4","#e3b341"),(T5,E5,"M≥5","#ff7b72")]
        for T,E,label,color in km_configs:
            if E.sum() == 0: continue
            try:
                kmf = KaplanMeierFitter()
                kmf.fit(T, event_observed=E, label=label)
                t_ = kmf.survival_function_.index
                s_ = kmf.survival_function_[label].values
                ci = kmf.confidence_interval_
                lo = ci.iloc[:,0].values
                hi = ci.iloc[:,1].values
                r,g,b = tuple(int(color.lstrip('#')[i:i+2],16) for i in (0,2,4))
                fig4.add_trace(go.Scatter(
                    x=list(t_)+list(t_[::-1]), y=list(hi)+list(lo[::-1]),
                    fill="toself",
                    fillcolor=f"rgba({r},{g},{b},0.15)",
                    line=dict(width=0), showlegend=False, hoverinfo="skip"
                ))
                fig4.add_trace(go.Scatter(
                    x=t_, y=s_, mode="lines", name=label,
                    line=dict(color=color, width=2)
                ))
            except Exception:
                pass

        dark_layout(fig4, tr(f"Kaplan-Meier S(t) — ช่วง {days_ahead} วัน, R≤{radius_km} กม.", f"Kaplan-Meier S(t) — window={days_ahead}d, R≤{radius_km}km", f"Kaplan-Meier S(t) — 窗口 {days_ahead} 天, R≤{radius_km} 公里"), height=360)
        fig4.update_layout(
            xaxis_title=tr("วันนับจากเรดอนผิดปกติ", "Days since radon anomaly", "氡异常后的天数"),
            yaxis_title=tr("ความน่าจะเป็นที่ยังไม่เกิด S(t)", "Survival probability S(t)", "生存概率 S(t)"),
            yaxis=dict(range=[0,1.05])
        )
        st.plotly_chart(fig4, use_container_width=True)


with safe_tab(tab_fc, "Forecast"):
    # ═══════════════════════════════════════════════════════════════════════════
    # SECTION 5 — Hazard Forecast
    # ═══════════════════════════════════════════════════════════════════════════
    st.markdown(f'<div class="section-header">{tr(f"🚨 พยากรณ์ความเสี่ยงแผ่นดินไหว (M≥{mag_threshold}, R≤{radius_km} กม.)", f"🚨 Earthquake risk forecast (M≥{mag_threshold}, R≤{radius_km} km)", f"🚨 地震风险预测 (M≥{mag_threshold}, R≤{radius_km} 公里)")}</div>', unsafe_allow_html=True)
    st.caption(tr("hazard = โอกาสเกิดแผ่นดินไหวต่อวันหลังพบ Anomaly ล่าสุด · เขียว → แดง = ต่ำ → สูงมาก", "hazard = daily chance of an earthquake after the latest anomaly · green → red = low → very high", "hazard = 最近一次异常后每天发生地震的概率 · 绿 → 红 = 低 → 很高"))

    col5a, col5b = st.columns([2,1])

    with col5a:
        fig5 = go.Figure()

        # Color-coded hazard bars
        for rl, color in RISK_COLOR.items():
            sub = haz_df[haz_df["risk_level"]==rl]
            if len(sub):
                fig5.add_trace(go.Bar(
                    x=sub["forecast_date"], y=sub["hazard"],
                    name=rl, marker_color=color, opacity=0.85,
                    width=86400000*0.8  # bar width in ms
                ))

        fig5.add_hline(y=baseline_safe, line_dash="dot", line_color="#8b949e",
                       annotation_text=tr(f"ค่าพื้นฐาน={baseline_safe:.4f}", f"Baseline={baseline_safe:.4f}", f"基线={baseline_safe:.4f}"), annotation_font_color="#8b949e")
        fig5.add_hline(y=0.10, line_dash="dash", line_color="#f0883e",
                       annotation_text="HIGH (0.10)", annotation_font_color="#f0883e")
        fig5.add_hline(y=0.20, line_dash="dash", line_color="#ff7b72",
                       annotation_text="VERY HIGH (0.20)", annotation_font_color="#ff7b72")

        dark_layout(fig5, tr(f"พยากรณ์ Hazard — วันอ้างอิง: {anchor.strftime('%Y-%m-%d')}", f"Hazard Forecast — Anchor: {anchor.strftime('%Y-%m-%d')}", f"Hazard 预测 — 基准日: {anchor.strftime('%Y-%m-%d')}"), height=320)
        fig5.update_layout(
            barmode="stack",
            xaxis_title=tr("วันที่พยากรณ์", "Forecast Date", "预测日期"),
            yaxis_title=tr("อัตรา Hazard รายวัน", "Daily Hazard Rate", "每日 Hazard 率"),
            bargap=0.05
        )
        st.plotly_chart(fig5, use_container_width=True)

    with col5b:
        st.markdown(tr("**📋 รายงานพยากรณ์**", "**📋 Forecast Report**", "**📋 预测报告**"))
        peak_haz = haz_df["hazard"].max()
        peak_d   = int(haz_df.loc[haz_df["hazard"].idxmax(),"day"]) if haz_df["hazard"].notna().any() else 0

        report_html = f"""
        <div style="background:#ffffff;border:1px solid #d0d7de;border-radius:10px;padding:14px;font-size:0.82rem;color:#1f2328;">
          <div style="margin-bottom:8px;"><span style="color:#57606a;">{tr("วันอ้างอิง", "Anchor date", "基准日")}</span><br>
            <b style="color:#1f2328;">{anchor.strftime('%Y-%m-%d')}</b></div>
          <div style="margin-bottom:8px;"><span style="color:#57606a;">{tr("Anomaly เรดอนล่าสุด", "Latest radon anomaly", "最新氡异常")}</span><br>
            <b style="color:#1a6fbf;">{latest_radon:.2f} pCi/L</b></div>
          <div style="margin-bottom:8px;"><span style="color:#57606a;">{tr("Hazard พื้นฐาน", "Baseline hazard", "基线 hazard")}</span><br>
            <b style="color:#1f2328;">{baseline_safe:.5f}</b></div>
          <div style="margin-bottom:8px;"><span style="color:#57606a;">{tr("Hazard สูงสุด", "Peak hazard", "峰值 hazard")}</span><br>
            <b style="color:#c05000;">{peak_haz:.4f}</b> <span style="color:#1f2328;">{tr(f"ที่วัน {peak_d}", f"on Day {peak_d}", f"第 {peak_d} 天")}</span></div>
          <div style="margin-bottom:8px;"><span style="color:#57606a;">{tr("วันเสี่ยงสูง", "High-risk days", "高风险日")}</span><br>
            <b style="color:#c0392b;">{n_high}</b> <span style="color:#1f2328;">/ {tr(f"{days_ahead} วัน", f"{days_ahead} days", f"{days_ahead} 天")}</span></div>
        </div>
        """
        st.markdown(report_html, unsafe_allow_html=True)

        st.markdown(tr("<br>**🗓️ ปฏิทินความเสี่ยง**", "<br>**🗓️ Risk Calendar**", "<br>**🗓️ 风险日历**"), unsafe_allow_html=True)
        risk_rows = haz_df[haz_df["risk_level"].isin(["HIGH","VERY HIGH"])].copy()
        if len(risk_rows):
            badge_map = {
                "HIGH":      '<span class="badge-high">HIGH</span>',
                "VERY HIGH": '<span class="badge-veryhigh">VERY HIGH</span>',
            }
            table_html = '<div class="risk-table"><table><tr><th>' + tr('วันที่','Date', '日期') + '</th><th>' + tr('วัน','Day', '天') + '</th><th>Hazard</th><th>' + tr('ระดับ','Level', '等级') + '</th></tr>'
            for _, r in risk_rows.iterrows():
                table_html += (
                    f"<tr><td>{r['forecast_date'].strftime('%m/%d')}</td>"
                    f"<td>{int(r['day'])}</td>"
                    f"<td>{r['hazard']:.4f}</td>"
                    f"<td>{badge_map[r['risk_level']]}</td></tr>"
                )
            table_html += "</table></div>"
            st.markdown(table_html, unsafe_allow_html=True)
        else:
            st.markdown('<span class="badge-low">' + tr("LOW — ไม่มีวันเสี่ยงสูงในช่วงพยากรณ์", "LOW — No high-risk days in window", "LOW — 预测窗口内没有高风险日") + '</span>', unsafe_allow_html=True)


with safe_tab(tab_corr, "Correlation"):
    # ═══════════════════════════════════════════════════════════════════════════
    # SECTION 6 — Correlation Timeline
    # ═══════════════════════════════════════════════════════════════════════════
    st.markdown(f'<div class="section-header">{tr("🔗 เรดอนเทียบกับแผ่นดินไหวตามเวลา", "🔗 Radon vs earthquakes over time", "🔗 氡与地震随时间的对比")}</div>', unsafe_allow_html=True)
    st.caption(tr("เส้นประแนวตั้ง = วันที่เรดอนผิดปกติ · จุดแดง = แผ่นดินไหว · กราฟล่างดูความสัมพันธ์ตามช่วงเวลาหน่วง (lag)", "Dashed vertical line = radon anomaly date · red dots = earthquakes · the lower chart shows correlation by time lag", "垂直虚线 = 氡异常日期 · 红点 = 地震 · 下图显示按时间滞后的相关性"))

    fig6 = make_subplots(specs=[[{"secondary_y": True}]])

    # Radon (downsample)
    step2 = max(1, len(radon)//1500)
    radon_ds = radon.iloc[::step2]
    fig6.add_trace(
        go.Scatter(x=radon_ds.index, y=radon_ds.values,
                   mode="lines", name=tr("เรดอน (pCi/L)", "Radon (pCi/L)", "氡 (pCi/L)"),
                   line=dict(color="#388bfd", width=1.2), opacity=0.8),
        secondary_y=False
    )

    # Anomaly markers
    fig6.add_trace(
        go.Scatter(x=radon_anom.index, y=radon_anom.values,
                   mode="markers", name=tr("Anomaly เรดอน", "Radon Anomaly", "氡异常"),
                   marker=dict(color="#ff7b72", size=5, symbol="circle")),
        secondary_y=False
    )

    # EQ scatter
    eq_plot = eq_near[eq_near["Magnitude"]>=mag_threshold].copy()
    fig6.add_trace(
        go.Scatter(x=eq_plot["Time (Thailand)"], y=eq_plot["Magnitude"],
                   mode="markers", name=f"EQ M≥{mag_threshold}",
                   marker=dict(
                       color=eq_plot["Magnitude"],
                       colorscale=[[0,"#e3b341"],[1,"#ff7b72"]],
                       size=(eq_plot["Magnitude"]-2)*3+4,
                       opacity=0.75, symbol="triangle-up"
                   )),
        secondary_y=True
    )

    dark_layout(fig6, tr("Anomaly เรดอน เทียบกับแผ่นดินไหว (สองแกน)", "Radon Anomalies vs Earthquake Events (Dual Axis)", "氡异常与地震事件（双轴）"), height=320)
    fig6.update_yaxes(title_text=tr("เรดอน (pCi/L)", "Radon (pCi/L)", "氡 (pCi/L)"), secondary_y=False,
                      gridcolor=GRID_COLOR, color=FONT_COLOR)
    fig6.update_yaxes(title_text=tr("ขนาดแผ่นดินไหว", "Earthquake Magnitude", "地震震级"), secondary_y=True,
                      gridcolor=GRID_COLOR, color=FONT_COLOR)
    fig6.update_xaxes(gridcolor=GRID_COLOR)
    st.plotly_chart(fig6, use_container_width=True)

    # Lag Correlation
    st.markdown(tr("**📉 สหสัมพันธ์ตามเวลาหน่วง: Anomaly เรดอน → แผ่นดินไหว (lag 0–30 วัน)**", "**📉 Lag Correlation: Radon Anomaly → EQ events (lag 0–30 days)**", "**📉 滞后相关性: 氡异常 → 地震事件 (滞后 0–30 天)**"))
    radon_daily = radon.resample("D").max().fillna(0)
    anom_flag   = (radon_daily > upper).astype(float)
    eq_daily    = eq_near[eq_near["Magnitude"]>=mag_threshold].set_index("Time (Thailand)")["Magnitude"].resample("D").count().reindex(radon_daily.index, fill_value=0)

    lags = list(range(0,31))
    corrs = []
    for lag in lags:
        if lag == 0:
            c = anom_flag.corr(eq_daily)
        else:
            c = anom_flag.shift(lag).dropna().corr(eq_daily.iloc[lag:])
        corrs.append(c if not np.isnan(c) else 0.0)

    fig_lag = go.Figure(go.Bar(
        x=lags, y=corrs,
        marker=dict(
            color=corrs,
            colorscale=[[0,"#30363d"],[0.5,"#388bfd"],[1,"#ff7b72"]],
            cmin=-1, cmax=1
        )
    ))
    fig_lag.add_hline(y=0, line_color="#8b949e", line_width=1)
    dark_layout(fig_lag, tr(f"สหสัมพันธ์ตามเวลาหน่วง (Anomaly เรดอน → แผ่นดินไหว M≥{mag_threshold})", f"Lag Correlation (Radon Anomaly → EQ M≥{mag_threshold})", f"滞后相关性 (氡异常 → 地震 M≥{mag_threshold})"), height=220)
    fig_lag.update_layout(xaxis_title=tr("เวลาหน่วง (วัน)", "Lag (days)", "滞后（天）"), yaxis_title="Pearson r",
                          yaxis=dict(range=[-0.3,0.3]))
    st.plotly_chart(fig_lag, use_container_width=True)




with safe_tab(tab_verify, "Back-testing"):
    # ═══════════════════════════════════════════════════════════════════════════
    # SECTION 7 — Risk Prediction vs Actual Earthquake Verification
    # ═══════════════════════════════════════════════════════════════════════════
    st.markdown(f'<div class="section-header">{tr("✅ เปรียบเทียบความเสี่ยงที่ทำนายกับแผ่นดินไหวจริง", "✅ Predicted risk vs actual earthquakes", "✅ 预测风险与实际地震对比")}</div>', unsafe_allow_html=True)
    st.caption(tr("เทียบระดับความเสี่ยงที่ระบบทำนายกับแผ่นดินไหวที่เกิดจริงในช่วงเวลาเดียวกัน", "Compares the risk level the system predicted with the earthquakes that actually occurred in the same period", "将系统预测的风险等级与同一时期实际发生的地震进行比较"))

    # สร้างตารางเปรียบเทียบจากทุก anomaly
    verify_rows = []
    for anom_time in radon_anom.index:
        radon_val = float(radon_anom.loc[anom_time]) if not isinstance(radon_anom.loc[anom_time], pd.Series) else float(radon_anom.loc[anom_time].iloc[0])
        # คำนวณ hazard สำหรับ anomaly นี้
        T_v = dt_df[f"dt_M{key}"]
        E_v = dt_df[f"ev_M{key}"]
        haz_v = piecewise_hazard(T_v.values, E_v.values, max_day=days_ahead)
        peak_h = float(haz_v["hazard"].max()) if haz_v["hazard"].notna().any() else 0.0
        rl = risk_level(peak_h)

        # หา EQ จริงที่เกิดใน 30 วันหลัง anomaly
        t_end = anom_time + pd.Timedelta(days=days_ahead)
        # ใช้ mag_threshold จริงๆ ที่ผู้ใช้เลือก (ไม่ใช่ _snap)
        # และใช้ eq_near ที่ผ่าน radius filter แล้ว
        eq_after = eq_near[
            (eq_near["Time (Thailand)"] > anom_time) &
            (eq_near["Time (Thailand)"] <= t_end) &
            (eq_near["Magnitude"] >= mag_threshold)
        ]
        eq_count_v = len(eq_after)
        eq_max_mag = float(eq_after["Magnitude"].max()) if eq_count_v > 0 else 0.0
        eq_first = eq_after["Time (Thailand)"].min().strftime("%Y-%m-%d") if eq_count_v > 0 else "-"
        dt_days = int((eq_after["Time (Thailand)"].min() - anom_time).total_seconds() / 86400) if eq_count_v > 0 else None
        matched = "✅ ใช่" if eq_count_v > 0 else "❌ ไม่"
        # Region ของ EQ แรกที่เกิดขึ้น
        if eq_count_v > 0:
            first_eq_row = eq_after.loc[eq_after["Time (Thailand)"].idxmin()]
            region_col = next((c for c in eq_after.columns if "region" in c.lower() or "พื้นที่" in c.lower()), None)
            eq_region = str(first_eq_row[region_col]) if region_col else "-"
            # ตัดให้สั้นลงถ้ายาวเกิน
            eq_region = eq_region[:50] + "..." if len(eq_region) > 50 else eq_region
        else:
            eq_region = "-"

        verify_rows.append({
            "Anomaly Date": anom_time.strftime("%Y-%m-%d"),
            "Radon (pCi/L)": round(radon_val, 2),
            "Peak Hazard": round(peak_h, 4),
            "Risk Level": rl,
            "EQ จริงไหม": matched,
            "EQ แรก": eq_first,
            "Δt (วัน)": dt_days if dt_days is not None else "-",
            "Max Mag": round(eq_max_mag, 1) if eq_count_v > 0 else "-",
            "Region": eq_region,
            "จำนวน EQ": eq_count_v,
        })

    verify_df = pd.DataFrame(verify_rows, columns=["Anomaly Date", "Radon (pCi/L)", "Peak Hazard", "Risk Level",
                                                   "EQ จริงไหม", "EQ แรก", "Δt (วัน)", "Max Mag", "Region", "จำนวน EQ"])
    if verify_df.empty:
        st.info(tr("ไม่พบ Anomaly ในช่วงวันที่ที่เลือก จึงยังไม่มีข้อมูลให้ตรวจสอบย้อนหลัง — ลองขยายช่วงวันที่ให้ยาวขึ้น (Rolling IQR ต้องใช้ข้อมูลย้อนหลังประมาณ 30 วัน)",
                   "No anomalies were found in the selected date range, so there is nothing to back-test — try a longer date range (the Rolling IQR needs about 30 days of history)",
                   "所选日期范围内没有发现异常，因此无法回溯检验 —— 请扩大日期范围（Rolling IQR 需要约 30 天的历史数据）"))
    verify_df = verify_df.sort_values("Anomaly Date", ascending=False).reset_index(drop=True)
    for _c in ("Δt (วัน)", "Max Mag"):   # คอลัมน์ผสมตัวเลขกับ "-" ต้องเป็นข้อความเพื่อให้ตารางแสดงได้
        verify_df[_c] = verify_df[_c].astype(str)

    # ── กราฟ ──────────────────────────────────────────────────────────────────
    st.markdown(tr("**📊 กราฟ: Peak Hazard ที่ทำนาย vs แผ่นดินไหวจริง**", "**📊 Chart: predicted Peak Hazard vs actual earthquakes**", "**📊 图表: 预测的峰值 Hazard 与实际地震**"))

    fig7 = go.Figure()

    # แยก matched / not matched
    matched_df  = verify_df[verify_df["EQ จริงไหม"] == "✅ ใช่"]
    no_match_df = verify_df[verify_df["EQ จริงไหม"] == "❌ ไม่"]

    fig7.add_trace(go.Bar(
        x=matched_df["Anomaly Date"], y=matched_df["Peak Hazard"],
        name=tr("✅ มี EQ จริง", "✅ EQ occurred", "✅ 发生地震"), marker_color="#2e8b57", opacity=0.85
    ))
    fig7.add_trace(go.Bar(
        x=no_match_df["Anomaly Date"], y=no_match_df["Peak Hazard"],
        name=tr("❌ ไม่มี EQ", "❌ No EQ", "❌ 未发生地震"), marker_color="#c0392b", opacity=0.6
    ))

    # scatter EQ จริง
    eq_plot7 = eq_near[eq_near["Magnitude"] >= _snap].copy()
    fig7.add_trace(go.Scatter(
        x=eq_plot7["Time (Thailand)"].dt.strftime("%Y-%m-%d"),
        y=[0.01] * len(eq_plot7),
        mode="markers", name=tr(f"EQ จริง M≥{_snap}", f"Actual EQ M≥{_snap}", f"实际地震 M≥{_snap}"),
        marker=dict(color="#f1c40f", size=eq_plot7["Magnitude"]*2,
                    symbol="triangle-up", opacity=0.8)
    ))

    fig7.add_hline(y=0.10, line_dash="dash", line_color="#f0883e",
                   annotation_text="HIGH (0.10)", annotation_font_color="#f0883e")
    fig7.add_hline(y=0.20, line_dash="dash", line_color="#c0392b",
                   annotation_text="VERY HIGH (0.20)", annotation_font_color="#c0392b")

    dark_layout(fig7, tr(f"Peak Hazard ที่ทำนาย vs EQ จริง M≥{_snap} (R≤{radius_km}km)", f"Predicted Peak Hazard vs actual EQ M≥{_snap} (R≤{radius_km}km)", f"预测峰值 Hazard 与实际地震 M≥{_snap} (R≤{radius_km}公里)"), height=360)
    fig7.update_layout(barmode="overlay", xaxis_title=tr("วันที่ Anomaly", "Anomaly Date", "异常日期"), yaxis_title="Peak Hazard Rate")
    st.plotly_chart(fig7, use_container_width=True)

    # ── Summary stats ──────────────────────────────────────────────────────────
    n_total   = len(verify_df)
    n_hit     = len(matched_df)
    n_miss    = len(no_match_df)
    hit_rate  = n_hit / n_total * 100 if n_total > 0 else 0

    sc1, sc2, sc3, sc4 = st.columns(4)
    sc1.metric(tr("📊 Anomaly ทั้งหมด", "📊 Total anomalies", "📊 异常总数"), f"{n_total:,}")
    sc2.metric(tr("✅ ทำนายถูก (มี EQ)", "✅ Correct (EQ occurred)", "✅ 正确（发生地震）"), f"{n_hit:,}", f"{hit_rate:.1f}%")
    sc3.metric(tr("❌ ทำนายผิด (ไม่มี EQ)", "❌ Wrong (no EQ)", "❌ 错误（未发生地震）"), f"{n_miss:,}", f"{100-hit_rate:.1f}%")
    sc4.metric("🎯 Accuracy", f"{hit_rate:.1f}%")

    # ── ตาราง ──────────────────────────────────────────────────────────────────
    st.markdown(tr("**📋 ตาราง: รายละเอียด Anomaly vs EQ จริง**", "**📋 Table: anomaly details vs actual EQ**", "**📋 表格: 异常详情与实际地震**"))

    # Color code Risk Level
    # ── เทียบกับการเดาสุ่ม (Baseline) ─────────────────────────────────────────
    st.markdown(f'<div class="section-header">{tr("⚖️ เทียบกับการเดาสุ่ม (Baseline)", "⚖️ Comparison with random guessing (Baseline)", "⚖️ 与随机猜测对比 (Baseline)")}</div>', unsafe_allow_html=True)
    st.caption(tr("ถ้าแผ่นดินไหวเกิดบ่อยอยู่แล้ว ต่อให้ไม่ดูเรดอนก็มีโอกาสเกิดสูง จึงต้องเทียบว่าหลังพบ Anomaly โอกาสเกิดสูงกว่าวันสุ่มจริงหรือไม่", "If earthquakes are already frequent, the chance is high even without radon, so we check whether it is really higher after an anomaly than on random days", "如果地震本来就很频繁，即使不看氡，发生的概率也很高，因此要检验异常之后的发生概率是否真的高于随机日"))
    _eq_t = np.sort(eq_near.loc[eq_near["Magnitude"] >= mag_threshold, "Time (Thailand)"].values.astype("datetime64[ns]"))
    _t0 = radon.index.min()
    _t1 = radon.index.max() - pd.Timedelta(days=days_ahead)
    _vd = verify_df.copy()
    _vd["_t"] = pd.to_datetime(_vd["Anomaly Date"])
    _vd = _vd[_vd["_t"] <= _t1]          # เฉพาะ Anomaly ที่ครบหน้าต่างเวลาแล้ว
    if len(_vd) >= 5 and _t1 > _t0:
        _rng = np.random.default_rng(42)
        _span = (_t1 - _t0).total_seconds()
        _rand = (_t0 + pd.to_timedelta(_rng.uniform(0, _span, 5000), unit="s")).values.astype("datetime64[ns]")
        _w = np.timedelta64(int(days_ahead * 86400), "s")
        _lo = np.searchsorted(_eq_t, _rand, side="right")
        _hi = np.searchsorted(_eq_t, _rand + _w, side="right")
        p_base = float(((_hi - _lo) > 0).mean())

        _y = (_vd["EQ จริงไหม"] == "✅ ใช่").astype(int).values
        n_c, h_c = len(_y), int(_y.sum())
        p_anom = h_c / n_c
        lift = p_anom / p_base if p_base > 0 else float("nan")
        from scipy.stats import binomtest
        p_val = 1.0 if p_base >= 1 else float(binomtest(h_c, n_c, min(max(p_base, 1e-9), 1 - 1e-9), alternative="greater").pvalue)

        p_mod = float(1 - np.prod(1 - haz_df["hazard"].fillna(0).clip(0, 1)))
        brier_mod = float(np.mean((p_mod - _y) ** 2))
        brier_base = float(np.mean((p_base - _y) ** 2))

        b1, b2, b3, b4 = st.columns(4)
        b1.metric(tr("เกิด EQ หลังพบ Anomaly", "EQ after an anomaly", "异常之后发生地震"), f"{p_anom*100:.1f}%", tr(f"{h_c}/{n_c} ครั้ง", f"{h_c}/{n_c} times", f"{h_c}/{n_c} 次"))
        b2.metric(tr("เกิด EQ ในวันสุ่ม", "EQ on random days", "随机日发生地震"), f"{p_base*100:.1f}%", tr(f"M≥{mag_threshold} ใน {days_ahead} วัน", f"M≥{mag_threshold} within {days_ahead} days", f"{days_ahead} 天内 M≥{mag_threshold}"))
        b3.metric(tr("Lift (เทียบวันสุ่ม)", "Lift (vs random days)", "Lift（相对随机日）"), f"{lift:.2f}×" if lift == lift else "-", tr("1.0× = ไม่ต่างจากสุ่ม", "1.0× = same as random", "1.0× = 与随机相同"))
        b4.metric(tr("p-value (ทางเดียว)", "p-value (one-sided)", "p 值（单侧）"), f"{p_val:.3f}", tr("< 0.05 = ต่างจากสุ่ม", "< 0.05 = differs from random", "< 0.05 = 与随机不同"))
        st.caption(tr(f"Brier score — โมเดล: {brier_mod:.3f} | เดาด้วยอัตราสุ่ม: {brier_base:.3f} (ยิ่งต่ำยิ่งดี; โมเดลต้องต่ำกว่าจึงถือว่าดีกว่าเดา)", f"Brier score — model: {brier_mod:.3f} | random-rate guess: {brier_base:.3f} (lower is better; the model must be lower to beat guessing)", f"Brier 分数 — 模型: {brier_mod:.3f} | 随机率猜测: {brier_base:.3f}（越低越好；模型必须更低才算优于猜测）"))
        if lift == lift and lift >= 1.2 and p_val < 0.05:
            st.success(tr("หลังพบ Anomaly มีโอกาสเกิดแผ่นดินไหวสูงกว่าวันสุ่มอย่างมีนัยสำคัญในชุดข้อมูลนี้ — แต่ยังต้องยืนยันด้วยข้อมูลช่วงใหม่และสถานีอื่นก่อนสรุป", "After an anomaly the chance of an earthquake is significantly higher than on random days in this dataset — but this must be confirmed with newer data and other stations before concluding.", "在该数据集中，异常之后发生地震的概率显著高于随机日 —— 但在得出结论之前，仍需用更新的数据和其他站点加以验证。"))
        else:
            st.warning(tr("ยังสรุปไม่ได้ว่าเรดอนช่วยทำนายได้ดีกว่าการเดาสุ่ม — ผลหลัง Anomaly ใกล้เคียงหรือไม่ต่างจากวันสุ่มอย่างมีนัยสำคัญ", "Cannot yet conclude that radon predicts better than random guessing — results after anomalies are close to, or not significantly different from, random days.", "尚不能断定氡的预测优于随机猜测 —— 异常之后的结果与随机日接近，或没有显著差异。"))
        st.caption(tr("หมายเหตุ: ประเมินจากข้อมูลชุดเดียวกับที่ใช้สร้างโมเดล (in-sample) และ Anomaly ที่เกิดติดกันไม่เป็นอิสระต่อกัน "
                   "ค่า p จึงอาจดูดีเกินจริง ควรใช้เป็นตัวบ่งชี้เบื้องต้น",
                   "Note: evaluated on the same data used to build the model (in-sample), and consecutive anomalies are not independent, "
                   "so the p-value may look better than it really is — treat it as a preliminary indicator.", "注: 评估使用的是构建模型的同一份数据（样本内），且连续出现的异常并不独立，因此 p 值可能看起来比实际更好 —— 请仅作为初步参考。"))
    else:
        st.info(tr("ข้อมูล Anomaly ที่ครบหน้าต่างเวลายังน้อยเกินไปสำหรับเทียบกับ baseline (ต้องมีอย่างน้อย 5 ครั้ง)", "Too few anomalies with a complete time window to compare with the baseline (at least 5 needed)", "具有完整时间窗口的异常过少，无法与基线比较（至少需要 5 次）"))

    def color_risk(val):
        colors = {"LOW":"#2e8b57","MODERATE":"#c8860a","HIGH":"#c05000","VERY HIGH":"#c0392b"}
        c = colors.get(val, "#1f2328")
        return f"color: {c}; font-weight: bold"

    def color_match(val):
        if "✅" in str(val): return "color: #2e8b57; font-weight: bold"
        return "color: #c0392b; font-weight: bold"

    _yes, _no = tr("✅ ใช่", "✅ Yes", "✅ 是"), tr("❌ ไม่", "❌ No", "❌ 否")
    _cn = {"Anomaly Date": tr("วันที่ Anomaly", "Anomaly Date", "异常日期"), "Risk Level": tr("ระดับความเสี่ยง", "Risk Level", "风险等级"),
           "EQ จริงไหม": tr("มี EQ จริงไหม", "EQ occurred?", "是否发生地震?"), "EQ แรก": tr("EQ แรก", "First EQ", "首次地震"),
           "Δt (วัน)": tr("Δt (วัน)", "Δt (days)", "Δt（天）"), "Region": tr("พื้นที่", "Region", "区域"), "จำนวน EQ": tr("จำนวน EQ", "EQ count", "地震次数")}
    show_df = verify_df.rename(columns=_cn)
    show_df[_cn["EQ จริงไหม"]] = show_df[_cn["EQ จริงไหม"]].map({"✅ ใช่": _yes, "❌ ไม่": _no})

    styler = show_df.style
    _m1 = styler.map if hasattr(styler, "map") else styler.applymap
    styled = _m1(color_risk, subset=[_cn["Risk Level"]])
    _m2 = styled.map if hasattr(styled, "map") else styled.applymap
    styled = _m2(color_match, subset=[_cn["EQ จริงไหม"]])
    styled = styled.format({"Peak Hazard": "{:.4f}", "Radon (pCi/L)": "{:.2f}"}).set_properties(
        **{"background-color": "#ffffff", "color": "#1f2328", "border": "1px solid #d0d7de"})

    st.dataframe(styled, use_container_width=True, height=400)

    # Download
    st.download_button(
        tr("⬇️ ดาวน์โหลดตารางตรวจสอบ (CSV)", "⬇️ Download Verification Table CSV", "⬇️ 下载验证表 (CSV)"),
        show_df.to_csv(index=False),
        "risk_verification.csv", "text/csv"
    )


with safe_tab(tab_opt, "Grid Search"):
    # ═══════════════════════════════════════════════════════════════════════════
    # SECTION 8 — Parameter Optimization (Grid Search)
    # ═══════════════════════════════════════════════════════════════════════════
    st.markdown(f'<div class="section-header">{tr("🎯 หาค่าพารามิเตอร์ที่ดีที่สุด (Grid Search)", "🎯 Best-parameter search (Grid Search)", "🎯 最优参数搜索 (Grid Search)")}</div>', unsafe_allow_html=True)
    st.caption(tr("ลองทุกชุดค่า Magnitude / รัศมี / ช่วงเวลา แล้วหาชุดที่ Accuracy สูงสุด", "Tries every Magnitude / radius / window combination and finds the one with the highest accuracy", "尝试所有震级 / 半径 / 窗口的组合，找出准确率最高的一组"))

    st.markdown(f"""
    <div style="background:#ffffff;border:1px solid #d0d7de;border-radius:10px;padding:12px 16px;margin-bottom:12px;font-size:0.82rem;color:#1f2328;">
      {tr("<b>🔬 หลักการ:</b> Grid Search ลองทุก combination ของ Magnitude / Radius / Window แล้วหาว่า combination ไหนให้ <b>Accuracy สูงสุด</b> สำหรับข้อมูลของสถานีนี้<br>อ้างอิง", "<b>🔬 Principle:</b> Grid Search tries every combination of Magnitude / Radius / Window and finds the one giving the <b>highest accuracy</b> for this station's data.<br>Reference", "<b>🔬 原理:</b> Grid Search 尝试所有震级 / 半径 / 窗口的组合，找出对本站数据<b>准确率最高</b>的组合。<br>参考文献")}: Sensitivity Analysis in Radon Precursor Studies (Cicerone et al., 2009)
    </div>
    """, unsafe_allow_html=True)

    # ── Parameter Grid ────────────────────────────────────────────────────────
    g1, g2, g3 = st.columns(3)
    with g1:
        grid_mags = st.multiselect(
            tr("⚡ ตัวเลือก Magnitude", "⚡ Magnitude options", "⚡ 震级选项"),
            options=[1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0],
            default=[1.5, 2.0, 2.5, 3.0, 4.0]
        )
    with g2:
        grid_radii = st.multiselect(
            tr("📡 ตัวเลือกรัศมี (กม.)", "📡 Radius options (km)", "📡 半径选项（公里）"),
            options=[100, 200, 300, 500, 700, 1000],
            default=[200, 300, 500, 700, 1000]
        )
    with g3:
        grid_windows = st.multiselect(
            tr("📆 ตัวเลือกช่วงเวลา (วัน)", "📆 Window options (days)", "📆 窗口选项（天）"),
            options=[7, 14, 21, 30, 45, 60],
            default=[7, 14, 21, 30]
        )

    total_combinations = len(grid_mags) * len(grid_radii) * len(grid_windows)
    st.markdown(tr(f"**จำนวน combination ทั้งหมด: {total_combinations} แบบ**", f"**Total combinations: {total_combinations}**", f"**组合总数: {total_combinations}**"))

    run_grid = st.button(tr("🚀 รัน Grid Search", "🚀 Run Grid Search", "🚀 运行 Grid Search"), type="primary", disabled=total_combinations == 0)

    if run_grid and total_combinations > 0:
        progress = st.progress(0, text=tr("กำลังคำนวณ...", "Calculating...", "计算中..."))
        grid_results = []
        total = total_combinations
        done = 0

        # sample anomaly สำหรับ grid search (ใช้ 200 ล่าสุดเพื่อความเร็ว)
        grid_anom = radon_anom.iloc[-200:] if len(radon_anom) > 200 else radon_anom

        for mag in grid_mags:
            for rad in grid_radii:
                for win in grid_windows:
                    # กรอง EQ ตาม radius นี้
                    eq_grid = eq_sel[eq_sel["distance_km"] <= rad].copy()

                    n_hit = 0
                    n_total_g = 0
                    for at in grid_anom.index:
                        t_end = at + pd.Timedelta(days=win)
                        eq_match = eq_grid[
                            (eq_grid["Time (Thailand)"] > at) &
                            (eq_grid["Time (Thailand)"] <= t_end) &
                            (eq_grid["Magnitude"] >= mag)
                        ]
                        n_total_g += 1
                        if len(eq_match) > 0:
                            n_hit += 1

                    acc = n_hit / n_total_g * 100 if n_total_g > 0 else 0
                    sens = n_hit / max(1, len(eq_grid[eq_grid["Magnitude"] >= mag])) * 100

                    grid_results.append({
                        "Magnitude": mag,
                        "Radius (km)": rad,
                        "Window (days)": win,
                        "Hit": n_hit,
                        "Total": n_total_g,
                        "Accuracy (%)": round(acc, 1),
                        "Sensitivity (%)": round(min(sens, 100), 1),
                    })

                    done += 1
                    progress.progress(done / total, text=tr(f"คำนวณ {done}/{total} combinations...", f"Calculating {done}/{total} combinations...", f"正在计算 {done}/{total} 个组合..."))

        progress.empty()
        grid_df = pd.DataFrame(grid_results).sort_values("Accuracy (%)", ascending=False).reset_index(drop=True)

        # ── Best Parameters ────────────────────────────────────────────────────
        best = grid_df.iloc[0]
        st.markdown(f"""
        <div style="background:#ffffff;border:2px solid #0969da;border-radius:12px;
                    padding:16px 24px;margin:12px 0;text-align:center;">
          <div style="font-size:1rem;font-weight:700;color:#0969da;margin-bottom:8px;">
            🏆 Best Parameters
          </div>
          <div style="font-size:0.9rem;color:#1f2328;">
            Magnitude ≥ <b style="color:#c05000;">{best['Magnitude']}</b> &nbsp;|&nbsp;
            Radius <b style="color:#c05000;">{best['Radius (km)']:.0f} km</b> &nbsp;|&nbsp;
            {tr("Window", "Window", "窗口")} <b style="color:#c05000;">{best['Window (days)']:.0f} {tr("วัน", "days", "天")}</b>
          </div>
          <div style="font-size:1.3rem;font-weight:700;color:#2e8b57;margin-top:8px;">
            Accuracy: {best['Accuracy (%)']:.1f}%
          </div>
          <div style="font-size:0.75rem;color:#57606a;margin-top:4px;">
            {tr(f"จาก {int(best['Hit'])} anomaly ที่ตรงกับ EQ จริง / {int(best['Total'])} anomaly ทั้งหมด", f"{int(best['Hit'])} anomalies matched a real EQ / {int(best['Total'])} anomalies in total", f"{int(best['Hit'])} 个异常对应真实地震 / 共 {int(best['Total'])} 个异常")}
          </div>
        </div>
        """, unsafe_allow_html=True)

        # ── Heatmap: Accuracy vs Mag x Radius (window ที่ดีที่สุด) ──────────────
        best_win = int(best["Window (days)"])
        heatmap_df = grid_df[grid_df["Window (days)"] == best_win].pivot_table(
            index="Magnitude", columns="Radius (km)", values="Accuracy (%)"
        )

        fig8a = go.Figure(go.Heatmap(
            z=heatmap_df.values,
            x=[f"{int(c)} km" for c in heatmap_df.columns],
            y=[f"M≥{r}" for r in heatmap_df.index],
            colorscale=[[0,"#ffffff"],[0.5,"#f0883e"],[1,"#2e8b57"]],
            text=heatmap_df.values.round(1),
            texttemplate="%{text}%",
            showscale=True,
            colorbar=dict(title="Accuracy %")
        ))
        dark_layout(fig8a, tr(f"Heatmap: Accuracy (%) — Window={best_win} วัน", f"Heatmap: Accuracy (%) — Window={best_win} days", f"热力图: 准确率 (%) — 窗口={best_win} 天"), height=350)
        fig8a.update_layout(
            paper_bgcolor="#ffffff",
            plot_bgcolor="#ffffff",
            xaxis_title=tr("รัศมี (กม.)", "Radius (km)", "半径（公里）"),
            yaxis_title=tr("เกณฑ์ Magnitude", "Magnitude Threshold", "震级阈值")
        )
        st.plotly_chart(fig8a, use_container_width=True)

        # ── Line chart: Accuracy vs Window (best mag + radius) ───────────────────
        best_mag = best["Magnitude"]
        best_rad = best["Radius (km)"]
        line_df = grid_df[
            (grid_df["Magnitude"] == best_mag) &
            (grid_df["Radius (km)"] == best_rad)
        ].sort_values("Window (days)")

        fig8b = go.Figure()
        fig8b.add_trace(go.Scatter(
            x=line_df["Window (days)"], y=line_df["Accuracy (%)"],
            mode="lines+markers+text",
            text=line_df["Accuracy (%)"].apply(lambda x: f"{x:.1f}%"),
            textposition="top center",
            line=dict(color="#0969da", width=2),
            marker=dict(size=10, color="#0969da")
        ))
        dark_layout(fig8b, tr(f"Accuracy เทียบกับช่วงเวลา (M≥{best_mag}, R={best_rad:.0f}km)", f"Accuracy vs Window Time (M≥{best_mag}, R={best_rad:.0f}km)", f"准确率与窗口时间 (M≥{best_mag}, R={best_rad:.0f}公里)"), height=300)
        fig8b.update_layout(
            paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
            xaxis_title=tr("ช่วงเวลา (วัน)", "Window (days)", "窗口（天）"), yaxis_title="Accuracy (%)"
        )
        st.plotly_chart(fig8b, use_container_width=True)

        # ── Top 10 Table ──────────────────────────────────────────────────────────
        st.markdown(tr("**📋 10 ชุดค่าที่ดีที่สุด**", "**📋 Top 10 Best Combinations**", "**📋 前 10 个最佳组合**"))
        st.dataframe(
            grid_df.head(10).style.background_gradient(
                subset=["Accuracy (%)"], cmap="RdYlGn"
            ).format({"Accuracy (%)": "{:.1f}%", "Sensitivity (%)": "{:.1f}%"}),
            use_container_width=True, height=380
        )

        # Download
        st.download_button(
            tr("⬇️ ดาวน์โหลดผล Grid Search (CSV)", "⬇️ Download Grid Search Results CSV", "⬇️ 下载 Grid Search 结果 (CSV)"),
            grid_df.to_csv(index=False),
            "grid_search_results.csv", "text/csv"
        )


# ─── Visit Counter (session + cumulative via file) ───────────────────────────
import os, json

COUNTER_FILE = "/tmp/visitor_count.json"

def load_total_visits():
    try:
        if os.path.exists(COUNTER_FILE):
            with open(COUNTER_FILE, "r") as f:
                return json.load(f).get("total", 0)
    except:
        pass
    return 0

def save_total_visits(n):
    try:
        with open(COUNTER_FILE, "w") as f:
            json.dump({"total": n}, f)
    except:
        pass

# นับ session ปัจจุบัน
if "visit_count" not in st.session_state:
    st.session_state.visit_count = 0
if "counted" not in st.session_state:
    st.session_state.visit_count += 1
    st.session_state.counted = True
    # บวกยอดสะสม
    _total = load_total_visits() + 1
    save_total_visits(_total)
    st.session_state.total_visits = _total
elif "total_visits" not in st.session_state:
    st.session_state.total_visits = load_total_visits()

# ─── Footer ──────────────────────────────────────────────────────────────────
st.markdown("---")
fcol1, fcol2, fcol3 = st.columns(3)
with fcol1:
    csv_radon = radon_anom.reset_index()
    csv_radon.columns = ["Timestamp","pCi/L"]
    st.download_button(tr("⬇️ ดาวน์โหลด Anomaly (CSV)", "⬇️ Download Anomalies CSV", "⬇️ 下载异常 (CSV)"),
                       csv_radon.to_csv(index=False),
                       "radon_anomalies.csv", "text/csv")
with fcol2:
    st.download_button(tr("⬇️ ดาวน์โหลดพยากรณ์ (CSV)", "⬇️ Download Forecast CSV", "⬇️ 下载预测 (CSV)"),
                       haz_df.to_csv(index=False),
                       "hazard_forecast.csv", "text/csv")
with fcol3:
    st.markdown(f"<div style='color:#57606a;font-size:0.75rem;padding-top:8px;'>"
                + tr(f"ข้อมูล: {start_date.date()} → {end_date.date()}<br>Anomaly: {len(radon_anom)} | แผ่นดินไหวใกล้สถานี: {len(eq_near)}</div>",
                     f"Data: {start_date.date()} → {end_date.date()}<br>Anomalies: {len(radon_anom)} | EQ nearby: {len(eq_near)}</div>", f"数据: {start_date.date()} → {end_date.date()}<br>异常: {len(radon_anom)} | 附近地震: {len(eq_near)}</div>"),
                unsafe_allow_html=True)

# ─── Copyright Bar (ล่างสุด) ─────────────────────────────────────────────────
st.markdown(f"""
<div style="background:#f6f8fa;border:1px solid #d0d7de;border-radius:10px;
            padding:16px 24px;margin-top:20px;
            display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;">
  <div style="font-size:0.85rem;color:#1f2328;min-width:200px;">
    👁️ <b>{tr("ผู้เข้าชม session นี้", "Visitors this session", "本次会话访客")}:</b>
    <span style="color:#0969da;font-size:1.2rem;font-weight:700;margin-left:4px;">
      {st.session_state.visit_count:,}
    </span> {tr("ครั้ง", "times", "次")}<br>
    <span style="font-size:0.75rem;color:#57606a;">
      🌐 {tr("ผู้เข้าชมสะสม", "Total visitors", "累计访客")}:
      <b style="color:#0969da;">{st.session_state.total_visits:,}</b> {tr("ครั้ง", "times", "次")}
    </span>
  </div>
  <div style="font-size:0.82rem;color:#57606a;text-align:center;flex:1;">
    🔬 <b style="color:#1f2328;font-size:0.9rem;">iRES-MCM Radon & Earthquake Hazard Dashboard</b><br>
    {tr("สถานีตรวจวัดเรดอน มหาวิทยาลัยเทคโนโลยีราชมงคลอีสาน (RMUTI)", "Radon monitoring station, Rajamangala University of Technology Isan (RMUTI)", "氡监测站，拉加曼加拉伊森理工大学 (RMUTI)")}<br>
    <span style="font-size:0.72rem;">Chiang Mai Station | Lat: 18.795°N, Lon: 98.953°E</span><br>
    <span style="font-size:0.7rem;color:#0969da;">{tr("⚠️ ต้นแบบเชิงวิจัย ไม่ใช่ระบบเตือนภัย", "⚠️ Research prototype, not an early-warning system", "⚠️ 研究原型，非预警系统")}</span>
  </div>
  <div style="font-size:0.75rem;color:#57606a;text-align:right;min-width:200px;">
    📅 {tr("เริ่มพัฒนา", "Development started", "开发开始")}: <b>{tr("มกราคม 2568", "January 2025", "2025 年 1 月")}</b><br>
    🔄 {tr("อัปเดตล่าสุด", "Last updated", "最近更新")}: <b>{datetime.now().strftime('%d/%m/%Y %H:%M')}</b><br>
    {tr("© 2568 สงวนลิขสิทธิ์ ห้ามคัดลอกโดยไม่ได้รับอนุญาต", "© 2025 All rights reserved. Do not copy without permission.", "© 2025 版权所有，未经许可请勿复制。")}
  </div>
</div>
""", unsafe_allow_html=True)


# ─── Real-time auto-refresh ───────────────────────────────────────────────────
if realtime:
    time.sleep(refresh_sec)
    st.rerun()
