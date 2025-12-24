#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
音色相似度检测脚本

功能：
1. 读取 Excel 文件"平台情感语种效果检验.xlsx"
2. 对每一行，匹配输入音频文件和 cloned_voice 文件夹中的输出音频文件
3. 使用 SpeechBrain 计算声纹相似度
4. 将结果写入 Excel 的"声纹相似度"列

使用方法：
    python voice_similarity_check.py
    python voice_similarity_check.py --force  # 强制重新计算所有行
    python voice_similarity_check.py --excel 其他文件.xlsx  # 指定 Excel 文件
"""

import argparse
import logging
import os
import sys
import warnings
from pathlib import Path
from typing import Optional, Tuple

import pandas as pd
from openpyxl import load_workbook
from speechbrain.inference.speaker import SpeakerRecognition

# 抑制 SpeechBrain 的弃用警告
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Excel 文件路径
EXCEL_PATH = "平台情感语种效果检验.xlsx"
CLONED_VOICE_DIR = "cloned_voice"

# 预训练模型路径
PRETRAINED_MODEL = "speechbrain/spkrec-ecapa-voxceleb"
SAVEDIR = "pretrained_models/spkrec-ecapa-voxceleb"


def find_output_audio_file(output_audio_link: str, cloned_voice_dir: Path) -> Optional[Path]:
    """
    根据输出音频链接找到对应的本地文件
    
    Args:
        output_audio_link: Excel 中的输出音频链接（可能是 URL 或文件名）
        cloned_voice_dir: cloned_voice 文件夹路径
        
    Returns:
        找到的文件路径，如果未找到则返回 None
    """
    if not output_audio_link or pd.isna(output_audio_link):
        return None
    
    output_audio_link = str(output_audio_link).strip()
    
    # 如果是 URL，提取文件名
    if "http" in output_audio_link or "/" in output_audio_link:
        # 从 URL 中提取文件名
        filename = os.path.basename(output_audio_link)
    else:
        filename = output_audio_link
    
    # 移除可能的查询参数
    filename = filename.split("?")[0].split("#")[0]
    
    # 在 cloned_voice 目录中查找文件（精确匹配）
    file_path = cloned_voice_dir / filename
    if file_path.exists() and file_path.is_file():
        logger.debug(f"找到输出音频文件（精确匹配）: {file_path}")
        return file_path
    
    # 如果直接匹配失败，尝试模糊匹配（文件名包含关键部分）
    # 例如：如果链接是 "d4128a17a3b449a8999c...audio.mp3"，查找包含 "d4128a17a3b449a8999c" 的文件
    if "_audio.mp3" in filename or ".mp3" in filename:
        # 提取关键部分（通常是文件名前缀）
        key_part = filename.replace("_audio.mp3", "").replace(".mp3", "").strip()
        
        # 如果 key_part 是长字符串（可能是哈希值），取前 20 个字符进行匹配
        if len(key_part) > 20:
            key_part = key_part[:20]
        
        if len(key_part) >= 8:  # 至少 8 个字符才进行模糊匹配
            for file in cloned_voice_dir.glob("*.mp3"):
                if key_part in file.name:
                    logger.info(f"模糊匹配成功: {filename} -> {file.name}")
                    return file
    
    # 尝试匹配 minimax 和 eleventlab 格式的文件名
    # 例如：minimax_mandarin_普通话女青年_1764643809095.mp3
    # 或者：eleventlab_mandarin_普通话女青年.mp3
    if "minimax_" in filename.lower() or "eleventlab_" in filename.lower():
        # 提取关键信息进行匹配
        parts = filename.replace(".mp3", "").split("_")
        if len(parts) >= 2:
            # 尝试匹配平台_语种_声线名的格式
            for file in cloned_voice_dir.glob("*.mp3"):
                file_parts = file.stem.split("_")
                if len(file_parts) >= 3:
                    # 匹配平台和语种
                    if parts[0].lower() in file.name.lower() and parts[1].lower() in file.name.lower():
                        logger.info(f"格式匹配成功: {filename} -> {file.name}")
                        return file
    
    logger.warning(f"未找到输出音频文件: {filename}")
    return None


def find_input_audio_file(input_audio_file: str, search_dirs: list[Path] = None) -> Optional[Path]:
    """
    根据输入音频文件名找到对应的本地文件
    
    Args:
        input_audio_file: Excel 中的输入音频文件名（如 "普通话女青年.wav"）
        search_dirs: 搜索目录列表，如果为 None 则搜索当前目录和常见位置
        
    Returns:
        找到的文件路径，如果未找到则返回 None
    """
    if not input_audio_file or pd.isna(input_audio_file):
        return None
    
    filename = str(input_audio_file).strip()
    
    # 默认搜索目录：当前目录、父目录、常见位置
    if search_dirs is None:
        search_dirs = [
            Path.cwd(),  # 当前工作目录
            Path.cwd().parent,  # 父目录
            Path("/data/speechbrain"),  # 如果脚本在 speechbrain 目录
            Path("/data"),  # data 目录
        ]
    
    # 去重搜索目录
    search_dirs = list(dict.fromkeys(search_dirs))  # 保持顺序的去重
    
    # 在所有搜索目录中查找
    for search_dir in search_dirs:
        if not search_dir.exists():
            logger.debug(f"搜索目录不存在，跳过: {search_dir}")
            continue
        
        # 直接匹配
        file_path = search_dir / filename
        if file_path.exists() and file_path.is_file():
            logger.info(f"找到输入音频文件: {file_path}")
            return file_path
        
        # 尝试添加 .wav 扩展名
        if not filename.endswith((".wav", ".mp3", ".m4a")):
            file_path = search_dir / f"{filename}.wav"
            if file_path.exists() and file_path.is_file():
                logger.info(f"找到输入音频文件（添加扩展名）: {file_path}")
                return file_path
    
    # 列出搜索目录中的文件（用于调试）
    logger.warning(f"未找到输入音频文件: {filename}")
    logger.warning(f"已搜索目录: {[str(d) for d in search_dirs]}")
    for search_dir in search_dirs:
        if search_dir.exists():
            try:
                audio_files = list(search_dir.glob("*.wav")) + list(search_dir.glob("*.mp3"))
                if audio_files:
                    logger.warning(f"  {search_dir} 中的音频文件: {[f.name for f in audio_files[:5]]}")
            except Exception as e:
                logger.debug(f"  无法列出 {search_dir} 中的文件: {e}")
    
    return None


def calculate_similarity(
    verification: SpeakerRecognition,
    input_audio_path: Path,
    output_audio_path: Path,
) -> Tuple[bool, float]:
    """
    计算两个音频文件的声纹相似度
    
    Args:
        verification: SpeechBrain SpeakerRecognition 实例
        input_audio_path: 输入音频文件路径
        output_audio_path: 输出音频文件路径
        
    Returns:
        (prediction, score) 元组
        - prediction: True 表示相似，False 表示不相似
        - score: 相似度分数（0-1 之间）
    """
    try:
        score, prediction = verification.verify_files(
            str(input_audio_path),
            str(output_audio_path),
        )
        return bool(prediction.item()), float(score.item())
    except Exception as e:
        logger.error(f"计算相似度失败: {input_audio_path} vs {output_audio_path}, 错误: {e}")
        return False, 0.0


def process_excel(excel_path: str, cloned_voice_dir: str, input_audio_dir: str = None, force: bool = False) -> None:
    """
    处理 Excel 文件，计算声纹相似度并写回
    
    Args:
        excel_path: Excel 文件路径
        cloned_voice_dir: cloned_voice 文件夹路径
    """
    # 读取 Excel
    logger.info(f"读取 Excel 文件: {excel_path}")
    df = pd.read_excel(excel_path)
    
    logger.info(f"Excel 列名: {df.columns.tolist()}")
    logger.info(f"总行数: {len(df)}")
    
    # 确定列名（根据实际 Excel 结构调整）
    # 根据图片描述，可能的列名：
    # - 输入音频文件
    # - 输出音频链接
    # - 声纹相似度
    
    input_audio_col = None
    output_audio_col = None
    similarity_col = None
    
    # 尝试匹配列名（优先匹配包含"文件"的列）
    # 第一轮：优先匹配包含"文件"的列
    for col in df.columns:
        col_str = str(col)
        col_lower = col_str.lower()
        
        # 输入音频文件列匹配（优先匹配包含"文件"的列）
        if not input_audio_col and "文件" in col_str:
            if any(keyword in col_str for keyword in ["输入音频", "input audio"]):
                input_audio_col = col
        
        # 输出音频文件列匹配（优先匹配包含"文件"的列）
        if not output_audio_col and "文件" in col_str:
            if any(keyword in col_str for keyword in ["输出音频", "output audio", "demo_audio", "demo audio"]):
                output_audio_col = col
        
        # 声纹相似度列匹配
        if not similarity_col:
            if any(keyword in col_str for keyword in ["声纹相似度", "相似度", "similarity", "voice similarity"]):
                similarity_col = col
    
    # 第二轮：如果没有找到包含"文件"的列，再尝试其他匹配
    if not input_audio_col:
        for col in df.columns:
            col_str = str(col)
            col_lower = col_str.lower()
            if any(keyword in col_str for keyword in ["输入音频文件", "input audio", "origin"]):
                input_audio_col = col
                break
            elif "input" in col_lower and "audio" in col_lower:
                input_audio_col = col
                break
    
    if not output_audio_col:
        for col in df.columns:
            col_str = str(col)
            col_lower = col_str.lower()
            if any(keyword in col_str for keyword in ["输出音频链接", "输出音频", "output audio", "demo_audio", "demo audio"]):
                output_audio_col = col
                break
            elif "output" in col_lower and "audio" in col_lower:
                output_audio_col = col
                break
            elif "链接" in col_str and ("音频" in col_str or "audio" in col_lower):
                output_audio_col = col
                break
    
    if not input_audio_col:
        logger.error("未找到输入音频文件列，请检查 Excel 文件")
        logger.info(f"可用列: {df.columns.tolist()}")
        return
    
    if not output_audio_col:
        logger.error("未找到输出音频链接列，请检查 Excel 文件")
        logger.info(f"可用列: {df.columns.tolist()}")
        return
    
    logger.info(f"输入音频列: {input_audio_col}")
    logger.info(f"输出音频列: {output_audio_col}")
    logger.info(f"相似度列: {similarity_col}")
    
    # 显示前几行数据用于调试
    logger.info("前3行数据预览:")
    for idx in range(min(3, len(df))):
        row = df.iloc[idx]
        logger.info(
            f"  第 {idx + 1} 行: "
            f"输入音频={row.get(input_audio_col)}, "
            f"输出音频={row.get(output_audio_col)}, "
            f"相似度={row.get(similarity_col, '')}"
        )
    
    # 如果相似度列不存在，创建它
    if not similarity_col:
        similarity_col = "声纹相似度"
        df[similarity_col] = ""
        logger.info(f"创建新列: {similarity_col}")
    
    # 初始化 SpeechBrain
    logger.info("初始化 SpeechBrain SpeakerRecognition...")
    verification = SpeakerRecognition.from_hparams(
        source=PRETRAINED_MODEL,
        savedir=SAVEDIR,
    )
    logger.info("SpeechBrain 初始化完成")
    
    # 准备 cloned_voice 目录
    cloned_voice_path = Path(cloned_voice_dir)
    if not cloned_voice_path.exists():
        logger.error(f"cloned_voice 目录不存在: {cloned_voice_dir}")
        return
    
    # 准备输入音频搜索目录
    excel_file_path = Path(excel_path)
    if input_audio_dir:
        input_search_dirs = [Path(input_audio_dir)]
    else:
        # 默认搜索：Excel 文件所在目录、当前目录、父目录等
        input_search_dirs = [
            excel_file_path.parent,  # Excel 文件所在目录
            Path.cwd(),  # 当前工作目录
            excel_file_path.parent.parent,  # Excel 文件的父目录的父目录
            Path("/data/speechbrain"),  # 如果脚本在 speechbrain 目录
        ]
    
    logger.info(f"输入音频搜索目录: {[str(d) for d in input_search_dirs]}")
    logger.info(f"输出音频目录: {cloned_voice_path}")
    
    # 处理每一行
    processed_count = 0
    success_count = 0
    skipped_count = 0
    
    for idx, row in df.iterrows():
        input_audio_file = row.get(input_audio_col)
        output_audio_link = row.get(output_audio_col)
        existing_similarity = row.get(similarity_col, "")
        
        # 跳过空值
        if pd.isna(input_audio_file) or pd.isna(output_audio_link):
            logger.debug(f"第 {idx + 1} 行：输入或输出音频为空，跳过")
            logger.debug(f"  输入音频: {input_audio_file}, 输出音频: {output_audio_link}")
            skipped_count += 1
            continue
        
        # 如果相似度列已有值，可以选择跳过（除非 force=True）
        # 注意：pd.isna() 会正确处理 nan 值
        if not force:
            if not pd.isna(existing_similarity):
                similarity_str = str(existing_similarity).strip()
                if similarity_str and similarity_str.lower() not in ["nan", "none", ""]:
                    logger.debug(f"第 {idx + 1} 行：相似度已存在 ({existing_similarity})，跳过")
                    skipped_count += 1
                    continue
        
        # 查找文件
        logger.info(f"第 {idx + 1}/{len(df)} 行：查找文件...")
        logger.info(f"  输入音频文件名: {input_audio_file}")
        logger.info(f"  输出音频文件名: {output_audio_link}")
        
        input_path = find_input_audio_file(str(input_audio_file), input_search_dirs)
        output_path = find_output_audio_file(str(output_audio_link), cloned_voice_path)
        
        if not input_path:
            logger.warning(f"第 {idx + 1} 行：未找到输入音频文件: {input_audio_file}")
            logger.warning(f"  搜索目录: {[str(d) for d in input_search_dirs]}")
            skipped_count += 1
            continue
        
        if not output_path:
            logger.warning(f"第 {idx + 1} 行：未找到输出音频文件: {output_audio_link}")
            logger.warning(f"  搜索目录: {cloned_voice_path}")
            skipped_count += 1
            continue
        
        # 计算相似度
        logger.info(
            f"第 {idx + 1}/{len(df)} 行：计算相似度 "
            f"{input_path.name} vs {output_path.name}"
        )
        
        prediction, score = calculate_similarity(verification, input_path, output_path)
        
        # 格式化结果：prediction (score)
        # 例如：True (0.6542) 或 False (0.1234)
        result_str = f"{prediction} ({score:.4f})"
        
        # 写入 DataFrame
        df.at[idx, similarity_col] = result_str
        
        processed_count += 1
        if prediction:
            success_count += 1
        
        logger.info(
            f"第 {idx + 1} 行完成：prediction={prediction}, score={score:.4f}"
        )
    
    # 保存结果
    logger.info(
        f"处理完成：共处理 {processed_count} 条，跳过 {skipped_count} 条，"
        f"相似 {success_count} 条，不相似 {processed_count - success_count} 条"
    )
    logger.info(f"保存结果到: {excel_path}")
    
    # 方法1：使用 pandas 直接保存（推荐，更简单可靠）
    try:
        # 确保相似度列存在
        if similarity_col not in df.columns:
            df[similarity_col] = ""
        
        # 使用 pandas 保存，保留其他列
        df.to_excel(excel_path, index=False, engine="openpyxl")
        logger.info("使用 pandas 保存完成 ✅")
    except Exception as e:
        logger.warning(f"使用 pandas 保存失败: {e}，尝试使用 openpyxl 直接写入")
        
        # 方法2：使用 openpyxl 直接写入（备用方案）
        try:
            wb = load_workbook(excel_path)
            ws = wb.active
            
            # 找到相似度列的索引（在表头中查找）
            similarity_col_idx = None
            for col_idx in range(1, ws.max_column + 1):
                header_value = ws.cell(row=1, column=col_idx).value
                if header_value == similarity_col:
                    similarity_col_idx = col_idx
                    break
            
            # 如果列不存在，添加到最后一列
            if similarity_col_idx is None:
                similarity_col_idx = ws.max_column + 1
                ws.cell(row=1, column=similarity_col_idx, value=similarity_col)
                logger.info(f"添加新列 '{similarity_col}' 到第 {similarity_col_idx} 列")
            
            # 写入数据
            for idx, row_data in df.iterrows():
                value = row_data.get(similarity_col, "")
                # Excel 行号 = DataFrame 索引 + 2（第1行是表头，第2行开始是数据）
                excel_row = idx + 2
                ws.cell(row=excel_row, column=similarity_col_idx, value=value)
            
            wb.save(excel_path)
            logger.info("使用 openpyxl 保存完成 ✅")
        except Exception as e2:
            logger.error(f"使用 openpyxl 保存也失败: {e2}")
            raise
    
    # 验证保存结果
    logger.info("验证保存结果...")
    try:
        df_verify = pd.read_excel(excel_path)
        if similarity_col in df_verify.columns:
            non_empty_count = df_verify[similarity_col].notna().sum()
            logger.info(f"验证成功：Excel 中 '{similarity_col}' 列有 {non_empty_count} 个非空值")
        else:
            logger.warning(f"验证失败：Excel 中未找到 '{similarity_col}' 列")
    except Exception as e:
        logger.warning(f"验证保存结果时出错: {e}")


def main() -> None:
    """主函数"""
    parser = argparse.ArgumentParser(
        description="音色相似度检测脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--excel",
        type=str,
        default=EXCEL_PATH,
        help=f"Excel 文件路径（默认: {EXCEL_PATH}）",
    )
    parser.add_argument(
        "--cloned-voice-dir",
        type=str,
        default=CLONED_VOICE_DIR,
        help=f"cloned_voice 文件夹路径（默认: {CLONED_VOICE_DIR}）",
    )
    parser.add_argument(
        "--input-audio-dir",
        type=str,
        default=None,
        help="输入音频文件所在目录（默认：自动搜索 Excel 文件所在目录）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="强制重新计算所有行的相似度（即使已有值）",
    )
    
    args = parser.parse_args()
    
    excel_path = Path(args.excel)
    cloned_voice_dir = Path(args.cloned_voice_dir)
    
    if not excel_path.exists():
        logger.error(f"Excel 文件不存在: {excel_path}")
        sys.exit(1)
    
    if not cloned_voice_dir.exists():
        logger.error(f"cloned_voice 目录不存在: {cloned_voice_dir}")
        sys.exit(1)
    
    process_excel(
        str(excel_path),
        str(cloned_voice_dir),
        input_audio_dir=args.input_audio_dir,
        force=args.force,
    )


if __name__ == "__main__":
    main()

