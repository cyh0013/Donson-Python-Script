#!/usr/bin/env python3
"""
批量将遮挡视频作为 alpha 遮罩应用到 baidi_video 目录下的每个视频。

要求：
- 使用 eafc32ee21c98cee5bb201e44e8484f4.mov 作为遮罩（白色区域=显示人像，黑色区域=透明）。
- 使用 alphamerge 将遮罩亮度作为 alpha 通道（白色=不透明，黑色=透明）。
- 输出为带 Alpha 通道的 ProRes 4444 格式（yuva444p10le）。
- 分辨率对齐到各原视频，时长对齐。
- 保留原视频音轨。
- 结果输出到 baidi_video_alphe，文件名与原视频同名但扩展名为 .mov。
"""

import subprocess
import json
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
input_dir = SCRIPT_DIR / "baidi_video_biaozhu"
output_dir = SCRIPT_DIR / "baidi_video_alphe"
overlay_path = SCRIPT_DIR / "421f8a1bc916cc3862cce105928280de.mov"

def get_duration(video_path):
    """获取视频时长（秒），失败返回 None"""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json", str(video_path)
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
        data = json.loads(result.stdout)
        return float(data["format"]["duration"])
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        print(f"警告：无法获取视频时长 {video_path}: {e}")
        return None


def run_cmd(cmd):
    print("\n" + " ".join(cmd))
    subprocess.run(cmd, check=True)


def main():
    if not overlay_path.exists():
        raise SystemExit(f"遮挡文件不存在: {overlay_path}")
    output_dir.mkdir(exist_ok=True)

    videos = sorted(input_dir.glob("*.mp4"))
    if not videos:
        raise SystemExit("baidi_video 下没有待处理的 mp4。")

    for idx, in_file in enumerate(videos, start=1):
        out_file = output_dir / (in_file.stem + ".mov")
        # 如已存在成品则跳过，避免重复处理
        if out_file.exists():
            print(f"[{idx}/{len(videos)}] 已存在，跳过 {out_file.name}")
            continue

        print(f"[{idx}/{len(videos)}] 处理 {in_file.name} -> {out_file.name}")

        # 获取原视频时长，用于精确截断
        duration = get_duration(in_file)
        if duration is None:
            print(f"[{idx}/{len(videos)}] 跳过损坏文件: {in_file.name}")
            continue

        # 处理思路：
        # 1) 遮罩视频循环并按原视频时长截断
        # 2) 缩放到原视频分辨率
        # 3) 将遮罩转为灰度（白色=不透明，黑色=透明）
        # 4) 使用 alphamerge 将遮罩亮度作为人像的 alpha 通道
        # 5) 输出带 Alpha 通道（圆形内人像不透明，四角透明）
        filter_complex = (
            f"[1:v]loop=-1:size=32767,setpts=N/FRAME_RATE/TB,trim=duration={duration}[mask_loop];"
            f"[mask_loop][0:v]scale2ref[mask][base];"
            f"[mask]format=gray[mask_gray];"
            f"[base]format=rgba[base_rgba];"
            f"[base_rgba][mask_gray]alphamerge[v]"
        )

        cmd = [
            "ffmpeg",
            "-y",
            "-i", str(in_file),
            "-i", str(overlay_path),
            "-filter_complex", filter_complex,
            "-map", "[v]",
            "-map", "0:a?",
            "-c:v", "prores_ks",
            "-profile:v", "4",  # ProRes 4444
            "-pix_fmt", "yuva444p10le",  # 带 Alpha 通道
            "-c:a", "copy",
            "-t", str(duration),
            str(out_file),
        ]

        run_cmd(cmd)

    print("全部处理完成。")


if __name__ == "__main__":
    main()
