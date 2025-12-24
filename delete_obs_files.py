#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
读取'删除数字人素材v1.1跑批.xlsx'，获取每行的 digital_id，
并根据指令 wi/wv/tv 删除对应 OBS 目录下的文件。

用法：
  python delete_obs_files.py wi --excel "删除数字人素材v1.1跑批.xlsx"
  python delete_obs_files.py wv --excel "删除数字人素材v1.1跑批.xlsx"
  python delete_obs_files.py tv --excel "删除数字人素材v1.1跑批.xlsx"

说明：
- wi: 删除 staging_white_image 目录下的文件（jpg格式）
- wv: 删除 staging_white_video 目录下的文件（mp4格式）
- tv: 删除 staging_transp_video 目录下的文件（mp4格式）
"""

import argparse
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional, Tuple

import pandas as pd
from obs import ObsClient


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('batch_process.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


# OBS 配置（与 batch_processor 保持一致）
OBS_AK = "SFDDLWTCP3BEQUP0JPIK"
OBS_SK = "HGqOMwVce3sa0U0fjidtuKLPeKinxzfLFSuBUvYh"
OBS_BUCKET = "mip-spider"
OBS_SERVER = 'https://obs.cn-south-1.myhuaweicloud.com'
OBS_DOMAIN = "https://mip-spider.obs.cn-south-1.myhuaweicloud.com"

# 目录和文件扩展名映射
OBS_DIRS = {
    'wi': 'staging_white_image',
    'wv': 'staging_white_video',
    'tv': 'staging_transp_video'
}

FILE_EXTENSIONS = {
    'wi': 'jpg',
    'wv': 'mp4',
    'tv': 'mp4'
}


def safe_str(v) -> str:
    if v is None:
        return ''
    if isinstance(v, float) and math.isnan(v):
        return ''
    return str(v).strip()


def delete_one(obs: ObsClient, api_type: str, digital_id: str) -> Tuple[bool, str]:
    """
    删除单个文件
    
    Returns:
        (success: bool, message: str)
    """
    digital_id = safe_str(digital_id)
    if not digital_id:
        return False, "digital_id 为空"
    
    obs_dir = OBS_DIRS.get(api_type)
    file_ext = FILE_EXTENSIONS.get(api_type)
    
    if not obs_dir or not file_ext:
        return False, f"不支持的接口类型: {api_type}"
    
    object_key = f"{obs_dir}/{digital_id}.{file_ext}"
    
    try:
        # 先检查文件是否存在
        head_result = obs.headObject(OBS_BUCKET, object_key)
        if head_result.status >= 300:
            return False, f"文件不存在: {object_key}"
        
        # 删除文件
        delete_result = obs.deleteObject(OBS_BUCKET, object_key)
        if delete_result.status < 300:
            logger.info(f"删除成功: {OBS_DOMAIN}/{object_key}")
            return True, f"删除成功: {object_key}"
        else:
            error_msg = f"删除失败: {delete_result.errorMessage}"
            logger.error(f"{object_key} - {error_msg}")
            return False, error_msg
            
    except Exception as e:
        error_msg = f"删除异常: {e}"
        logger.error(f"{object_key} - {error_msg}")
        return False, error_msg


def process(excel_path: str, api_type: str, workers: int = 8):
    """
    处理删除任务
    
    Args:
        excel_path: Excel文件路径
        api_type: 接口类型 (wi/wv/tv)
        workers: 并发线程数
    """
    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Excel 不存在: {excel_path}")
    
    if api_type not in OBS_DIRS:
        raise ValueError(f"不支持的接口类型: {api_type}，支持的类型: {list(OBS_DIRS.keys())}")
    
    df = pd.read_excel(excel_path)
    if 'digital_id' not in df.columns:
        raise ValueError('Excel 需包含列: digital_id')
    
    obs = ObsClient(access_key_id=OBS_AK, secret_access_key=OBS_SK, server=OBS_SERVER)
    obs_dir = OBS_DIRS[api_type]
    file_ext = FILE_EXTENSIONS[api_type]
    
    logger.info(f"开始处理 {api_type} 类型的删除任务")
    logger.info(f"目标目录: {obs_dir}")
    logger.info(f"文件扩展名: {file_ext}")
    logger.info(f"共 {len(df)} 行数据")
    
    try:
        success_count = 0
        fail_count = 0
        not_found_count = 0
        
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = []
            for _, row in df.iterrows():
                digital_id = safe_str(row.get('digital_id'))
                if not digital_id:
                    logger.warning(f"跳过空 digital_id 的行")
                    continue
                futures.append(executor.submit(delete_one, obs, api_type, digital_id))
            
            total = len(futures)
            logger.info(f"共提交 {total} 个删除任务")
            
            for i, future in enumerate(as_completed(futures), 1):
                success, message = future.result()
                if success:
                    success_count += 1
                elif "不存在" in message:
                    not_found_count += 1
                else:
                    fail_count += 1
                
                if i % 20 == 0 or i == total:
                    logger.info(f"进度: {i}/{total} | 成功: {success_count} | 失败: {fail_count} | 不存在: {not_found_count}")
        
        logger.info("=" * 60)
        logger.info(f"删除任务完成")
        logger.info(f"总计: {total}")
        logger.info(f"成功: {success_count}")
        logger.info(f"失败: {fail_count}")
        logger.info(f"不存在: {not_found_count}")
        logger.info("=" * 60)
        
    finally:
        try:
            obs.close()
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(
        description='根据 Excel 中的 digital_id 删除 OBS 对应目录下的文件',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python delete_obs_files.py wi --excel "删除数字人素材v1.1跑批.xlsx"
  python delete_obs_files.py wv --excel "删除数字人素材v1.1跑批.xlsx" --workers 10
  python delete_obs_files.py tv --excel "删除数字人素材v1.1跑批.xlsx"
        """
    )
    parser.add_argument(
        'api_type',
        choices=['wi', 'wv', 'tv'],
        help='接口类型: wi(删除staging_white_image), wv(删除staging_white_video), tv(删除staging_transp_video)'
    )
    parser.add_argument(
        '--excel',
        default='删除数字人素材v1.1跑批.xlsx',
        help='Excel 文件路径（默认: 删除数字人素材v1.1跑批.xlsx）'
    )
    parser.add_argument(
        '--workers',
        type=int,
        default=8,
        help='并发线程数（默认: 8）'
    )
    
    args = parser.parse_args()
    
    try:
        process(args.excel, args.api_type, args.workers)
    except Exception as e:
        logger.error(f"执行失败: {e}")
        raise


if __name__ == '__main__':
    main()



