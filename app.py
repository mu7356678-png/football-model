import streamlit as st
import subprocess
import sys
import os
import glob
import yaml
import pandas as pd
import re

st.set_page_config(page_title="足球模型预测 (FootballGPT)", layout="wide")
st.title("⚽ 足球模型预测（FootballGPT）")

def patch_main_script():
    """用正则安全地修补 main_script.py，避免缩进错误"""
    script_path = "scripts/main_script.py"
    if not os.path.exists(script_path):
        return

    with open(script_path, "r", encoding="utf-8", errors="ignore") as f:
        src = f.read()

    # 如果已经打过补丁，就跳过
    if "SAFE_PATCH_BY_APP" in src:
        return

    # 1. 给 odds_scraping() 加上异常兜底
    # 匹配: scraping_matches = odds_scraping()
    pattern_odds = r'^(\s*)scraping_matches = odds_scraping\(\)'
    def repl_odds(match):
        indent = match.group(1)
        return (
            f"{indent}try:\n"
            f"{indent}    scraping_matches = odds_scraping()\n"
            f"{indent}except Exception as _e:\n"
            f"{indent}    print('实时赔率抓取失败，跳过赔率融合:', _e)\n"
            f"{indent}    scraping_matches = pd.DataFrame()"
        )
    src = re.sub(pattern_odds, repl_odds, src, count=1, flags=re.MULTILINE)

    # 2. 保护 findAll(...)[0] 这种写法
    # 匹配: scraping_home_teams.append(scraping_teams[i].findAll("span", { "class" : "swap-text__target"})[0].text)
    pattern_append = r'^(\s*)scraping_home_teams\.append\((scraping_teams\[i\]\.findAll\("span",\s*\{\s*"class"\s*:\s*"swap-text__target"\s*\}\)\[0\]\.text)\)'
    def repl_append(match):
        indent = match.group(1)
        expression = match.group(2)
        return (
            f"{indent}try:\n"
            f"{indent}    scraping_home_teams.append({expression})\n"
            f"{indent}except IndexError:\n"
            f"{indent}    scraping_home_teams.append('')"
        )
    src = re.sub(pattern_append, repl_append, src, count=1, flags=re.MULTILINE)

    # 3. 给 pd.read_csv 加上保护
    pattern_read = r"data_to_predict = pd\.read_csv\('vars_to_predict\.csv', sep=','\)"
    replacement_read = (
        "try:\n"
        "        data_to_predict = pd.read_csv('vars_to_predict.csv', sep=',', engine='python', on_bad_lines='skip')\n"
        "    except Exception as _e:\n"
        "        print('vars_to_predict.csv 读取异常:', _e)\n"
        "        data_to_predict = pd.DataFrame()"
    )
    src = re.sub(pattern_read, replacement_read, src, count=1, flags=re.MULTILINE)

    # 在文件开头加个标记，避免重复打补丁
    src = "# SAFE_PATCH_BY_APP\n" + src

    with open(script_path, "w", encoding="utf-8") as f:
        f.write(src)

def ensure_vars_csv():
    """确保 vars_to_predict.csv 存在且可读"""
    if not os.path.exists("vars_to_predict.csv") or os.path.getsize("vars_to_predict.csv") < 10:
        pd.DataFrame().to_csv("vars_to_predict.csv", index=False)
    else:
        try:
            pd.read_csv("vars_to_predict.csv", sep=",", engine="python", on_bad_lines="skip")
        except Exception:
            pd.DataFrame().to_csv("vars_to_predict.csv", index=False)

# 执行修补
patch_main_script()
ensure_vars_csv()

# 读取配置
try:
    with open("config.yaml", "r", encoding="utf-8", errors="ignore") as f:
        cfg = yaml.safe_load(f)
    csv_name = cfg.get("csv_name", {})
    leagues = list(csv_name.keys())
except Exception as e:
    st.error(f"读取 config.yaml 失败: {e}")
    st.stop()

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
            cwd=os.getcwd(),
            timeout=300
        )

    st.subheader("运行日志")
    if res.stdout:
        st.text(res.stdout)

    if res.returncode != 0:
        st.error("脚本运行出错，错误信息：")
        st.code(res.stderr)
    else:
        st.success("预测完成！")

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

        if os.path.exists("index.html"):
            st.subheader("预测报告预览")
            with open("index.html", "r", encoding="utf-8", errors="ignore") as f:
                html_content = f.read()
            st.components.v1.html(html_content, height=900, scrolling=True)
