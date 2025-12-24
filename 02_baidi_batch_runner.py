#!/usr/bin/env python3
"""
批量执行头像图片转视频：
1) 读取 core_human.xlsx，使用列：
   - 待审核白底图片（图片 URL）
   - 可用状态（过滤，不等于"不可用"才执行）
   - status（结果写回）
2) 跳过 status 已为 success 或 skipped 的行；fail/timeout 会重试执行。
3) 每个任务 3 并发、轮询 3s、超时 360s，下载视频至 baidi_video，命名为图片 URL 的哈希段 .mp4。
4) 只覆盖 status 列，其它列保持不变。
"""

import concurrent.futures
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import List, Tuple

import pandas as pd

from avatar_image_to_video import poll_result, submit_task

# 固定配置
SCRIPT_DIR = Path(__file__).parent.resolve()
EXCEL_PATH = SCRIPT_DIR / "core_human.xlsx"
IMG_COL_NAME = "待审核白底图片"
STATUS_COL_NAME = "图生视频生成状态"
OUTPUT_DIR = SCRIPT_DIR / "baidi_video"

# 服务参数
ENV = "http://116.204.106.247:8125"  # 提交/查询接口基址
REQ_KEY = None  # 如需 key，填写字符串
POLL_INTERVAL = 3
POLL_TIMEOUT = 360  # 6 分钟
SUBMIT_RETRIES = 3
SUBMIT_RETRY_DELAY = 2
MAX_WORKERS = 3
SAVE_EVERY = 20  # 写回状态累计 N 次后落盘


def _derive_filename(image_url: str) -> str:
    parsed = urllib.parse.urlparse(image_url)
    base = os.path.basename(parsed.path)
    stem, _ = os.path.splitext(base)
    if not stem:
        raise ValueError(f"无法从 URL 提取文件名: {image_url}")
    return f"{stem}.mp4"


def _load_tasks_and_df(excel_path: str):
    df = pd.read_excel(excel_path, dtype=str, keep_default_na=False)
    if IMG_COL_NAME not in df.columns or STATUS_COL_NAME not in df.columns:
        raise RuntimeError("找不到指定列，请确认表头名称（待审核白底图片/图生视频生成状态）。")

    tasks: List[Tuple[int, str]] = []
    rows_to_skip: List[int] = []
    for i, row in df.iterrows():
        image_url = row[IMG_COL_NAME]
        cur_status = str(row[STATUS_COL_NAME]).strip().lower() if row[STATUS_COL_NAME] else ""

        # 只跳过已成功的
        if cur_status == "success":
            continue

        # 无图片URL -> 直接标记 skipped
        if not image_url:
            rows_to_skip.append(i)
            continue

        tasks.append((i, str(image_url).strip()))

    return df, tasks, rows_to_skip


def _download_file(url: str, dest: Path, timeout: int = 120) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as f:
        while True:
            chunk = resp.read(8192)
            if not chunk:
                break
            f.write(chunk)


def _process_one(row_no: int, image_url: str) -> None:
    fname = _derive_filename(image_url)
    print(f"[行{row_no}] 提交任务 -> {image_url}", flush=True)
    task_uuid = submit_task(
        image_url,
        REQ_KEY,
        ENV,
        retries=SUBMIT_RETRIES,
        retry_delay=SUBMIT_RETRY_DELAY,
    )
    print(f"[行{row_no}] task_uuid={task_uuid}", flush=True)
    resp = poll_result(
        task_uuid,
        REQ_KEY,
        ENV,
        interval=POLL_INTERVAL,
        timeout=POLL_TIMEOUT,
    )
    video_url = (resp.get("data") or {}).get("video_url")
    if not video_url:
        raise RuntimeError(f"[行{row_no}] 结果缺少 video_url: {resp}")
    save_path = OUTPUT_DIR / fname
    print(f"[行{row_no}] 下载视频 -> {video_url} 到 {save_path}", flush=True)
    _download_file(video_url, save_path)
    print(f"[行{row_no}] 完成", flush=True)


def main() -> int:
    start = time.time()
    try:
        df, tasks, rows_to_skip = _load_tasks_and_df(EXCEL_PATH)
    except Exception as exc:
        print(f"读取 Excel 失败: {exc}", file=sys.stderr)
        return 1

    lock = threading.Lock()
    save_counter = 0

    def write_status(row_idx: int, value: str):
        nonlocal save_counter
        with lock:
            df.at[row_idx, STATUS_COL_NAME] = value
            save_counter += 1
            if save_counter % SAVE_EVERY == 0:
                df.to_excel(EXCEL_PATH, index=False, engine='openpyxl')

    # 先写入需要跳过的行
    for row_idx in rows_to_skip:
        write_status(row_idx, "skipped")

    # 剩余可执行任务
    if not tasks:
        df.to_excel(EXCEL_PATH, index=False, engine='openpyxl')
        print("没有需要执行的任务。")
        return 0

    print(f"共 {len(tasks)} 条任务，使用 {MAX_WORKERS} 并发。")
    success = 0
    failures: List[str] = []
    processed = 0

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            future_map = {
                executor.submit(_process_one, row_idx, url): (row_idx, url)
                for row_idx, url in tasks
            }
            for future in concurrent.futures.as_completed(future_map):
                row_idx, url = future_map[future]
                try:
                    future.result()
                    write_status(row_idx, "success")
                    success += 1
                except TimeoutError:
                    write_status(row_idx, "timeout")
                    msg = f"[行{row_idx}] 超时 {url}"
                    print(msg, file=sys.stderr)
                    failures.append(msg)
                except Exception as exc:
                    write_status(row_idx, "fail")
                    msg = f"[行{row_idx}] 失败 {url}: {exc}"
                    print(msg, file=sys.stderr)
                    failures.append(msg)
                processed += 1
                if processed % SAVE_EVERY == 0:
                    with lock:
                        df.to_excel(EXCEL_PATH, index=False, engine='openpyxl')
    except KeyboardInterrupt:
        print("收到中断信号，正在退出并汇总已完成结果...", file=sys.stderr)
    finally:
        with lock:
            df.to_excel(EXCEL_PATH, index=False, engine='openpyxl')

    print(f"完成：成功 {success}，失败 {len(failures)}，耗时 {int(time.time()-start)}s")
    if failures:
        print("失败列表：")
        for msg in failures:
            print(msg)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
