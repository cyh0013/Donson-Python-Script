#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频合并跑批脚本

功能：
1. 读取 white_round_videos.txt 文件，每行是一个白底人物视频的URL
2. 对每个URL，随机选择一个背景视频进行叠加
3. 将叠加后的视频以原文件名上传到OBS的 staging_white_merged_video_image2video 目录

使用方式：
  python batch_merge_videos.py
"""

import os
import sys
import random
import tempfile
import logging
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse

# 导入 merge_videos 的相关函数
from merge_videos import (
    process_background_videos,
    get_video_info,
    merge_videos
)

# OBS相关导入
from obs import ObsClient
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('batch_merge_videos.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def create_session():
    """创建不使用代理的requests会话"""
    session = requests.Session()
    
    # 禁用代理
    session.proxies = {
        'http': None,
        'https': None,
    }
    
    # 设置重试策略
    retry_strategy = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
    )
    
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    
    return session


class BatchMergeProcessor:
    """视频合并跑批处理器"""
    
    def __init__(self):
        """初始化处理器"""
        # 创建不使用代理的requests会话
        self.session = create_session()
        
        # OBS配置（参考 batch_processor.py）
        self.obs_ak = "SFDDLWTCP3BEQUP0JPIK"
        self.obs_sk = "HGqOMwVce3sa0U0fjidtuKLPeKinxzfLFSuBUvYh"
        self.obs_bucket = "mip-spider"
        self.obs_domain = "https://mip-spider.obs.cn-south-1.myhuaweicloud.com"
        self.obs_directory = "staging_white_merged_video_image2video"
        
        # 初始化OBS客户端
        self.obs_client = ObsClient(
            access_key_id=self.obs_ak,
            secret_access_key=self.obs_sk,
            server='https://obs.cn-south-1.myhuaweicloud.com'
        )
        
        # 目录配置
        self.base_dir = "all_video"
        self.background_dir = os.path.join(self.base_dir, "background")
        self.processed_background_dir = os.path.join(self.base_dir, "processed_backgrounds")
        
        # 背景视频列表（处理后的）
        self.background_videos = []
        
    def __del__(self):
        """析构函数，关闭OBS客户端"""
        if hasattr(self, 'obs_client'):
            self.obs_client.close()
    
    def prepare_background_videos(self) -> List[str]:
        """准备背景视频列表"""
        logger.info("准备背景视频列表...")
        
        # 处理背景视频（统一尺寸为1080 × 1920）
        processed_backgrounds = process_background_videos(
            self.background_dir, 
            self.processed_background_dir
        )
        
        if not processed_backgrounds:
            raise Exception("没有找到背景视频")
        
        logger.info(f"背景视频准备完成，共 {len(processed_backgrounds)} 个")
        return processed_backgrounds
    
    def read_video_urls(self, txt_file: str) -> List[str]:
        """读取视频URL列表"""
        if not os.path.exists(txt_file):
            raise FileNotFoundError(f"文件不存在: {txt_file}")
        
        urls = []
        with open(txt_file, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):  # 忽略空行和注释
                    urls.append(line)
        
        logger.info(f"从 {txt_file} 读取到 {len(urls)} 个视频URL")
        return urls
    
    def download_video(self, video_url: str, output_path: str) -> bool:
        """下载视频文件"""
        try:
            logger.info(f"正在下载视频: {video_url}")
            response = self.session.get(video_url, timeout=300, stream=True)
            response.raise_for_status()
            
            # 写入文件
            with open(output_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            logger.info(f"视频下载完成: {output_path}")
            return True
        except Exception as e:
            logger.error(f"下载视频失败 {video_url}: {e}")
            return False
    
    def get_filename_from_url(self, url: str) -> str:
        """从URL中提取文件名"""
        parsed = urlparse(url)
        filename = os.path.basename(parsed.path)
        # 如果URL中有查询参数，可能需要处理
        if '?' in filename:
            filename = filename.split('?')[0]
        return filename
    
    def upload_to_obs(self, file_path: str, obs_filename: str) -> Optional[str]:
        """上传文件到OBS（参考 batch_processor.py）"""
        try:
            obs_path = f"{self.obs_directory}/{obs_filename}"
            
            # 使用putFile方法上传文件
            upload_result = self.obs_client.putFile(
                bucketName=self.obs_bucket,
                objectKey=obs_path,
                file_path=file_path
            )
            
            if upload_result.status < 300:
                obs_url = f"{self.obs_domain}/{obs_path}"
                logger.info(f"文件上传成功: {obs_url}")
                return obs_url
            else:
                logger.error(f"文件上传失败: {upload_result.errorMessage}")
                return None
                
        except Exception as e:
            logger.error(f"上传文件到OBS失败: {e}")
            return None
    
    def check_obs_file_exists(self, obs_filename: str) -> bool:
        """检查OBS文件是否已存在"""
        try:
            obs_path = f"{self.obs_directory}/{obs_filename}"
            result = self.obs_client.headObject(self.obs_bucket, obs_path)
            return result.status < 300
        except Exception as e:
            logger.debug(f"检查OBS文件失败 {obs_path}: {e}")
            return False
    
    def process_single_video(self, video_url: str, background_videos: List[str]) -> Optional[str]:
        """处理单个视频：下载、合并、上传"""
        try:
            # 从URL中提取文件名
            original_filename = self.get_filename_from_url(video_url)
            if not original_filename:
                logger.error(f"无法从URL提取文件名: {video_url}")
                return None
            
            # 检查OBS文件是否已存在
            if self.check_obs_file_exists(original_filename):
                logger.info(f"文件已存在于OBS，跳过: {original_filename}")
                return f"{self.obs_domain}/{self.obs_directory}/{original_filename}"
            
            # 随机选择一个背景视频
            random_bg = random.choice(background_videos)
            logger.info(f"为 {original_filename} 随机选择背景视频: {os.path.basename(random_bg)}")
            
            # 创建临时目录
            temp_dir = tempfile.mkdtemp()
            try:
                # 下载人物视频
                dh_video_path = os.path.join(temp_dir, original_filename)
                if not self.download_video(video_url, dh_video_path):
                    return None
                
                # 合并视频
                merged_video_path = os.path.join(temp_dir, f"merged_{original_filename}")
                logger.info(f"正在合并视频: {original_filename}")
                merge_videos(
                    random_bg,
                    dh_video_path,
                    merged_video_path,
                    right_margin=100,
                    bottom_margin=100,
                    target_dh_size=(480, 480)
                )
                
                # 上传到OBS（使用原文件名）
                obs_url = self.upload_to_obs(merged_video_path, original_filename)
                return obs_url
                
            finally:
                # 清理临时文件
                import shutil
                if os.path.exists(temp_dir):
                    shutil.rmtree(temp_dir)
                    
        except Exception as e:
            logger.error(f"处理视频失败 {video_url}: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def process_batch(self, txt_file: str, max_workers: int = 5):
        """处理跑批任务"""
        logger.info("=" * 60)
        logger.info("开始视频合并跑批任务")
        logger.info("=" * 60)
        
        # 准备背景视频
        background_videos = self.prepare_background_videos()
        
        # 读取视频URL列表
        video_urls = self.read_video_urls(txt_file)
        
        if not video_urls:
            logger.warning("没有找到需要处理的视频URL")
            return
        
        # 处理每个视频
        success_count = 0
        skip_count = 0
        fail_count = 0
        
        for idx, video_url in enumerate(video_urls, 1):
            logger.info(f"\n[{idx}/{len(video_urls)}] 处理视频: {video_url}")
            
            # 检查是否已存在
            original_filename = self.get_filename_from_url(video_url)
            if original_filename and self.check_obs_file_exists(original_filename):
                logger.info(f"文件已存在，跳过: {original_filename}")
                skip_count += 1
                continue
            
            # 处理视频
            obs_url = self.process_single_video(video_url, background_videos)
            
            if obs_url:
                success_count += 1
                logger.info(f"处理成功: {obs_url}")
            else:
                fail_count += 1
                logger.error(f"处理失败: {video_url}")
        
        # 输出统计信息
        logger.info("\n" + "=" * 60)
        logger.info("跑批任务完成")
        logger.info(f"总视频数: {len(video_urls)}")
        logger.info(f"成功: {success_count}")
        logger.info(f"跳过: {skip_count}")
        logger.info(f"失败: {fail_count}")
        logger.info("=" * 60)


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description='视频合并跑批脚本')
    parser.add_argument('--txt', type=str, default='white_round_videos.txt',
                       help='视频URL列表文件路径（默认: white_round_videos.txt）')
    parser.add_argument('--workers', type=int, default=5,
                       help='并行处理数（默认: 5）')
    
    args = parser.parse_args()
    
    try:
        processor = BatchMergeProcessor()
        processor.process_batch(args.txt, max_workers=args.workers)
    except Exception as e:
        logger.error(f"跑批任务执行失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
