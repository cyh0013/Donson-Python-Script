#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频倒放拼接批量处理脚本

功能：
- 从 reverse_video_urls.txt 读取视频 URL 列表
- 下载每个视频到本地
- 截掉视频最后2秒
- 从倒数第二秒开始倒放，保持动作连贯性
- 循环拼接直到达到25秒
- 输出到 reverse_video 目录

使用方式：
  python reverse_video_batch.py
"""

import os
import sys
import subprocess
import tempfile
import requests
import time
from pathlib import Path
from urllib.parse import urlparse

# 不再需要 moviepy，完全使用 FFmpeg 处理


def download_video(url: str, save_path: str, max_retries: int = 3) -> bool:
    """
    下载视频文件
    
    Args:
        url: 视频 URL
        save_path: 保存路径
        max_retries: 最大重试次数
    
    Returns:
        是否下载成功（如果文件已存在也返回True）
    """
    # 如果文件已存在，直接返回成功，不重复下载
    if os.path.exists(save_path):
        file_size = os.path.getsize(save_path) / 1024 / 1024
        print(f"视频已存在，跳过下载: {save_path} ({file_size:.2f}MB)")
        return True
    
    print(f"正在下载视频: {url}")
    chunk_size = 1024 * 1024 * 10  # 10MB chunks
    timeout = 3600  # 1小时超时
    
    for retry in range(max_retries):
        try:
            response = requests.get(url, stream=True, timeout=timeout)
            if response.status_code != 200:
                print(f"下载失败 (状态码: {response.status_code})，重试 {retry + 1}/{max_retries}")
                if retry < max_retries - 1:
                    time.sleep(5)
                    continue
                return False
            
            total_size = int(response.headers.get('Content-Length', 0))
            downloaded_size = 0
            
            with open(save_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=chunk_size):
                    if chunk:
                        f.write(chunk)
                        downloaded_size += len(chunk)
                        if total_size > 0 and downloaded_size % (total_size // 10 + 1) == 0:
                            progress = (downloaded_size / total_size) * 100
                            print(f"下载进度: {progress:.1f}% ({downloaded_size / 1024 / 1024:.2f}MB / {total_size / 1024 / 1024:.2f}MB)")
            
            if total_size > 0 and os.path.getsize(save_path) != total_size:
                raise Exception(f"文件大小不匹配 (期望: {total_size}, 实际: {os.path.getsize(save_path)})")
            
            print(f"下载完成: {save_path} ({os.path.getsize(save_path) / 1024 / 1024:.2f}MB)")
            return True
            
        except Exception as e:
            print(f"下载出错 (重试 {retry + 1}/{max_retries}): {e}")
            if os.path.exists(save_path):
                os.remove(save_path)
            if retry < max_retries - 1:
                time.sleep(5)
                continue
            return False
    
    return False


def create_reversed_segment_with_ffmpeg(input_video_path: str, start_time: float, end_time: float, output_path: str) -> bool:
    """
    使用 ffmpeg 创建视频片段的倒放版本
    
    Args:
        input_video_path: 输入视频路径
        start_time: 开始时间（秒）
        end_time: 结束时间（秒）
        output_path: 输出路径
    
    Returns:
        是否成功
    """
    duration = end_time - start_time
    # 先检查输入视频是否有音频流
    check_cmd = [
        'ffprobe', '-v', 'error', '-select_streams', 'a:0',
        '-show_entries', 'stream=codec_type', '-of', 'default=noprint_wrappers=1:nokey=1',
        input_video_path
    ]
    
    has_audio = False
    try:
        result = subprocess.run(check_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if result.returncode == 0 and result.stdout.strip():
            has_audio = True
    except:
        pass
    
    # 构建 ffmpeg 命令
    cmd = [
        'ffmpeg', '-y',
        '-i', input_video_path,
        '-ss', str(start_time),
        '-t', str(duration),
        '-vf', 'reverse',
        '-c:v', 'libx264',
        '-preset', 'medium',
    ]
    
    # 如果有音频，添加音频倒放
    if has_audio:
        cmd.extend(['-af', 'areverse', '-c:a', 'aac'])
    else:
        # 如果没有音频，明确指定不包含音频
        cmd.append('-an')
    
    cmd.append(output_path)
    
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        return True
    except subprocess.CalledProcessError as e:
        print(f"FFmpeg 错误: {e.stderr.decode()[:500]}")
        return False
    except FileNotFoundError:
        raise Exception("FFmpeg 未找到，请确保已安装 FFmpeg 并在 PATH 中")


def process_video_with_reverse(input_video_path: str, target_duration: float = 25.0, output_dir: str = "reverse_video", start_time: float = 2.0, end_time: float = 8.0):
    """
    处理视频：使用第2秒到第8秒作为素材源，通过正放和倒放循环拼接至目标时长
    使用 FFmpeg 方式，参考视频倒放合并.py 的实现
    
    Args:
        input_video_path: 输入视频文件路径
        target_duration: 目标时长（秒），默认25秒
        output_dir: 输出目录
        start_time: 素材开始时间（秒），默认2秒
        end_time: 素材结束时间（秒），默认8秒
    """
    if not os.path.exists(input_video_path):
        raise FileNotFoundError(f"视频文件不存在: {input_video_path}")
    
    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)
    
    # 获取原文件名和扩展名
    input_path = Path(input_video_path)
    output_filename = input_path.name
    output_path = os.path.join(output_dir, output_filename)
    
    print(f"\n{'='*60}")
    print(f"正在处理视频: {input_video_path}")
    print(f"输出路径: {output_path}")
    
    # 计算素材片段时长
    segment_duration = end_time - start_time
    
    if segment_duration <= 0:
        raise ValueError(f"素材片段时长为0或负数")
    
    print(f"目标时长: {target_duration:.2f} 秒")
    print(f"素材时间段: {start_time:.2f}秒 到 {end_time:.2f}秒")
    print(f"素材片段时长: {segment_duration:.2f} 秒")
    
    # 如果素材片段已经满足目标时长，直接截取并输出
    if segment_duration >= target_duration:
        print(f"素材片段已满足目标时长，直接截取到 {target_duration:.2f} 秒")
        cmd_trim = [
            'ffmpeg', '-y',
            '-ss', str(start_time),
            '-i', input_video_path,
            '-t', str(target_duration),
            '-c', 'copy',
            '-an',
            output_path
        ]
        subprocess.run(cmd_trim, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"完成！输出文件: {output_path}")
        return
    
    # 创建临时目录
    temp_dir = tempfile.mkdtemp()
    segment_A = os.path.join(temp_dir, f"{input_path.stem}_segment_A.mp4")
    segment_A_reversed = os.path.join(temp_dir, f"{input_path.stem}_segment_A_reversed.mp4")
    temp_full = os.path.join(temp_dir, f"{input_path.stem}_temp_full.mp4")
    
    try:
        # === 步骤1: 提取 [start_time → end_time] 作为片段 A ===
        # 使用重新编码而不是 copy，确保帧率和时间戳正确
        print(f"✂️ 提取 {start_time:.2f}秒 到 {end_time:.2f}秒 作为片段 A ({segment_duration:.2f}秒)...")
        
        # 先获取帧率
        cmd_probe_fps = [
            'ffprobe',
            '-v', 'error',
            '-select_streams', 'v:0',
            '-show_entries', 'stream=r_frame_rate',
            '-of', 'csv=p=0',
            input_video_path
        ]
        result_fps = subprocess.run(cmd_probe_fps, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        try:
            r_frame_rate = result_fps.stdout.strip()
            fps_num, fps_den = map(int, r_frame_rate.split('/'))
            fps = fps_num / fps_den
        except Exception:
            print("⚠️ 无法解析帧率，使用默认 30 fps")
            fps = 30.0
        
        cmd_extract = [
            'ffmpeg', '-y',
            '-ss', str(start_time),
            '-i', input_video_path,
            '-t', str(segment_duration),
            '-c:v', 'libx264',
            '-pix_fmt', 'yuv420p',
            '-r', str(fps),
            '-g', str(int(fps)),
            '-preset', 'fast',
            '-crf', '20',
            '-an',
            '-avoid_negative_ts', 'make_zero',
            segment_A
        ]
        subprocess.run(
            cmd_extract,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        
        print(f"使用帧率: {fps:.2f} fps")
        
        # === 步骤2: 创建倒放片段 reverse(A) ===
        # 确保倒放片段有正确的帧率和时间戳
        print(f"🔄 创建倒放片段 reverse(A)...")
        cmd_reverse = [
            'ffmpeg', '-y',
            '-i', segment_A,
            '-vf', f'reverse,setpts=PTS-STARTPTS,fps={fps}',
            '-an',
            '-c:v', 'libx264',
            '-pix_fmt', 'yuv420p',
            '-r', str(fps),
            '-g', str(int(fps)),
            '-preset', 'fast',
            '-crf', '20',
            '-avoid_negative_ts', 'make_zero',
            segment_A_reversed
        ]
        subprocess.run(
            cmd_reverse,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        
        # === 步骤3: 计算需要多少个循环才能达到目标时长 ===
        # 每个循环：A(正放) + reverse(A)(倒放)
        # 第一次：A（正放）
        # 第二次：reverse(A)（倒放）
        # 第三次：A（正放）
        # 第四次：reverse(A)（倒放）
        # ...循环直到达到目标时长
        
        current_duration = 0.0
        segment_files = []
        cycle_count = 0
        is_forward = True  # True=正放, False=倒放
        
        # 第一次：正放片段A
        segment_files.append(segment_A)
        current_duration += segment_duration
        print(f"添加第1个片段（正放）: {segment_duration:.2f}秒，当前总时长: {current_duration:.2f}秒")
        is_forward = False  # 下一次是倒放
        
        # 循环添加倒放和正放片段
        while current_duration < target_duration:
            needed = target_duration - current_duration
            
            if is_forward:
                # 正放片段A
                if needed >= segment_duration:
                    segment_files.append(segment_A)
                    current_duration += segment_duration
                    print(f"添加正放片段: {segment_duration:.2f}秒，当前总时长: {current_duration:.2f}秒")
                else:
                    # 如果只需要部分，创建截取版本（重新编码确保时间戳正确）
                    segment_A_partial = os.path.join(temp_dir, f"segment_A_partial_{cycle_count}.mp4")
                    cmd_partial = [
                        'ffmpeg', '-y',
                        '-i', segment_A,
                        '-t', str(needed),
                        '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p',
                        '-r', str(fps),
                        '-g', str(int(fps)),
                        '-preset', 'fast',
                        '-crf', '20',
                        '-an',
                        '-avoid_negative_ts', 'make_zero',
                        segment_A_partial
                    ]
                    subprocess.run(cmd_partial, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    segment_files.append(segment_A_partial)
                    current_duration += needed
                    print(f"添加正放片段（部分）: {needed:.2f}秒，当前总时长: {current_duration:.2f}秒")
                    break
                is_forward = False  # 下一次是倒放
            else:
                # 倒放片段reverse(A)
                if needed >= segment_duration:
                    segment_files.append(segment_A_reversed)
                    current_duration += segment_duration
                    print(f"添加倒放片段: {segment_duration:.2f}秒，当前总时长: {current_duration:.2f}秒")
                else:
                    # 如果只需要部分，创建截取版本（重新编码确保时间戳正确）
                    segment_A_rev_partial = os.path.join(temp_dir, f"segment_A_rev_partial_{cycle_count}.mp4")
                    cmd_partial = [
                        'ffmpeg', '-y',
                        '-i', segment_A_reversed,
                        '-t', str(needed),
                        '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p',
                        '-r', str(fps),
                        '-g', str(int(fps)),
                        '-preset', 'fast',
                        '-crf', '20',
                        '-an',
                        '-avoid_negative_ts', 'make_zero',
                        segment_A_rev_partial
                    ]
                    subprocess.run(cmd_partial, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    segment_files.append(segment_A_rev_partial)
                    current_duration += needed
                    print(f"添加倒放片段（部分）: {needed:.2f}秒，当前总时长: {current_duration:.2f}秒")
                    break
                is_forward = True  # 下一次是正放
            
            cycle_count += 1
        
        print(f"需要 {len(segment_files)} 个片段，总时长约 {current_duration:.2f}秒")
        
        # === 步骤4: 使用 concat demuxer 拼接所有片段 ===
        concat_list = os.path.join(temp_dir, "concat_list.txt")
        with open(concat_list, 'w', encoding='utf-8') as f:
            for seg_file in segment_files:
                # 使用绝对路径，避免路径问题
                abs_path = os.path.abspath(seg_file).replace('\\', '/')
                f.write(f"file '{abs_path}'\n")
        
        # 使用 concat demuxer 拼接
        # 使用 vsync 确保帧同步，避免静止画面
        cmd_concat = [
            'ffmpeg', '-y',
            '-f', 'concat',
            '-safe', '0',
            '-i', concat_list,
            '-c:v', 'libx264',
            '-pix_fmt', 'yuv420p',
            '-r', str(fps),
            '-vsync', 'cfr',  # 恒定帧率模式
            '-g', str(int(fps)),
            '-crf', '20',
            '-preset', 'fast',
            '-an',
            '-avoid_negative_ts', 'make_zero',
            temp_full
        ]
        
        print(f"🔄 拼接 {len(segment_files)} 个片段...")
        subprocess.run(
            cmd_concat,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        
        # === 步骤5: 精确切片至目标时长 ===
        cmd_trim = [
            'ffmpeg', '-y',
            '-i', temp_full,
            '-t', str(target_duration),
            '-c:v', 'libx264',
            '-pix_fmt', 'yuv420p',
            '-r', str(fps),
            '-g', str(int(fps)),
            '-crf', '20',
            '-preset', 'fast',
            '-an',
            '-avoid_negative_ts', 'make_zero',
            output_path
        ]
        print(f"⏱️  截取前 {target_duration:.2f} 秒（精确控制）...")
        subprocess.run(
            cmd_trim,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        
        print(f"✅ 完成！输出: {output_path}")
        
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"FFmpeg 处理失败: {e}")
    except Exception as e:
        raise RuntimeError(f"处理视频时出错: {e}")
    finally:
        # 清理临时文件
        if os.path.exists(temp_dir):
            for file in os.listdir(temp_dir):
                try:
                    file_path = os.path.join(temp_dir, file)
                    if os.path.isfile(file_path):
                        os.remove(file_path)
                except:
                    pass
            try:
                os.rmdir(temp_dir)
            except:
                pass


def read_urls_from_file(file_path: str) -> list:
    """
    从文件中读取 URL 列表
    
    Args:
        file_path: 文件路径
    
    Returns:
        URL 列表
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在: {file_path}")
    
    urls = []
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):  # 忽略空行和注释
                urls.append(line)
    
    return urls


def get_filename_from_url(url: str) -> str:
    """
    从 URL 中提取文件名
    
    Args:
        url: 视频 URL
    
    Returns:
        文件名
    """
    parsed = urlparse(url)
    filename = os.path.basename(parsed.path)
    if not filename or '.' not in filename:
        # 如果没有扩展名，使用默认的 .mp4
        filename = f"video_{hash(url) % 100000}.mp4"
    return filename


def main():
    # 输入文件
    urls_file = "reverse_video_urls.txt"
    
    # 检查文件是否存在
    if not os.path.exists(urls_file):
        print(f"错误：找不到文件 {urls_file}")
        print(f"当前工作目录: {os.getcwd()}")
        print(f"请创建 {urls_file} 文件，每行一个视频 URL")
        sys.exit(1)
    
    # 读取 URL 列表
    print(f"正在读取 URL 列表: {urls_file}")
    urls = read_urls_from_file(urls_file)
    print(f"找到 {len(urls)} 个视频 URL")
    
    if not urls:
        print("没有找到有效的 URL，退出")
        sys.exit(0)
    
    # 创建下载目录
    download_dir = "downloads"
    os.makedirs(download_dir, exist_ok=True)
    
    # 创建输出目录
    output_dir = "reverse_video"
    os.makedirs(output_dir, exist_ok=True)
    
    # 处理每个视频
    success_count = 0
    fail_count = 0
    skip_count = 0
    
    for idx, url in enumerate(urls, 1):
        print(f"\n{'#'*60}")
        print(f"处理进度: {idx}/{len(urls)}")
        print(f"URL: {url}")
        print(f"{'#'*60}")
        
        try:
            # 获取文件名（与URL中的文件名保持一致）
            filename = get_filename_from_url(url)
            output_path = os.path.join(output_dir, filename)
            
            # 检查输出文件是否已存在
            if os.path.exists(output_path):
                print(f"输出文件已存在，跳过处理: {output_path}")
                skip_count += 1
                continue
            
            download_path = os.path.join(download_dir, filename)
            
            # 下载视频
            if not download_video(url, download_path):
                print(f"下载失败，跳过: {url}")
                fail_count += 1
                continue
            
            # 处理视频
            process_video_with_reverse(
                download_path,
                target_duration=25.0,
                output_dir=output_dir,
                start_time=2.0,
                end_time=8.0
            )
            
            success_count += 1
            
        except Exception as e:
            print(f"处理视频时出错: {e}")
            import traceback
            traceback.print_exc()
            fail_count += 1
    
    # 输出统计信息
    print(f"\n{'='*60}")
    print(f"处理完成！")
    print(f"成功: {success_count} 个")
    print(f"跳过: {skip_count} 个（文件已存在）")
    print(f"失败: {fail_count} 个")
    print(f"总计: {len(urls)} 个")
    print(f"{'='*60}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n用户中断")
        sys.exit(1)
    except Exception as e:
        print(f"程序出错: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

