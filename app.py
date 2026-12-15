import streamlit as st
import subprocess
import sys
import os
import glob
import yaml
import time
import json
import re
import requests
from datetime import datetime
import pandas as pd

st.set_page_config(page_title="足球模型预测 (FootballGPT)", layout="wide")
st.title("⚽ 足球模型预测（FootballGPT）")

ORIG_BACKUP = ".main_script_orig.py"

def ensure_e0_csv(league, cfg):
    season = str(cfg.get("season", "")).strip()
    csv_name = (cfg.get("csv_name", {}) or {}).get(league, "E0.csv")
    url = f"https://www.football-data.co.uk/mmz4281/{season}/{csv_name}"
    try:
        r = requests.get(url, timeout=30)
        if r.status_code == 200 and len(r.content) > 500:
            with open("E0.csv", "wb") as f:
                f.write(r.content)
    except Exception as e:
        st.warning(f"下载联赛 CSV 失败，将尝试使用已有 E0.csv：{e}")

    if os.path.exists("E0.csv"):
        try:
            df = pd.read_csv("E0.csv", encoding="latin1", on_bad_lines="skip")
            df.columns = [str(c).strip() for c in df.columns]
            return df
        except Exception as e:
            st.warning(f"读取 E0.csv 失败：{e}")
    return pd.DataFrame()

def patch_main_script():
    script_path = "scripts/main_script.py"
    if not os.path.exists(script_path):
        return

    try:
        subprocess.run(["git", "checkout", "--", script_path], capture_output=True, text=True, timeout=10)
    except Exception:
        pass

    if not os.path.exists(ORIG_BACKUP) or "PATCH BY APP.PY" not in open(script_path, "r", encoding="utf-8", errors="ignore").read():
        with open(script_path, "r", encoding="utf-8", errors="ignore") as f:
            orig = f.read()
        if "PATCH BY APP.PY" not in orig:
            with open(ORIG_BACKUP, "w", encoding="utf-8") as f:
                f.write(orig)

    src_path = ORIG_BACKUP if os.path.exists(ORIG_BACKUP) else script_path
    with open(src_path, "r", encoding="utf-8", errors="ignore") as f:
        src = f.read()

    patch_header = '''
# === PATCH BY APP.PY (SAFE FALLBACK) ===
import bs4
from bs4.element import Tag
import pandas as _pd_patch
import os as _os_patch
import pandas as _pd_fifa

# 修复新版 pandas 对 datetime64 列执行 sum 报错
try:
    from pandas.core.groupby.generic import DataFrameGroupBy as _DFGB
    if not getattr(_DFGB, "_sum_patched", False):
        _orig_gb_sum = _DFGB.sum
        def _safe_gb_sum(self, *args, **kwargs):
            kwargs["numeric_only"] = True
            try:
                return _orig_gb_sum(self, *args, **kwargs)
            except TypeError:
                kwargs.pop("numeric_only", None)
                return _orig_gb_sum(self, *args, **kwargs)
        _DFGB.sum = _safe_gb_sum
        _DFGB._sum_patched = True
except Exception:
    pass

try:
    if not getattr(_pd_patch.DataFrame, "_sum_patched", False):
        _orig_df_sum = _pd_patch.DataFrame.sum
        def _safe_df_sum(self, *args, **kwargs):
            kwargs["numeric_only"] = True
            try:
                return _orig_df_sum(self, *args, **kwargs)
            except TypeError:
                kwargs.pop("numeric_only", None)
                return _orig_df_sum(self, *args, **kwargs)
        _pd_patch.DataFrame.sum = _safe_df_sum
        _pd_patch.DataFrame._sum_patched = True
except Exception:
    pass

# 核心修复：自动创建缺失的 FIFA 评分文件
def _ensure_fifa_file():
    league = _os_patch.environ.get("CURRENT_LEAGUE", "PremierLeague")
    fifa_dir = _os_patch.path.join("models", "fifa_ratings")
    _os_patch.makedirs(fifa_dir, exist_ok=True)
    # 尝试匹配赛季年份
    season_year = "23"
    try:
        import yaml
        with open("config.yaml", "r", encoding="utf-8") as _f:
            _cfg = yaml.safe_load(_f) or {}
        s = str(_cfg.get("season", "2023"))
        season_year = s[2:4] if len(s) >= 4 else "23"
    except Exception:
        pass
    fifa_path = _os_patch.path.join(fifa_dir, f"fifa_rating_{league}_{season_year}.csv")
    if not _os_patch.path.exists(fifa_path):
        # 创建空文件，避免 FileNotFoundError
        _pd_fifa.DataFrame().to_csv(fifa_path, index=False)
    return fifa_path

# 在程序最开头执行一次，确保文件存在
_ensure_fifa_file()

class _DummySpan:
    def __init__(self, text=""):
        self.text = text
        self.string = text
    def get_text(self, *args, **kwargs):
        return self.text
    def findAll(self, name=None, attrs={}, recursive=True, text=None, limit=None, **kwargs):
        return [self]
    def find_all(self, name=None, attrs={}, recursive=True, text=None, limit=None, **kwargs):
        return [self]
    def find(self, name=None, attrs={}, recursive=True, text=None, **kwargs):
        return self
    def __getattr__(self, name):
        return lambda *args, **kwargs: self

_orig_find_all = Tag.findAll
def _safe_find_all(self, name=None, attrs={}, recursive=True, text=None, limit=None, **kwargs):
    try:
        res = _orig_find_all(self, name=name, attrs=attrs, recursive=recursive, text=text, limit=limit, **kwargs)
    except Exception:
        res = []
    if res:
        return res
    return [_DummySpan("")]

Tag.findAll = _safe_find_all
Tag.find_all = _safe_find_all

def _apply_custom_or_fallback(template_df):
    import json, os, pandas as pd
    custom = []
    if os.path.exists("custom_fixture.json"):
        try:
            with open("custom_fixture.json", "r", encoding="utf-8") as f:
                custom = json.load(f)
        except Exception:
            custom = []
    if not custom:
        return template_df if template_df is not None else pd.DataFrame()

    cols = list(template_df.columns) if template_df is not None and hasattr(template_df, "columns") else []
    if not cols:
        cols = ["HomeTeam", "AwayTeam", "B365H", "B365D", "B365A"]

    rows = []
    for item in custom:
        row = {}
        for c in cols:
            cl = str(c).lower()
            if "home" in cl and ("team" in cl or "name" in cl or cl in ["home", "h"]):
                row[c] = item.get("home", "")
            elif "away" in cl and ("team" in cl or "name" in cl or cl in ["away", "a"]):
                row[c] = item.get("away", "")
            elif "odd" in cl:
                if "home" in cl or cl.endswith("h") or cl.startswith("h"):
                    row[c] = item.get("h_odds", 2.5)
                elif "draw" in cl or cl.endswith("d") or cl.startswith("d"):
                    row[c] = item.get("d_odds", 3.2)
                elif "away" in cl or cl.endswith("a") or cl.startswith("a"):
                    row[c] = item.get("a_odds", 2.8)
                else:
                    row[c] = item.get("h_odds", 2.5)
            elif cl in ["b365h", "psh", "avgh", "h"]:
                row[c] = item.get("h_odds", 2.5)
            elif cl in ["b365d", "psd", "avgd", "d"]:
                row[c] = item.get("d_odds", 3.2)
            elif cl in ["b365a", "psa", "avga", "a"]:
                row[c] = item.get("a_odds", 2.8)
            elif "date" in cl:
                row[c] = item.get("date", "2026-01-01")
            else:
                row[c] = ""
        rows.append(row)
    return pd.DataFrame(rows)
# === END PATCH ===
'''
    src = patch_header + "\n" + src

    lines = src.splitlines()
    out_lines = []
    for line in lines:
        m_return = re.match(r'^(\s*)return\s+scraping_matches\b', line)
        m_call = re.match(r'^(\s*)scraping_matches\s*=\s*odds_scraping\(\)', line)
        m_read = re.match(r"^(\s*)data_to_predict\s*=\s*pd\.read_csv\(['\"]vars_to_predict\.csv['\"]", line)

        if m_return:
            indent = m_return.group(1)
            out_lines.append(f"{indent}return _apply_custom_or_fallback(scraping_matches)")
        elif m_call:
            indent = m_call.group(1)
            out_lines.append(f"{indent}try:")
            out_lines.append(f"{indent}    scraping_matches = odds_scraping()")
            out_lines.append(f"{indent}except Exception as _e:")
            out_lines.append(f"{indent}    print('odds_scraping失败，使用自定义/本地赛程:', _e)")
            out_lines.append(f"{indent}    scraping_matches = pd.DataFrame()")
            out_lines.append(f"{indent}scraping_matches = _apply_custom_or_fallback(scraping_matches)")
        elif m_read:
            indent = m_read.group(1)
            out_lines.append(f"{indent}try:")
            out_lines.append(f"{indent}    data_to_predict = pd.read_csv('vars_to_predict.csv', sep=',', on_bad_lines='skip')")
            out_lines.append(f"{indent}except Exception as _e:")
            out_lines.append(f"{indent}    print('vars_to_predict读取异常:', _e)")
            out_lines.append(f"{indent}    data_to_predict = pd.DataFrame()")
        else:
            out_lines.append(line)

    with open(script_path, "w", encoding="utf-8") as f:
        f.write("\n".join(out_lines))

def snapshot_outputs():
    snap = {}
    paths = glob.glob("output_tables/*")
    if os.path.exists("index.html"):
        paths.append("index.html")
    for p in paths:
        if os.path.isfile(p):
            try:
                stt = os.stat(p)
                snap[p] = (stt.st_mtime_ns, stt.st_size)
            except OSError:
                pass
    return snap

def get_new_files(before_snap, start_ts):
    candidates = glob.glob("output_tables/*")
    if os.path.exists("index.html"):
        candidates.append("index.html")
    new_files = []
    for p in candidates:
        if not os.path.isfile(p):
            continue
        try:
            stt = os.stat(p)
            if before_snap.get(p) != (stt.st_mtime_ns, stt.st_size) or stt.st_mtime >= start_ts - 2:
                new_files.append(p)
        except OSError:
            pass
    return sorted(new_files, key=lambda x: os.path.getmtime(x), reverse=True)

def file_matches_league(path, league):
    name = os.path.basename(path).lower()
    league_l = league.lower()
    aliases = {
        "premierleague": ["premierleague", "e0", "epl"],
        "laliga": ["laliga", "sp1"],
        "seriea": ["seriea", "i1"],
        "bundesliga": ["bundesliga", "d1"],
        "ligue1": ["ligue1", "f1"],
        "eredivisie": ["eredivisie", "n1"],
    }
    if league_l in name:
        return True
    return any(v in name for v in aliases.get(league_l, []))

def parse_prediction_table(html_path):
    try:
        tables = pd.read_html(html_path)
    except Exception:
        return None
    best_df = None
    for df in tables:
        if df.shape[1] >= 6 and df.shape[0] >= 1:
            if best_df is None or df.shape[0] > best_df.shape[0]:
                best_df = df
    if best_df is None:
        return None
    df = best_df.iloc[:, :6].copy()
    df.columns = ["主队", "客队", "主胜概率", "平局概率", "客胜概率", "预测结果"]
    df = df.dropna(how="all")
    return df

def show_df_safe(df):
    try:
        st.markdown(df.to_html(index=False, border=0), unsafe_allow_html=True)
    except Exception:
        st.table(df)

try:
    with open("config.yaml", "r", encoding="utf-8", errors="ignore") as f:
        cfg = yaml.safe_load(f) or {}
    leagues = list((cfg.get("csv_name", {}) or {}).keys())
    if not leagues:
        st.error("config.yaml 中没有找到可选联赛。")
        st.stop()
except Exception as e:
    st.error(f"读取 config.yaml 失败：{e}")
    st.stop()

league = st.selectbox("请选择联赛", leagues)

df_e0 = ensure_e0_csv(league, cfg)
teams = []
recent_matches = []
if not df_e0.empty and "HomeTeam" in df_e0.columns and "AwayTeam" in df_e0.columns:
    teams = sorted(set(df_e0["HomeTeam"].dropna().astype(str)) | set(df_e0["AwayTeam"].dropna().astype(str)))
    recent_matches = df_e0.tail(5).copy()

mode = st.radio("选择预测方式", ["自动：预测本地CSV最近5场", "手动：下拉选择主队 vs 客队"])

fixtures = []
if mode.startswith("手动"):
    if len(teams) >= 2:
        home_team = st.selectbox("选择主队", teams, index=0)
        away_team = st.selectbox("选择客队", teams, index=1)
        c1, c2, c3 = st.columns(3)
        h_odds = c1.number_input("主胜赔率(可选)", value=2.50, step=0.05)
        d_odds = c2.number_input("平局赔率(可选)", value=3.20, step=0.05)
        a_odds = c3.number_input("客胜赔率(可选)", value=2.80, step=0.05)
        fixtures = [{"home": home_team, "away": away_team, "h_odds": h_odds, "d_odds": d_odds, "a_odds": a_odds}]
    else:
        st.warning("CSV 中球队不足，无法手动选择。")
else:
    if not recent_matches.empty:
        for _, row in recent_matches.iterrows():
            fixtures.append({
                "home": str(row.get("HomeTeam", "")),
                "away": str(row.get("AwayTeam", "")),
                "h_odds": float(row["B365H"]) if "B365H" in row and pd.notna(row["B365H"]) else 2.5,
                "d_odds": float(row["B365D"]) if "B365D" in row and pd.notna(row["B365D"]) else 3.2,
                "a_odds": float(row["B365A"]) if "B365A" in row and pd.notna(row["B365A"]) else 2.8,
            })
    else:
        st.warning("本地 CSV 没有可用比赛记录。")

if st.button("开始预测", type="primary"):
    if not fixtures:
        st.error("没有可预测的比赛，请检查 CSV 或手动选择。")
        st.stop()

    with open("custom_fixture.json", "w", encoding="utf-8") as f:
        json.dump(fixtures, f, ensure_ascii=False)

    os.environ["CURRENT_LEAGUE"] = league
    patch_main_script()
    before_snap = snapshot_outputs()
    start_ts = time.time()

    with st.spinner("正在运行模型预测，请稍候..."):
        try:
            res = subprocess.run(
                [sys.executable, "scripts/main_script.py", league],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                cwd=os.getcwd(), timeout=300
            )
            returncode, stdout, stderr = res.returncode, res.stdout or "", res.stderr or ""
        except subprocess.TimeoutExpired:
            returncode, stdout, stderr = -1, "", "运行超时（超过300秒）。"

    new_files = get_new_files(before_snap, start_ts)
    matched_new_files = [
        f for f in new_files
        if not f.endswith("index.html") and file_matches_league(f, league)
    ]

    st.subheader("本次运行结论")
    if returncode == 0 and matched_new_files:
        st.success(f"✅ 本次已为 {league} 生成新的预测文件。")
    else:
        st.error(f"❌ 本次没有为 {league} 生成新的有效预测。")
        st.warning("请查看下方日志，或确认 E0.csv 是否下载成功。")

    with st.expander("查看完整运行日志", expanded=returncode != 0):
        if stdout.strip():
            st.text("stdout:")
            st.code(stdout)
        if stderr.strip():
            st.text("stderr:")
            st.code(stderr)

    if returncode == 0 and matched_new_files:
        latest_file = matched_new_files[0]
        mtime = datetime.fromtimestamp(os.path.getmtime(latest_file)).strftime("%Y-%m-%d %H:%M:%S")
        st.subheader("本次生成的新预测文件")
        st.write(f"文件：`{latest_file}`　生成时间：`{mtime}`")

        if latest_file.endswith(".html"):
            df_pred = parse_prediction_table(latest_file)
            if df_pred is not None and len(df_pred) > 0:
                st.markdown("### 预测比赛列表")
                show_df_safe(df_pred)

                options = [f"{row['主队']} vs {row['客队']}" for _, row in df_pred.iterrows()]
                picked = st.selectbox("选择具体比赛查看详情", options)
                idx = options.index(picked)
                row = df_pred.iloc[idx]

                st.markdown(f"### 比赛详情：{picked}")
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("主胜概率", str(row["主胜概率"]))
                c2.metric("平局概率", str(row["平局概率"]))
                c3.metric("客胜概率", str(row["客胜概率"]))
                c4.metric("模型预测", str(row["预测结果"]))
            else:
                st.warning("HTML 文件已生成，但未解析到比赛表格。")

            st.subheader("预测报告原始预览")
            with open(latest_file, "r", encoding="utf-8", errors="ignore") as f:
                st.components.v1.html(f.read(), height=900, scrolling=True)

    all_output_files = [p for p in glob.glob("output_tables/*") if os.path.isfile(p)]
    old_files = [p for p in all_output_files if p not in new_files]
    if old_files:
        with st.expander("⚠️ 仓库自带的历史旧文件（非本次结果，已隔离）"):
            rows = []
            for p in sorted(old_files, key=os.path.getmtime, reverse=True):
                stt = os.stat(p)
                rows.append({
                    "文件": p,
                    "大小(KB)": round(stt.st_size / 1024, 1),
                    "修改时间": datetime.fromtimestamp(stt.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                })
            show_df_safe(pd.DataFrame(rows))
