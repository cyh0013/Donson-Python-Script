#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频倒放补充时长脚本

功能：
- 读取视频文件，获取其时长
- 如果时长小于25秒，通过倒放的方式补充到25秒
- 保持原帧率，不掉帧
- 输出到 reverse_video 目录

使用方式：
  python extend_video_with_reverse.py
"""

import os
import sys
import subprocess
import tempfile
from pathlib import Path

# 兼容不同版本的 moviepy 导入
def import_moviepy():
    """尝试导入 moviepy，兼容不同版本"""
    # 首先尝试新版本 moviepy (2.0+) 的导入方式
    try:
        from moviepy import VideoFileClip
        # 尝试不同的 concatenate_videoclips 导入位置
        try:
            from moviepy.video.tools.concatenate import concatenate_videoclips
        except ImportError:
            try:
                from moviepy.video.compositing.concatenate import concatenate_videoclips
            except ImportError:
                # 如果都失败，尝试从 editor 导入（旧版本）
                from moviepy.editor import concatenate_videoclips
        return VideoFileClip, concatenate_videoclips
    except ImportError:
        # 尝试旧版本 moviepy (< 2.0) 的导入方式
        try:
            from moviepy.editor import VideoFileClip, concatenate_videoclips
            return VideoFileClip, concatenate_videoclips
        except ImportError:
            print("错误：需要安装 moviepy 库")
            print("请运行: pip install moviepy")
            print("或者: pip install moviepy==1.0.3  (如果使用旧版本)")
            sys.exit(1)

VideoFileClip, concatenate_videoclips = import_moviepy()



def create_reversed_video_with_ffmpeg(input_video_path: str, output_video_path: str):
    """
    使用 ffmpeg 创建倒放视频
    
    Args:
        input_video_path: 输入视频路径
        output_video_path: 输出视频路径
    """
    cmd = [
        'ffmpeg', '-y',
        '-i', input_video_path,
        '-vf', 'reverse',
        '-af', 'areverse',
        '-c:v', 'libx264',
        '-c:a', 'aac',
        output_video_path
    ]
    
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        return True
    except subprocess.CalledProcessError as e:
        print(f"FFmpeg 错误: {e.stderr.decode()}")
        return False
    except FileNotFoundError:
        raise Exception("FFmpeg 未找到，请确保已安装 FFmpeg 并在 PATH 中")


def extend_video_with_reverse(input_video_path: str, target_duration: float = 25.0, output_dir: str = "reverse_video"):
    """
    通过倒放的方式将视频补充到指定时长
    
    Args:
        input_video_path: 输入视频文件路径
        target_duration: 目标时长（秒），默认25秒
        output_dir: 输出目录，默认 reverse_video
    """
    # 检查输入文件是否存在
    if not os.path.exists(input_video_path):
        raise FileNotFoundError(f"视频文件不存在: {input_video_path}")
    
    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)
    
    # 获取原文件名和扩展名
    input_path = Path(input_video_path)
    output_filename = input_path.name
    output_path = os.path.join(output_dir, output_filename)
    
    print(f"正在处理视频: {input_video_path}")
    print(f"输出路径: {output_path}")
    
    # 读取视频
    video = VideoFileClip(input_video_path)
    original_duration = video.duration
    fps = video.fps
    
    print(f"原视频时长: {original_duration:.2f} 秒")
    print(f"原视频帧率: {fps:.2f} fps")
    print(f"目标时长: {target_duration:.2f} 秒")
    
    # 如果原视频时长已经大于等于目标时长，直接复制
    if original_duration >= target_duration:
        print(f"原视频时长已满足要求，直接复制到输出目录")
        video.write_videofile(
            output_path,
            codec='libx264',
            audio_codec='aac',
            fps=fps,
            preset='medium'
        )
        video.close()
        print(f"完成！输出文件: {output_path}")
        return
    
    # 计算需要补充的时长
    remaining_duration = target_duration - original_duration
    print(f"需要补充时长: {remaining_duration:.2f} 秒")
    
    # 创建视频片段列表
    clips = [video]  # 先添加原视频
    
    # 创建临时目录用于存储倒放视频
    temp_dir = tempfile.mkdtemp()
    temp_reversed_path = os.path.join(temp_dir, "reversed_temp.mp4")
    
    try:
        # 使用 ffmpeg 创建倒放视频
        print("正在创建倒放视频...")
        if not create_reversed_video_with_ffmpeg(input_video_path, temp_reversed_path):
            raise Exception("创建倒放视频失败")
        
        # 加载倒放视频
        reversed_video = VideoFileClip(temp_reversed_path)
        
        # 计算需要多少个倒放片段来达到目标时长
        # 策略：原视频 -> 倒放 -> 原视频 -> 倒放 ... 直到达到目标时长
        current_duration = original_duration
        use_original = False  # 交替使用原视频和倒放视频
        
        while current_duration < target_duration:
            # 计算还需要多少时长
            needed = target_duration - current_duration
            
            if use_original:
                # 使用原视频
                source_video = video
                video_name = "原视频"
            else:
                # 使用倒放视频
                source_video = reversed_video
                video_name = "倒放视频"
            
            if needed >= original_duration:
                # 如果还需要的时间大于等于原视频时长，添加完整的视频
                clips.append(source_video)
                current_duration += original_duration
                print(f"添加完整{video_name}片段，当前总时长: {current_duration:.2f} 秒")
            else:
                # 如果只需要部分时长，截取视频的一部分
                partial_clip = source_video.subclip(0, needed)
                clips.append(partial_clip)
                current_duration += needed
                print(f"添加部分{video_name}片段 ({needed:.2f} 秒)，当前总时长: {current_duration:.2f} 秒")
                break
            
            # 交替使用原视频和倒放视频
            use_original = not use_original
        
        # 拼接所有视频片段
        print("正在拼接视频片段...")
        final_video = concatenate_videoclips(clips, method="compose")
        
        # 确保最终视频时长精确为25秒（如果超过则截取）
        if final_video.duration > target_duration:
            print(f"最终视频时长 ({final_video.duration:.2f} 秒) 超过目标时长，进行截取...")
            final_video = final_video.subclip(0, target_duration)
        
        # 输出视频
        print("正在导出视频...")
        final_video.write_videofile(
            output_path,
            codec='libx264',
            audio_codec='aac',
            fps=fps,
            preset='medium',
            threads=4
        )
        
        # 清理资源
        final_video.close()
        reversed_video.close()
        video.close()
        
        print(f"\n完成！")
        print(f"输出文件: {output_path}")
        print(f"最终时长: {target_duration:.2f} 秒")
        print(f"帧率: {fps:.2f} fps")
        
    finally:
        # 清理临时文件
        if os.path.exists(temp_reversed_path):
            os.remove(temp_reversed_path)
        if os.path.exists(temp_dir):
            os.rmdir(temp_dir)


def main():
    # 输入视频文件名
    input_video = "a2cdf2f666768546f2b72edc422c768d.mp4"
    
    # 检查文件是否存在
    if not os.path.exists(input_video):
        print(f"错误：找不到视频文件 {input_video}")
        print(f"当前工作目录: {os.getcwd()}")
        sys.exit(1)
    
    try:
        extend_video_with_reverse(input_video, target_duration=25.0)
    except Exception as e:
        print(f"处理视频时出错: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
