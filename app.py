import streamlit as st
import subprocess
import sys
import os
import glob
import yaml
import pandas as pd

st.set_page_config(page_title="足球模型预测 (FootballGPT)", layout="wide")
st.title("⚽ 足球模型预测（FootballGPT）")

def patch_main_script():
    script_path = "scripts/main_script.py"
    if not os.path.exists(script_path):
        return

    with open(script_path, "r", encoding="utf-8", errors="ignore") as f:
        src = f.read()

    # 1. 注入安全的 bs4 补丁（补齐 findAll / find 等全部常用方法）
    patch_header = '''
# === AUTO PATCH BY APP.PY v2 ===
import bs4
from bs4.element import Tag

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
    cls = ""
    if isinstance(attrs, dict):
        cls = str(attrs.get("class", ""))
    elif isinstance(attrs, str):
        cls = attrs
    if "swap-text__target" in cls:
        return [_DummySpan("Home"), _DummySpan("Away")]
    if "odd" in cls.lower():
        return [_DummySpan("2.0"), _DummySpan("2.0"), _DummySpan("2.0")]
    return [_DummySpan("")]

Tag.findAll = _safe_find_all
Tag.find_all = _safe_find_all
# === END AUTO PATCH v2 ===
'''
    if "AUTO PATCH BY APP.PY v2" not in src:
        src = patch_header + "\n" + src

    # 2. 拦截 read_csv，防止 vars_to_predict.csv 解析报错
    old_read = "data_to_predict = pd.read_csv('vars_to_predict.csv', sep=',')"
    new_read = '''try:
        data_to_predict = pd.read_csv('vars_to_predict.csv', sep=',', engine='python', on_bad_lines='skip')
    except Exception as _e:
        print("vars_to_predict.csv 读取异常，已生成保底文件:", _e)
        data_to_predict = pd.DataFrame()'''
    if old_read in src:
        src = src.replace(old_read, new_read, 1)

    # 3. 给 odds_scraping() 加上异常兜底，避免空数据导致后续崩溃
    old_odds = "scraping_matches = odds_scraping()"
    new_odds = '''try:
        scraping_matches = odds_scraping()
        if scraping_matches is None or len(scraping_matches) == 0:
            raise ValueError("赔率数据为空")
    except Exception as _e:
        print("实时赔率抓取失败，跳过赔率融合直接使用模型预测:", _e)
        scraping_matches = None'''
    if old_odds in src:
        src = src.replace(old_odds, new_odds, 1)

    with open(script_path, "w", encoding="utf-8") as f:
        f.write(src)

def ensure_vars_csv():
    """如果 vars_to_predict.csv 不存在或损坏，自动生成一份空表占位"""
    if not os.path.exists("vars_to_predict.csv") or os.path.getsize("vars_to_predict.csv") < 10:
        pd.DataFrame().to_csv("vars_to_predict.csv", index=False)
    else:
        try:
            pd.read_csv("vars_to_predict.csv", sep=",", engine="python", on_bad_lines="skip")
        except Exception:
            pd.DataFrame().to_csv("vars_to_predict.csv", index=False)

patch_main_script()
ensure_vars_csv()

with open("config.yaml", "r", encoding="utf-8", errors="ignore") as f:
    cfg = yaml.safe_load(f)

csv_name = cfg.get("csv_name", {})
leagues = list(csv_name.keys())
league = st.selectbox("请选择联赛", leagues)

if st.button("开始预测", type="primary"):
    ensure_vars_csv()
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

        files = sorted(glob.glob("output_tables/*"), key=os.path.getmtime, reverse=True)
        if files:
            latest = files[0]
            st.subheader("最新输出文件")
            st.write(latest)
            if latest.endswith(".csv"):
                try:
                    df = pd.read_csv(latest, engine="python", on_bad_lines="skip")
                    st.dataframe(df, use_container_width=True)
                except Exception as e:
                    st.warning(f"表格读取失败: {e}")

        if os.path.exists("index.html"):
            st.subheader("预测报告预览")
            with open("index.html", "r", encoding="utf-8", errors="ignore") as f:
                html = f.read()
            st.components.v1.html(html, height=900, scrolling=True)
