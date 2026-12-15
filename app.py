import streamlit as st
import subprocess
import sys
import os
import glob
import yaml
import pandas as pd

st.set_page_config(page_title="足球模型预测 (FootballGPT)", layout="wide")
st.title("⚽ 足球模型预测（FootballGPT）")

# 1. 安全读取配置文件
try:
    with open("config.yaml", "r", encoding="utf-8", errors="ignore") as f:
        cfg = yaml.safe_load(f)
    csv_name = cfg.get("csv_name", {})
    leagues = list(csv_name.keys())
    if not leagues:
        st.error("配置文件 config.yaml 中没有找到联赛信息。")
        st.stop()
except Exception as e:
    st.error(f"读取 config.yaml 失败: {e}")
    st.stop()

league = st.selectbox("请选择联赛", leagues)

# 2. 点击按钮后执行预测
if st.button("开始预测", type="primary"):
    with st.spinner("正在下载数据并运行模型，请稍候..."):
        try:
            # 使用 subprocess 调用主脚本，并捕获所有输出
            res = subprocess.run(
                [sys.executable, "scripts/main_script.py", league],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=os.getcwd(),
                timeout=300  # 设置超时，防止脚本卡死
            )

            st.subheader("运行日志")
            if res.stdout:
                st.text(res.stdout)

            if res.returncode != 0:
                st.error("脚本运行出错，错误信息：")
                st.code(res.stderr)
            else:
                st.success("预测完成！")

                # 3. 安全地查找并读取最新的输出文件
                files = sorted(glob.glob("output_tables/*"), key=os.path.getmtime, reverse=True)
                if files:
                    latest_file = files[0]
                    st.subheader("最新输出文件")
                    st.write(latest_file)
                    if latest_file.endswith(".csv"):
                        try:
                            df = pd.read_csv(latest_file, engine='python', on_bad_lines='skip')
                            st.dataframe(df, use_container_width=True)
                        except Exception as e:
                            st.warning(f"表格读取失败: {e}")
                else:
                    st.warning("没有找到预测结果文件。")

                # 4. 尝试展示 HTML 报告
                if os.path.exists("index.html"):
                    st.subheader("预测报告预览")
                    with open("index.html", "r", encoding="utf-8", errors="ignore") as f:
                        html_content = f.read()
                    st.components.v1.html(html_content, height=900, scrolling=True)

        except Exception as e:
            st.error(f"应用运行发生未预期的严重错误: {e}")
