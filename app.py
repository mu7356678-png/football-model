import streamlit as st
import subprocess
import sys
import os
import glob
import yaml
import time
from datetime import datetime
import pandas as pd
from pathlib import Path

st.set_page_config(page_title="足球模型预测 (FootballGPT)", layout="wide")
st.title("⚽ 足球模型预测（FootballGPT）")

def restore_original_script_if_patched():
    """尽量恢复被之前版本改过的 main_script.py，避免隐藏真实错误"""
    script_path = "scripts/main_script.py"
    if not os.path.exists(script_path):
        return
    try:
        with open(script_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        if any(k in content for k in ["SAFE_PATCH_BY_APP", "AUTO PATCH BY APP.PY", "实时赔率抓取失败，跳过赔率融合"]):
            res = subprocess.run(
                ["git", "checkout", "--", script_path],
                capture_output=True,
                text=True,
                timeout=15
            )
            if res.returncode == 0:
                print("已恢复原始 main_script.py")
    except Exception:
        pass

def snapshot_outputs():
    """记录运行前 output_tables 和根目录 index.html 的状态"""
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
    """只找出本次运行新生成或被覆盖的文件"""
    candidates = glob.glob("output_tables/*")
    if os.path.exists("index.html"):
        candidates.append("index.html")

    new_files = []
    for p in candidates:
        if not os.path.isfile(p):
            continue
        try:
            stt = os.stat(p)
            current_state = (stt.st_mtime_ns, stt.st_size)
            before_state = before_snap.get(p)
            if before_state != current_state or stt.st_mtime >= start_ts - 2:
                new_files.append(p)
        except OSError:
            pass

    return sorted(new_files, key=lambda x: os.path.getmtime(x), reverse=True)

def file_matches_league(path, league):
    """判断生成的文件是否与所选联赛对应"""
    name = os.path.basename(path).lower()
    league_l = league.lower()
    if league_l in name:
        return True
    # 兼容部分文件名缩写
    aliases = {
        "premierleague": ["premierleague", "e0", "epl"],
        "laliga": ["laliga", "sp1", "laliga"],
        "seriea": ["seriea", "i1"],
        "bundesliga": ["bundesliga", "d1"],
        "ligue1": ["ligue1", "f1"],
        "eredivisie": ["eredivisie", "n1"],
    }
    for key, vals in aliases.items():
        if key == league_l:
            return any(v in name for v in vals)
    return False

def parse_prediction_table(html_path):
    """解析预测 HTML 中的比赛表格"""
    try:
        tables = pd.read_html(html_path)
    except Exception:
        return None

    best_df = None
    for df in tables:
        if df.shape[1] >= 6 and df.shape[0] >= 1:
            # 取列数最接近 6 且行数合理的表
            if best_df is None or df.shape[0] > best_df.shape[0]:
                best_df = df

    if best_df is None:
        return None

    df = best_df.iloc[:, :6].copy()
    df.columns = ["主队", "客队", "主胜概率", "平局概率", "客胜概率", "预测结果"]

    # 去掉空行/表头重复行
    df = df.dropna(how="all")
    df = df[df["主队"].astype(str) != "nan"]
    return df

def explain_error(stdout, stderr, returncode):
    text = (stdout or "") + "\n" + (stderr or "")
    reasons = []
    if "swap-text__target" in text or "IndexError" in text or "list index out of range" in text:
        reasons.append(
            "抓取实时赛程/赔率失败：Skysports 页面结构已变化，代码找不到 `swap-text__target` 标签，无法获取最新主客队和赔率。"
        )
    if "vars_to_predict.csv" in text:
        reasons.append("待预测文件 `vars_to_predict.csv` 生成或读取异常。")
    if "实时赔率抓取失败" in text or "跳过赔率" in text:
        reasons.append("程序检测到实时赔率抓取失败（之前版本可能被静默跳过了）。")
    if returncode != 0 and not reasons:
        reasons.append(f"预测脚本返回非零退出码：{returncode}")
    if "Traceback" in text and not reasons:
        reasons.append("脚本运行抛出异常，详见下方日志。")
    return reasons

# 读取联赛配置
try:
    with open("config.yaml", "r", encoding="utf-8", errors="ignore") as f:
        cfg = yaml.safe_load(f) or {}
    csv_name = cfg.get("csv_name", {})
    leagues = list(csv_name.keys())
    if not leagues:
        st.error("config.yaml 中没有找到可选联赛。")
        st.stop()
except Exception as e:
    st.error(f"读取 config.yaml 失败：{e}")
    st.stop()

league = st.selectbox("请选择联赛", leagues)

if st.button("开始预测", type="primary"):
    restore_original_script_if_patched()

    before_snap = snapshot_outputs()
    start_ts = time.time()

    with st.spinner("正在抓取赛程/赔率并运行模型，请稍候..."):
        try:
            res = subprocess.run(
                [sys.executable, "scripts/main_script.py", league],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=os.getcwd(),
                timeout=300
            )
            returncode = res.returncode
            stdout = res.stdout or ""
            stderr = res.stderr or ""
        except subprocess.TimeoutExpired:
            returncode = -1
            stdout = ""
            stderr = "运行超时（超过 300 秒）。"

    new_files = get_new_files(before_snap, start_ts)
    matched_new_files = [
        f for f in new_files
        if not f.endswith("index.html") and file_matches_league(f, league)
    ]

    reasons = explain_error(stdout, stderr, returncode)

    # 判断是否真的成功生成了本次所选联赛的新预测
    actual_success = (
        returncode == 0
        and len(matched_new_files) > 0
        and not any("抓取实时赛程/赔率失败" in r or "实时赔率抓取失败" in r for r in reasons)
    )

    st.subheader("本次运行结论")

    if actual_success:
        st.success(f"✅ 本次已为 **{league}** 生成新的预测文件。")
    else:
        st.error(f"❌ 本次没有为 **{league}** 生成新的有效预测。下面如实说明原因，不再拿旧文件冒充结果。")

        if reasons:
            for r in reasons:
                st.warning(r)
        else:
            st.warning("脚本没有报错，但也没有生成与所选联赛匹配的新结果文件；可能是抓取结果为空或脚本静默跳过。")

        st.info(
            "说明：之前页面显示的是仓库里自带的旧文件 `output_tables/PremierLeague.html`，"
            "所以才会出现选德甲却看到英超球队的情况。旧文件已隔离到页面底部折叠区。"
        )

    # 运行日志
    with st.expander("查看完整运行日志（stdout / stderr）", expanded=not actual_success):
        if stdout.strip():
            st.text("stdout:")
            st.code(stdout)
        if stderr.strip():
            st.text("stderr:")
            st.code(stderr)
        if not stdout.strip() and not stderr.strip():
            st.text("无输出日志。")

    # 只有真正成功才展示本次新结果
    if actual_success:
        latest_file = matched_new_files[0]
        mtime = datetime.fromtimestamp(os.path.getmtime(latest_file)).strftime("%Y-%m-%d %H:%M:%S")

        st.subheader("本次生成的新预测文件")
        st.write(f"文件：`{latest_file}`　生成时间：`{mtime}`")

        # 如果新文件是 HTML，解析并支持选择具体比赛
        if latest_file.endswith(".html"):
            df = parse_prediction_table(latest_file)
            if df is not None and len(df) > 0:
                st.markdown("### 预测比赛列表")
                st.dataframe(df, use_container_width=True)

                options = [f"{row['主队']} vs {row['客队']}" for _, row in df.iterrows()]
                picked = st.selectbox("选择具体比赛查看详情", options)
                idx = options.index(picked)
                row = df.iloc[idx]

                st.markdown(f"### 比赛详情：{picked}")
                col1, col2, col3, col4 = st.columns(4)
                col1.metric("主胜概率", f"{row['主胜概率']}")
                col2.metric("平局概率", f"{row['平局概率']}")
                col3.metric("客胜概率", f"{row['客胜概率']}")
                col4.metric("模型预测", str(row["预测结果"]))
            else:
                st.warning("HTML 文件已生成，但未解析到比赛表格。")

            st.subheader("预测报告原始预览")
            with open(latest_file, "r", encoding="utf-8", errors="ignore") as f:
                html_content = f.read()
            st.components.v1.html(html_content, height=900, scrolling=True)

        elif latest_file.endswith(".csv"):
            try:
                df = pd.read_csv(latest_file)
                st.dataframe(df, use_container_width=True)
            except Exception as e:
                st.warning(f"CSV 读取失败：{e}")

    # 隔离旧文件，避免误导
    all_output_files = [
        p for p in glob.glob("output_tables/*") if os.path.isfile(p)
    ]
    old_files = [p for p in all_output_files if p not in new_files]

    if old_files:
        with st.expander("⚠️ 仓库自带的历史旧文件（非本次计算结果，已隔离）"):
            st.caption("这些文件在本次运行前就存在，不代表本次所选联赛的预测结果。")
            rows = []
            for p in sorted(old_files, key=os.path.getmtime, reverse=True):
                stt = os.stat(p)
                rows.append({
                    "文件": p,
                    "大小(KB)": round(stt.st_size / 1024, 1),
                    "文件修改时间": datetime.fromtimestamp(stt.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True)
