#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
读取模特数字人素材v1.1跑批.xlsx，每行取 white_bg_video_url 下载，
并以 digital_id 命名上传到 OBS 的 staging_white_image 目录。

用法：
  python upload_white_video_to_white_image_dir.py \
    --excel "模特数字人素材v1.1跑批.xlsx" \
    --workers 8

注意：
- 若对象已存在则跳过（按 digital_id.* 判断）。
- 默认保存扩展名沿用 URL（无法解析时使用 mp4）。
"""

import argparse
import logging
import math
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

import pandas as pd
from obs import ObsClient

# 复用 batch_processor 中的无代理会话策略
try:
    from batch_processor import create_session
except Exception:
    # 兜底的无代理 requests 会话
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    def create_session():
        s = requests.Session()
        s.proxies = {'http': None, 'https': None}
        retry_strategy = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
        adapter = HTTPAdapter(max_retries=retry_strategy)
        s.mount('http://', adapter)
        s.mount('https://', adapter)
        return s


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
OBS_DIR = 'staging_white_image'


def safe_str(v) -> str:
    if v is None:
        return ''
    if isinstance(v, float) and math.isnan(v):
        return ''
    return str(v).strip()


def extract_ext_from_url(url: str, default_ext: str = 'mp4') -> str:
    try:
        part = url.split('?')[0]
        if '.' in part:
            ext = part.rsplit('.', 1)[-1].lower()
            if 1 <= len(ext) <= 5:
                return ext
        return default_ext
    except Exception:
        return default_ext


def head_exists(obs: ObsClient, key: str) -> bool:
    try:
        r = obs.headObject(OBS_BUCKET, key)
        return r.status < 300
    except Exception:
        return False


def upload_one(obs: ObsClient, session, digital_id: str, file_url: str) -> Optional[str]:
    digital_id = safe_str(digital_id)
    file_url = safe_str(file_url)
    if not digital_id or not file_url:
        return None

    ext = extract_ext_from_url(file_url, 'png')
    object_key = f"{OBS_DIR}/{digital_id}.{ext}"

    if head_exists(obs, object_key):
        logger.info(f"已存在，跳过: {OBS_DOMAIN}/{object_key}")
        return f"{OBS_DOMAIN}/{object_key}"

    try:
        resp = session.get(file_url, timeout=300)
        resp.raise_for_status()
        with tempfile.NamedTemporaryFile(delete=False, suffix=f'.{ext}') as tf:
            tf.write(resp.content)
            tmp_path = tf.name
        try:
            put = obs.putFile(bucketName=OBS_BUCKET, objectKey=object_key, file_path=tmp_path)
            if put.status < 300:
                url = f"{OBS_DOMAIN}/{object_key}"
                logger.info(f"上传成功: {url}")
                return url
            else:
                logger.error(f"上传失败: {put.errorMessage}")
                return None
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
    except Exception as e:
        logger.error(f"下载或上传异常 digital_id={digital_id}: {e}")
        return None


def process(excel_path: str, workers: int = 8):
    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Excel 不存在: {excel_path}")

    df = pd.read_excel(excel_path)
    if 'digital_id' not in df.columns or 'white_bg_video_url' not in df.columns:
        raise ValueError('Excel 需包含列: digital_id, white_bg_video_url')

    session = create_session()
    obs = ObsClient(access_key_id=OBS_AK, secret_access_key=OBS_SK, server=OBS_SERVER)

    try:
        tasks = []
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for _, row in df.iterrows():
                digital_id = safe_str(row.get('digital_id'))
                url = safe_str(row.get('white_bg_image_url'))
                if not digital_id or not url:
                    continue
                tasks.append(ex.submit(upload_one, obs, session, digital_id, url))

            done_cnt = 0
            for fut in as_completed(tasks):
                _ = fut.result()
                done_cnt += 1
                if done_cnt % 20 == 0:
                    logger.info(f"进度: {done_cnt}/{len(tasks)}")
    finally:
        try:
            obs.close()
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(description='下载 white_bg_video_url 并上传到 OBS/staging_white_image')
    parser.add_argument('--excel', default='模特数字人素材v1.1跑批.xlsx', help='Excel 文件路径')
    parser.add_argument('--workers', type=int, default=8, help='并发线程数')
    args = parser.parse_args()

    process(args.excel, args.workers)


if __name__ == '__main__':
    main()





