import streamlit as st
import subprocess
import sys
import os
import glob
import yaml
import pandas as pd

st.set_page_config(page_title="足球模型预测", layout="wide")
st.title("⚽ 足球模型预测（FootballGPT）")

with open("config.yaml", "r", encoding="utf-8") as f:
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
            st.subheader("最新输出文件")
            st.write(files[0])
            if files[0].endswith(".csv"):
                try:
                    df = pd.read_csv(files[0])
                    st.dataframe(df)
                except Exception as e:
                    st.warning(f"表格读取失败: {e}")

        if os.path.exists("index.html"):
            st.subheader("预测报告预览")
            with open("index.html", "r", encoding="utf-8") as f:
                html = f.read()
            st.components.v1.html(html, height=900, scrolling=True)
