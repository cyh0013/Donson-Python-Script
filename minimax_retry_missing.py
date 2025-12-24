#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
检查并重跑缺失的 MiniMax 音频文件

功能：
1. 检查 minimax_output 文件夹中已存在的文件
2. 对比 TARGET_TEXTS 列表，找出缺失的台词
3. 重跑缺失的任务
"""

import logging
import os
import re
from typing import List, Set

from minimax_voice_simple_batch import (
    TARGET_TEXTS,
    OUTPUT_DIR,
    run_batch,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def normalize_text_for_filename(text: str) -> str:
    """
    将文本转换为文件名格式（与 clone_voice_with_text 中的逻辑一致）
    注意：原始逻辑直接使用 task.text[:30]，保留拼音标注
    """
    # 生成安全的文件名（使用文本的前30个字符，去除特殊字符）
    # 与原始逻辑保持一致：只保留特定字符，其他替换为下划线
    safe_text = "".join(
        c if c.isalnum() or c in ("，", "。", "、", "？", "！", "；", "：") 
        else "_" 
        for c in text[:30]
    )
    return safe_text


def get_existing_files() -> Set[str]:
    """
    获取已存在的音频文件，返回文件名中的文本标识集合
    """
    if not os.path.exists(OUTPUT_DIR):
        return set()
    
    existing = set()
    files = os.listdir(OUTPUT_DIR)
    
    for filename in files:
        if not filename.endswith('.mp3'):
            continue
        
        # 文件名格式：mandarinfemaleyouth_{safe_text}_{timestamp}.mp3
        # 提取 safe_text 部分
        parts = filename.replace('.mp3', '').split('_')
        if len(parts) >= 2:
            # 跳过前缀和时间戳，提取中间的文本部分
            # 由于文件名可能包含多个下划线，我们需要找到时间戳（通常是数字）
            # 简单方法：找到最后一个数字部分作为时间戳，之前的部分作为文本
            text_parts = []
            for part in parts[1:]:  # 跳过第一个部分（mandarinfemaleyouth）
                if part.isdigit() and len(part) > 10:  # 时间戳通常是13位数字
                    break
                text_parts.append(part)
            if text_parts:
                text_key = '_'.join(text_parts)
                existing.add(text_key)
    
    return existing


def find_missing_texts() -> List[str]:
    """
    找出缺失的台词文本
    """
    existing = get_existing_files()
    missing = []
    
    logger.info(f"已存在文件数量: {len(existing)}")
    logger.info(f"目标台词总数: {len(TARGET_TEXTS)}")
    
    for text in TARGET_TEXTS:
        normalized = normalize_text_for_filename(text)
        # 检查是否有匹配的文件
        # 使用更宽松的匹配：检查关键字符是否都在文件名中
        found = False
        
        # 提取文本中的关键汉字（去除拼音和标点）
        key_chars = re.sub(r'[\(（][^)）]+[\)）]', '', text)  # 移除拼音
        key_chars = re.sub(r'[^\u4e00-\u9fa5]', '', key_chars)  # 只保留汉字
        key_chars = key_chars[:10]  # 取前10个汉字作为关键标识
        
        for existing_key in existing:
            # 检查关键汉字是否都在文件名中
            if key_chars and all(char in existing_key for char in key_chars):
                found = True
                break
            # 也检查 normalized 的部分匹配
            if normalized and (normalized[:15] in existing_key or existing_key[:15] in normalized):
                found = True
                break
        
        if not found:
            missing.append(text)
            logger.info(f"缺失: {text[:60]}...")
    
    return missing


def main():
    logger.info("开始检查缺失的音频文件...")
    missing_texts = find_missing_texts()
    
    if not missing_texts:
        logger.info("✓ 所有音频文件都已生成，无需重跑")
        return
    
    logger.info(f"\n找到 {len(missing_texts)} 条缺失的台词，开始重跑...")
    logger.info("=" * 60)
    
    # 重跑缺失的任务
    run_batch(
        texts=missing_texts,
        use_mandarin=True,  # 使用普通话女青年
        limit=None,  # 处理所有缺失的任务
    )
    
    logger.info("\n" + "=" * 60)
    logger.info("重跑完成！")


if __name__ == "__main__":
    main()

