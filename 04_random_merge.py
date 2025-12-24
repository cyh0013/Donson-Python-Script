#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频合并脚本

功能：
1. 统一background目录下所有视频的宽高像素为1080 × 1920，先查看像素是否符合，如果符合则不需要处理
2. 统一digital_human目录下的所有视频的宽高像素为480 × 480，先查看像素是否符合，如果符合则不需要处理
3. 遍历digital_human目录，将每个人物视频依次叠加在background下的每个背景视频的右下角
4. 距离背景视频的下边距100px，距离右边距100px
5. 输出视频结果放在all_video/merged_videos目录下，命名以'人物_背景.mp4'方式命名
6. 如果结果目录里已经有需要输出的视频了，则跳过，不需要重复处理

使用方式：
  python merge_videos.py
"""

import os
import random
import sys
import subprocess
from pathlib import Path
from typing import List, Tuple, Optional

# 兼容不同版本的 moviepy 导入
def import_moviepy():
    """尝试导入 moviepy，兼容不同版本"""
    try:
        from moviepy import VideoFileClip, CompositeVideoClip
        return VideoFileClip, CompositeVideoClip
    except ImportError:
        try:
            from moviepy.editor import VideoFileClip, CompositeVideoClip
            return VideoFileClip, CompositeVideoClip
        except ImportError:
            print("错误：需要安装 moviepy 库")
            print("请运行: pip install moviepy")
            sys.exit(1)

VideoFileClip, CompositeVideoClip = import_moviepy()


def get_video_size(video_path: str) -> Optional[Tuple[int, int]]:
    """
    获取视频的宽高尺寸
    
    Args:
        video_path: 视频文件路径
    
    Returns:
        (width, height) 或 None（如果读取失败）
    """
    try:
        clip = VideoFileClip(video_path)
        size = clip.size  # (width, height) 可能是浮点数
        clip.close()
        # 转换为整数元组，避免浮点数比较问题
        return (int(size[0]), int(size[1]))
    except Exception as e:
        print(f"读取视频尺寸失败 {video_path}: {e}")
        return None


def resize_video(clip, target_size: Tuple[int, int]):
    """
    调整视频尺寸
    
    Args:
        clip: 视频片段
        target_size: 目标尺寸 (width, height)
    
    Returns:
        调整后的视频片段
    """
    return clip.resize(newsize=target_size)


def process_background_videos(background_dir: str, processed_dir: str) -> List[str]:
    """
    处理背景视频，统一尺寸为1080 × 1920
    先检查尺寸，如果符合要求则不需要处理
    
    Args:
        background_dir: 背景视频目录
        processed_dir: 处理后视频的保存目录
    
    Returns:
        处理后的背景视频路径列表（如果原视频符合要求，返回原路径；否则返回处理后的路径）
    """
    processed_videos = []
    target_size = (1080, 1920)
    
    # 创建处理后视频的保存目录，保持子目录结构
    processed_have_people_dir = os.path.join(processed_dir, 'have_people')
    processed_not_people_dir = os.path.join(processed_dir, 'not_people')
    os.makedirs(processed_have_people_dir, exist_ok=True)
    os.makedirs(processed_not_people_dir, exist_ok=True)
    
    # 遍历background目录下的所有子目录（have_people和not_people）
    for subdir in ['have_people', 'not_people']:
        subdir_path = os.path.join(background_dir, subdir)
        if not os.path.exists(subdir_path):
            print(f"目录不存在，跳过: {subdir_path}")
            continue
        
        # 对应的处理后视频保存目录
        processed_subdir = os.path.join(processed_dir, subdir)
        
        # 获取所有视频文件
        video_files = [f for f in os.listdir(subdir_path) 
                      if f.lower().endswith(('.mp4', '.avi', '.mov', '.mkv'))]
        
        for video_file in video_files:
            input_path = os.path.join(subdir_path, video_file)
            
            # 检查视频尺寸
            print(f"检查背景视频尺寸: {video_file}")
            current_size = get_video_size(input_path)
            
            if current_size is None:
                print(f"无法读取视频尺寸，跳过: {video_file}")
                continue
            
            # 如果尺寸符合要求，直接使用原视频
            if current_size == target_size:
                print(f"背景视频尺寸符合要求 ({current_size[0]} × {current_size[1]})，跳过处理: {video_file}")
                processed_videos.append(input_path)
                continue
            
            # 如果尺寸不符合，需要处理
            # 检查是否已经处理过
            output_path = os.path.join(processed_subdir, video_file)
            if os.path.exists(output_path):
                print(f"背景视频已处理过，使用已有文件: {video_file}")
                processed_videos.append(output_path)
                continue
            
            print(f"背景视频尺寸不符合要求 ({current_size[0]} × {current_size[1]})，需要调整为 {target_size[0]} × {target_size[1]}")
            print(f"正在处理背景视频: {video_file}")
            
            try:
                clip = VideoFileClip(input_path)
                
                # 调整尺寸为1080 × 1920
                resized_clip = resize_video(clip, target_size)
                
                # 输出视频到处理目录
                resized_clip.write_videofile(
                    output_path,
                    codec='libx264',
                    audio_codec='aac',
                    fps=clip.fps,
                    preset='medium',
                    threads=4
                )
                
                resized_clip.close()
                clip.close()
                processed_videos.append(output_path)
                print(f"背景视频处理完成: {video_file}")
            except Exception as e:
                print(f"处理背景视频失败 {video_file}: {e}")
                import traceback
                traceback.print_exc()
                continue
    
    return processed_videos


def prepare_mask(mask_path: str, target_size: Tuple[int, int], processed_mask_path: str) -> bool:
    """
    准备遮罩文件，调整为指定尺寸并保持 α 通道
    
    Args:
        mask_path: 原始遮罩文件路径
        target_size: 目标尺寸 (width, height)
        processed_mask_path: 处理后的遮罩文件保存路径
    
    Returns:
        是否成功
    """
    if not os.path.exists(mask_path):
        print(f"遮罩文件不存在: {mask_path}")
        return False
    
    # 检查是否已经处理过
    if os.path.exists(processed_mask_path):
        print(f"遮罩文件已处理过: {processed_mask_path}")
        return True
    
    # 检查当前尺寸
    current_size = get_video_size(mask_path)
    if current_size == target_size:
        print(f"遮罩文件尺寸已符合要求，复制到处理目录")
        import shutil
        os.makedirs(os.path.dirname(processed_mask_path), exist_ok=True)
        shutil.copy2(mask_path, processed_mask_path)
        return True
    
    print(f"正在处理遮罩文件: {mask_path} -> {target_size[0]} × {target_size[1]}")
    
    try:
        # 使用 ffmpeg 调整遮罩尺寸，保持 α 通道
        cmd = [
            'ffmpeg', '-y',
            '-i', mask_path,
            '-vf', f'scale={target_size[0]}:{target_size[1]},format=rgba',
            '-c:v', 'libx264',
            '-preset', 'medium',
            '-crf', '23',
            '-pix_fmt', 'yuva420p',  # 保持 α 通道
            '-c:a', 'copy',
            processed_mask_path
        ]
        
        os.makedirs(os.path.dirname(processed_mask_path), exist_ok=True)
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        
        print(f"遮罩文件处理完成")
        return True
    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.decode() if e.stderr else 'Unknown error'
        print(f"处理遮罩文件失败: {error_msg}")
        return False
    except Exception as e:
        print(f"处理遮罩文件失败: {e}")
        return False


def process_digital_human_videos(digital_human_dir: str, processed_dir: str, mask_path: str) -> List[str]:
    """
    处理数字人视频，只应用遮罩生成 α 通道，不调整尺寸
    使用遮罩文件通过 alphamerge 确保 α 通道正确保留（参考 batch_overlay_alpha.py）
    
    Args:
        digital_human_dir: 数字人视频目录
        processed_dir: 处理后视频的保存目录
        mask_path: 遮罩文件路径（已处理为480x480）
    
    Returns:
        处理后的数字人视频路径列表（保持原始尺寸，但带有正确的 α 通道）
    """
    processed_videos = []
    
    if not os.path.exists(digital_human_dir):
        print(f"数字人视频目录不存在: {digital_human_dir}")
        return processed_videos
    
    # 检查遮罩文件
    if not os.path.exists(mask_path):
        print(f"警告：遮罩文件不存在 {mask_path}，无法正确处理 α 通道")
        return processed_videos
    
    # 创建处理后视频的保存目录
    os.makedirs(processed_dir, exist_ok=True)
    
    # 获取所有视频文件
    video_files = [f for f in os.listdir(digital_human_dir) 
                  if f.lower().endswith(('.mp4', '.avi', '.mov', '.mkv'))]
    
    for video_file in video_files:
        input_path = os.path.join(digital_human_dir, video_file)
        
        # 检查是否已经处理过
        output_path = os.path.join(processed_dir, video_file)
        if os.path.exists(output_path):
            print(f"数字人视频已处理过，使用已有文件: {video_file}")
            processed_videos.append(output_path)
            continue
        
        print(f"正在处理数字人视频（应用遮罩生成 α 通道）: {video_file}")
        
        try:
            # 获取原视频时长和尺寸
            dh_width, dh_height, duration = get_video_info(input_path)
            if duration is None:
                print(f"无法获取视频时长，跳过: {video_file}")
                continue
            
            # 参考 batch_overlay_alpha.py 的方法
            # 使用遮罩文件通过 alphamerge 确保 α 通道正确保留
            # 1. 遮罩视频循环并按原视频时长截断
            # 2. 缩放到原视频分辨率（使用 scale2ref 让遮罩匹配原视频尺寸）
            # 3. 将遮罩转为灰度（白色=不透明，黑色=透明）
            # 4. 将原视频转换为 rgba
            # 5. 使用 alphamerge 将遮罩亮度作为 alpha 通道
            filter_complex = (
                f"[1:v]loop=-1:size=32767,setpts=N/FRAME_RATE/TB,trim=duration={duration}[mask_loop];"
                f"[mask_loop][0:v]scale2ref[mask][base];"
                f"[mask]format=gray[mask_gray];"
                f"[base]format=rgba[base_rgba];"
                f"[base_rgba][mask_gray]alphamerge[v]"
            )
            
            cmd = [
                'ffmpeg', '-y',
                '-i', input_path,
                '-i', mask_path,
                '-filter_complex', filter_complex,
                '-map', '[v]',
                '-map', '0:a?',  # 复制音频流（如果存在）
                '-c:v', 'libx264',
                '-preset', 'medium',
                '-crf', '23',
                '-pix_fmt', 'yuva420p',  # 使用 yuva420p 保留 α 通道
                '-c:a', 'copy',
                '-t', str(duration),
                output_path
            ]
            
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True
            )
            
            processed_videos.append(output_path)
            print(f"数字人视频处理完成: {video_file}")
        except subprocess.CalledProcessError as e:
            error_msg = e.stderr.decode() if e.stderr else 'Unknown error'
            print(f"处理数字人视频失败 {video_file}: {error_msg}")
            continue
        except FileNotFoundError:
            print(f"FFmpeg 未找到，无法处理数字人视频: {video_file}")
            continue
        except Exception as e:
            print(f"处理数字人视频失败 {video_file}: {e}")
            import traceback
            traceback.print_exc()
            continue
    
    return processed_videos


def get_video_info(video_path: str) -> Tuple[Optional[int], Optional[int], Optional[float]]:
    """
    获取视频的宽度、高度和时长
    
    Returns:
        (width, height, duration) 或 (None, None, None) 如果失败
    """
    try:
        clip = VideoFileClip(video_path)
        width, height = int(clip.w), int(clip.h)
        duration = clip.duration
        clip.close()
        return width, height, duration
    except Exception as e:
        print(f"读取视频信息失败 {video_path}: {e}")
        return None, None, None


def merge_videos(background_path: str, digital_human_path: str, output_path: str, 
                 right_margin: int = 100, bottom_margin: int = 100, target_dh_size: Tuple[int, int] = (480, 480)):
    """
    将数字人视频叠加到背景视频的右下角（在叠加时直接缩放人物视频）
    
    Args:
        background_path: 背景视频路径
        digital_human_path: 数字人视频路径（带α通道，原始尺寸）
        output_path: 输出视频路径
        right_margin: 右边距（像素）
        bottom_margin: 下边距（像素）
        target_dh_size: 人物视频的目标尺寸 (width, height)，默认 480x480
    """
    print(f"正在合并视频: {os.path.basename(background_path)} + {os.path.basename(digital_human_path)}")
    
    try:
        # 获取视频信息
        bg_width, bg_height, bg_duration = get_video_info(background_path)
        dh_width, dh_height, dh_duration = get_video_info(digital_human_path)
        
        if bg_width is None or dh_width is None:
            raise Exception("无法读取视频信息")
        
        # 使用较短的时长
        min_duration = min(bg_duration, dh_duration) if bg_duration and dh_duration else None
        
        # 目标人物视频尺寸
        target_width, target_height = target_dh_size
        
        # 计算数字人视频的位置（右下角，使用目标尺寸）
        x_position = bg_width - target_width - right_margin
        y_position = bg_height - target_height - bottom_margin
        
        # 使用 ffmpeg 处理带 α 通道的视频叠加
        # 在叠加时直接缩放人物视频到目标尺寸，并保留 α 通道
        filter_complex = (
            f"[1:v]scale={target_width}:{target_height},format=rgba[ov];"
            f"[0:v][ov]overlay={x_position}:{y_position}:format=auto[v]"
        )
        
        cmd = [
            'ffmpeg', '-y',
            '-i', background_path,
            '-i', digital_human_path,
            '-filter_complex', filter_complex,
            '-map', '[v]',
            '-map', '0:a?',  # 使用背景视频的音频（如果存在）
            '-c:v', 'libx264',
            '-preset', 'medium',
            '-crf', '23',
            '-pix_fmt', 'yuv420p',
            '-c:a', 'aac',
            '-b:a', '192k',
        ]
        
        # 如果指定了时长，添加时长限制
        if min_duration:
            cmd.extend(['-t', str(min_duration)])
        
        cmd.append(output_path)
        
        # 运行 ffmpeg
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        
        print(f"视频合并完成: {os.path.basename(output_path)}")
        
    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.decode() if e.stderr else 'Unknown error'
        print(f"合并视频失败 (FFmpeg错误): {error_msg}")
        import traceback
        traceback.print_exc()
    except FileNotFoundError:
        raise Exception("FFmpeg 未找到，请确保已安装 FFmpeg 并在 PATH 中")
    except Exception as e:
        print(f"合并视频失败: {e}")
        import traceback
        traceback.print_exc()


def get_video_name_without_ext(video_path: str) -> str:
    """获取视频文件名（不含扩展名）"""
    return os.path.splitext(os.path.basename(video_path))[0]


def main():
    # 目录配置
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.join(script_dir, "all_video")
    background_dir = os.path.join(base_dir, "background")
    digital_human_dir = os.path.join(script_dir, "baidi_video_alphe")
    output_dir = os.path.join(script_dir, "baidi_video_megred")
    
    # 处理后视频的保存目录（不污染原始数据）
    processed_background_dir = os.path.join(base_dir, "processed_backgrounds")
    processed_digital_human_dir = os.path.join(base_dir, "processed_digital_humans")
    
    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)
    
    print("=" * 60)
    print("开始处理视频...")
    print("=" * 60)
    
    # 步骤1: 处理背景视频，统一尺寸为1080 × 1920
    print("\n步骤1: 处理背景视频（统一尺寸为1080 × 1920）...")
    processed_backgrounds = process_background_videos(background_dir, processed_background_dir)
    print(f"背景视频处理完成，共 {len(processed_backgrounds)} 个")
    
    # 步骤2: 获取数字人视频列表（直接使用原始视频，不处理）
    print("\n步骤2: 获取数字人视频列表...")
    if not os.path.exists(digital_human_dir):
        print(f"数字人视频目录不存在: {digital_human_dir}")
        sys.exit(1)
    
    digital_human_files = [f for f in os.listdir(digital_human_dir) 
                          if f.lower().endswith(('.mp4', '.avi', '.mov', '.mkv'))]
    processed_digital_humans = [os.path.join(digital_human_dir, f) for f in digital_human_files]
    print(f"找到数字人视频: {len(processed_digital_humans)} 个")
    
    if not processed_backgrounds:
        print("错误：没有找到背景视频")
        sys.exit(1)
    
    if not processed_digital_humans:
        print("错误：没有找到数字人视频")
        sys.exit(1)
    
    # 步骤3: 合并视频（在叠加时直接缩放人物视频到 480x480）
    print("\n步骤3: 合并视频（将数字人视频叠加到背景视频右下角，叠加时缩放至 480x480）...")
    merged_count = 0
    skipped_count = 0
    
    for dh_path in processed_digital_humans:
        # 获取数字人视频名称（不含扩展名）
        dh_name = get_video_name_without_ext(dh_path)
        
        # 随机选择一个背景视频
        bg_path = random.choice(processed_backgrounds)
        bg_name = get_video_name_without_ext(bg_path)
        
        # 生成输出文件名：使用数字人视频名称.mp4
        output_filename = f"{dh_name}.mp4"
        output_path = os.path.join(output_dir, output_filename)
        
        # 如果已存在，跳过
        if os.path.exists(output_path):
            print(f"合并视频已存在，跳过: {output_filename}")
            skipped_count += 1
            continue
        
        # 合并视频（在叠加时直接缩放人物视频到 480x480）
        print(f"使用背景: {bg_name}")
        merge_videos(bg_path, dh_path, output_path, right_margin=100, bottom_margin=100, target_dh_size=(480, 480))
        merged_count += 1
    
    print("\n" + "=" * 60)
    print(f"处理完成！")
    print(f"背景视频: {len(processed_backgrounds)} 个")
    print(f"数字人视频: {len(processed_digital_humans)} 个")
    print(f"新合并视频: {merged_count} 个")
    print(f"跳过视频: {skipped_count} 个")
    print(f"输出目录: {output_dir}")
    print("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n用户中断")
        sys.exit(1)
    except Exception as e:
        print(f"处理出错: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
