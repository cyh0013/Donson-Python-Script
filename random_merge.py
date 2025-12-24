#!/usr/bin/env python3
"""
批量处理：遍历 baidi_video_alphe 下所有视频，每个随机选一个底视频
（all_video 任一子目录），将人像缩小后叠加到右下角并输出到
baidi_video_megred。

用法：
    python3 random_merge.py          # 批量处理所有视频

参数可按需要修改脚本顶部的常量。
"""

import random
import subprocess
import sys
from pathlib import Path

# 配置目录
SCRIPT_DIR = Path(__file__).parent.resolve()
BASE_DIR = SCRIPT_DIR
ALL_VIDEO_DIR = BASE_DIR / "all_video"
OVERLAY_DIR = BASE_DIR / "baidi_video_alphe"
OUTPUT_DIR = BASE_DIR / "baidi_video_megred"

# 允许的视频扩展名
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}

# 人像叠加配置（固定尺寸，适合电脑端观看）
OVERLAY_WIDTH = 240  # 人像固定宽度 240px
MARGIN = 60          # 边距 60px（水平和垂直相同）


def list_videos(root: Path):
    return [
        p
        for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in VIDEO_EXTS and not p.name.startswith(".")
    ]


def pick_one(files):
    if not files:
        return None
    return random.choice(files)


def run_ffmpeg(base: Path, overlay: Path, out_path: Path):
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # overlay 视频已经是带 alpha 通道的 ProRes 4444，直接使用其 alpha 通道叠加
    filter_complex = (
        f"[1:v]scale={OVERLAY_WIDTH}:-1,format=rgba[ov];"
        f"[0:v][ov]overlay=W-w-{MARGIN}:H-h-{MARGIN}:format=auto[v]"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(base),
        "-i",
        str(overlay),
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        str(out_path),
    ]

    print("运行命令：", " ".join(cmd))
    subprocess.run(cmd, check=True)


def main():
    base_candidates = list_videos(ALL_VIDEO_DIR)
    overlay_candidates = list_videos(OVERLAY_DIR)

    if not base_candidates:
        print(f"all_video 下未找到视频文件", file=sys.stderr)
        return 1
    if not overlay_candidates:
        print(f"baidi_video_alphe 下未找到视频文件", file=sys.stderr)
        return 1

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    total = len(overlay_candidates)
    success = 0
    skipped = 0
    failed = 0

    print(f"共 {total} 个人像视频待处理")

    for idx, overlay in enumerate(sorted(overlay_candidates), start=1):
        out_name = f"{overlay.stem}.mp4"
        out_path = OUTPUT_DIR / out_name

        # 已存在则跳过
        if out_path.exists():
            print(f"[{idx}/{total}] 已存在，跳过: {out_name}")
            skipped += 1
            continue

        # 随机选择一个底视频
        base = pick_one(base_candidates)

        print(f"[{idx}/{total}] 处理: {overlay.name}")
        print(f"  底视频: {base.name}")
        print(f"  输出:   {out_name}")

        try:
            run_ffmpeg(base, overlay, out_path)
            success += 1
        except Exception as e:
            print(f"  失败: {e}", file=sys.stderr)
            failed += 1

    print(f"\n全部完成！成功: {success}, 跳过: {skipped}, 失败: {failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
