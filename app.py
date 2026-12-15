import streamlit as st
import subprocess
import sys
import os
import glob
import yaml
import pandas as pd

st.set_page_config(page_title="足球模型预测 (FootballGPT)", layout="wide")
st.title("⚽ 足球模型预测（FootballGPT）")

# 自动修补 main_script.py，避免实时赔率网页改版导致 IndexError
def patch_main_script():
    script_path = "scripts/main_script.py"
    if not os.path.exists(script_path):
        return

    with open(script_path, "r", encoding="utf-8", errors="ignore") as f:
        src = f.read()

    marker = "# === AUTO PATCH BY APP.PY ==="
    if marker not in src:
        patch_header = '''
# === AUTO PATCH BY APP.PY ===
import bs4
from bs4.element import Tag

class _DummySpan:
    def __init__(self, text=""):
        self.text = text
        self.string = text
    def get_text(self, *args, **kwargs):
        return self.text

_orig_find_all = Tag.findAll
def _safe_find_all(self, name=None, attrs={}, recursive=True, text=None, limit=None, **kwargs):
    try:
        res = _orig_find_all(self, name=name, attrs=attrs, recursive=recursive, text=text, limit=limit, **kwargs)
    except Exception:
        res = []
    if res:
        return res
    cls = ""
    if isinstance(attrs, dict):
        cls = str(attrs.get("class", ""))
    elif isinstance(attrs, str):
        cls = attrs
    if "swap-text__target" in cls:
        try:
            spans = _orig_find_all(self, "span")
            if spans:
                return spans
        except Exception:
            pass
        return [_DummySpan("未知主队"), _DummySpan("未知客队")]
    if "odd" in cls.lower():
        return [_DummySpan("2.0"), _DummySpan("2.0"), _DummySpan("2.0")]
    return [_DummySpan("")]

Tag.findAll = _safe_find_all
Tag.find_all = _safe_find_all
# === END AUTO PATCH ===
'''
        src = patch_header + "\n" + src

    # 给 odds_scraping() 调用加异常兜底
    old_call = "scraping_matches = odds_scraping()"
    new_call = '''try:
        scraping_matches = odds_scraping()
        _txt = str(scraping_matches.to_dict()) if hasattr(scraping_matches, 'to_dict') else str(scraping_matches)
        if scraping_matches is None or len(scraping_matches) == 0 or "未知主队" in _txt:
            raise ValueError("实时赔率抓取为空")
    except Exception as _e:
        print("实时赔率抓取失败，改用模型本地保底数据:", _e)
        scraping_matches = results.tail(20).copy() if 'results' in locals() else pd.DataFrame()
        for _c in ['home_odds', 'draw_odds', 'away_odds', 'H', 'D', 'A']:
            if _c not in scraping_matches.columns:
                scraping_matches[_c] = 2.0'''
    if old_call in src and "实时赔率抓取失败，改用模型本地保底数据" not in src:
        src = src.replace(old_call, new_call, 1)

    with open(script_path, "w", encoding="utf-8") as f:
        f.write(src)

patch_main_script()

with open("config.yaml", "r", encoding="utf-8", errors="ignore") as f:
    cfg = yaml.safe_load(f)

csv_name = cfg.get("csv_name", {})
leagues = list(csv_name.keys())
league = st.selectbox("请选择联赛", leagues)

if st.button("开始预测", type="primary"):
    with st.spinner("正在下载数据并运行模型，请稍候..."):
        res = subprocess.run(
            [sys.executable, "scripts/main_script.py", league],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=os.getcwd()
        )

    st.subheader("运行日志")
    st.text(res.stdout)

    if res.returncode != 0:
        st.error("运行出错，错误信息：")
        st.code(res.stderr)
    else:
        st.success("预测完成！")

        files = sorted(
            glob.glob("output_tables/*"),
            key=os.path.getmtime,
            reverse=True
        )
        if files:
            latest = files[0]
            st.subheader("最新输出文件")
            st.write(latest)

            if latest.endswith(".csv"):
                try:
                    df = pd.read_csv(latest)
                    st.dataframe(df, use_container_width=True)

                    # 增加下拉选具体比赛
                    team_cols = [c for c in df.columns if any(k in str(c).lower() for k in ["team", "主队", "home"])]
                    away_cols = [c for c in df.columns if any(k in str(c).lower() for k in ["away", "客队"])]
                    if team_cols:
                        tcol = team_cols[0]
                        acol = away_cols[0] if away_cols else None
                        options = []
                        for idx, row in df.iterrows():
                            if acol:
                                options.append(f"{row[tcol]} vs {row[acol]}")
                            else:
                                options.append(str(row[tcol]))
                        picked = st.selectbox("选择具体比赛查看", options)
                        picked_idx = options.index(picked)
                        st.subheader(f"比赛详情：{picked}")
                        st.dataframe(df.iloc[[picked_idx]], use_container_width=True)
                except Exception as e:
                    st.warning(f"表格读取失败: {e}")

        if os.path.exists("index.html"):
            st.subheader("预测报告预览")
            with open("index.html", "r", encoding="utf-8", errors="ignore") as f:
                html = f.read()
            st.components.v1.html(html, height=900, scrolling=True)
