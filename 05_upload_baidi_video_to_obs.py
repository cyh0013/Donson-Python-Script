#!/usr/bin/env python3
"""
上传视频目录下的所有文件到 OBS

上传任务：
1. baidi_video -> obs://mip-spider/staging_white_video_image2video
2. baidi_video_alphe -> obs://mip-spider/staging_white_round_image2video
3. baidi_video_megred -> obs://mip-spider/staging_white_merged_video_image2video
"""

import csv
import logging
import os
import sys
import time
from pathlib import Path

from numpy import True_

# 添加项目根目录到 Python 路径，以便导入 dowl 模块
SCRIPT_DIR = Path(__file__).parent.resolve()
# 从 image2video -> human_hub -> dev_util_all -> dowl (项目根目录)
PROJECT_ROOT = SCRIPT_DIR.parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

# 固定配置
BUCKET_NAME = "mip-spider"
CSV_FILE_PATH = SCRIPT_DIR / "core_human.csv"
STATIC_URL_PREFIX = "https://static10.yingsaidata.com"

# 需要回写 CSV 的 OBS 目录
OBS_DIR_NEED_CSV_UPDATE = "staging_white_round_image2video"
OBS_DIR_MERGED_VIDEO = "staging_white_merged_video_image2video"

OBS = {
    'access_key_id': 'BF409DBT9REOR7JL1K7N',
    'access_key_secret': 'gbfUV1C1BNREVfsApasYt9YMPm8sp2GwhMAEZCKH',
    'region': 'cn-south-1'
}

# ============================================
# 上传任务开关控制 (True: 启用, False: 禁用)
# ============================================
ENABLE_BAIDI_VIDEO = False        # 白底视频上传
ENABLE_BAIDI_VIDEO_ALPHE = True     # 抠圆白底视频上传
ENABLE_BAIDI_VIDEO_MERGED = False  # 合并视频上传

# 上传任务配置：(本地目录, OBS目标路径, 开关)
UPLOAD_TASKS = [
    (SCRIPT_DIR / "baidi_video", "staging_white_video_image2video", ENABLE_BAIDI_VIDEO),
    (SCRIPT_DIR / "baidi_video_alphe", "staging_white_round_image2video", ENABLE_BAIDI_VIDEO_ALPHE),
    (SCRIPT_DIR / "baidi_video_megred", "staging_white_merged_video_image2video", ENABLE_BAIDI_VIDEO_MERGED),
]

# 上传配置
LARGE_FILE_THRESHOLD = 10 * 1024 * 1024  # 10MB 以上使用分片上传
PART_SIZE = 10 * 1024 * 1024  # 分片大小 10MB
TASK_NUM = 5  # 分片上传并发数
MAX_RETRIES = 3  # 最大重试次数
RETRY_DELAY = 2  # 重试间隔（秒）


def new_obs_connector(conf=None):
    """
    Factory function to create a new OBSBucketConnector.
    :param conf: the connection properties, default is `dbconf.obs`
    :return OBSBucketConnector
    """
    from huawei_obs import OBSBucketConnector
    return OBSBucketConnector(**conf)

def update_csv_round_video(filename: str) -> bool:
    """
    更新 CSV 文件中的抠圆白底视频列
    
    :param filename: 上传成功的文件名（如 ec140feacd8591ffc83706c76bb4bec2.mov）
    :return: 是否更新成功
    """
    # 提取 digital_id（文件名去掉扩展名）
    digital_id = Path(filename).stem
    
    # 构建 URL
    video_url = f"{STATIC_URL_PREFIX}/{OBS_DIR_NEED_CSV_UPDATE}/{filename}"
    
    if not CSV_FILE_PATH.exists():
        logging.error(f'CSV 文件不存在: {CSV_FILE_PATH}')
        return False
    
    try:
        # 读取 CSV 文件
        with open(CSV_FILE_PATH, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames
            rows = list(reader)
        
        if '抠圆白底视频' not in fieldnames:
            logging.error(f'CSV 文件中不存在 "抠圆白底视频" 列')
            return False
        
        # 查找并更新匹配的行
        updated = False
        for row in rows:
            if row.get('digital_id') == digital_id:
                row['抠圆白底视频'] = video_url
                updated = True
                logging.info(f'已更新 CSV: digital_id={digital_id}, 抠圆白底视频={video_url}')
                break
        
        if not updated:
            logging.warning(f'CSV 中未找到匹配的 digital_id: {digital_id}')
            return False
        
        # 写回 CSV 文件
        with open(CSV_FILE_PATH, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        
        return True
        
    except Exception as e:
        logging.error(f'更新 CSV 失败: {e}')
        return False


def update_csv_merged_video(filename: str) -> bool:
    """
    更新 CSV 文件中的视频融合生成状态和融合视频URL列
    
    :param filename: 上传成功的文件名（如 ec140feacd8591ffc83706c76bb4bec2.mp4）
    :return: 是否更新成功
    """
    # 提取 digital_id（文件名去掉扩展名）
    digital_id = Path(filename).stem
    
    # 构建 URL
    video_url = f"{STATIC_URL_PREFIX}/{OBS_DIR_MERGED_VIDEO}/{filename}"
    
    if not CSV_FILE_PATH.exists():
        logging.error(f'CSV 文件不存在: {CSV_FILE_PATH}')
        return False
    
    try:
        # 读取 CSV 文件
        with open(CSV_FILE_PATH, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            fieldnames = list(reader.fieldnames)
            rows = list(reader)
        
        # 检查必要的列是否存在，不存在则添加
        if '视频融合生成状态' not in fieldnames:
            logging.warning(f'CSV 文件中不存在 "视频融合生成状态" 列，将自动添加')
            fieldnames.append('视频融合生成状态')
        
        if '融合视频URL' not in fieldnames:
            logging.warning(f'CSV 文件中不存在 "融合视频URL" 列，将自动添加')
            fieldnames.append('融合视频URL')
        
        # 查找并更新匹配的行
        updated = False
        for row in rows:
            if row.get('digital_id') == digital_id:
                row['视频融合生成状态'] = 'success'
                row['融合视频URL'] = video_url
                updated = True
                logging.info(f'已更新 CSV: digital_id={digital_id}, 视频融合生成状态=success, 融合视频URL={video_url}')
                break
        
        if not updated:
            logging.warning(f'CSV 中未找到匹配的 digital_id: {digital_id}')
            return False
        
        # 写回 CSV 文件
        with open(CSV_FILE_PATH, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        
        return True
        
    except Exception as e:
        logging.error(f'更新 CSV 失败: {e}')
        return False


def upload_single_file(obs_conn, bucket_name, obs_file_path, local_file_path, use_multipart=True):
    """
    上传单个文件，支持重试机制
    
    :param obs_conn: OBS 连接器实例
    :param bucket_name: OBS 桶名
    :param obs_file_path: OBS 文件路径
    :param local_file_path: 本地文件路径
    :param use_multipart: 是否使用分片上传（大文件推荐）
    :return: 是否成功
    """
    local_path_str = str(local_file_path)
    file_size = os.path.getsize(local_path_str)
    
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            # 每次重试创建新的连接，避免连接状态问题
            if attempt > 1:
                logging.info(f'第 {attempt} 次重试上传: {local_file_path.name}')
                obs_conn = new_obs_connector(OBS)
            
            # 大文件使用分片断点续传，更稳定
            if use_multipart and file_size > LARGE_FILE_THRESHOLD:
                logging.info(f'使用分片上传 (文件大小: {file_size / 1024 / 1024:.2f}MB)')
                upload_status = obs_conn.upload_breakpoint_resume_file(
                    bucket_name, obs_file_path, local_path_str,
                    part_size=PART_SIZE,
                    task_num=TASK_NUM
                )
            else:
                upload_status = obs_conn.upload_file(bucket_name, obs_file_path, local_path_str)
            
            if upload_status:
                return True
            
        except Exception as e:
            logging.warning(f'上传异常 (尝试 {attempt}/{MAX_RETRIES}): {e}')
        
        if attempt < MAX_RETRIES:
            time.sleep(RETRY_DELAY)
    
    return False


def upload_directory_to_obs(local_dir_path, bucket_name, obs_dir_path, obs_conn=None):
    """
    上传本地目录下的所有文件到 OBS
    
    :param local_dir_path: 本地目录路径
    :type local_dir_path: str or Path
    :param bucket_name: OBS 桶名
    :type bucket_name: str
    :param obs_dir_path: OBS 目标目录路径
    :type obs_dir_path: str
    :param obs_conn: OBS 连接器实例，如果为 None 则使用默认配置创建
    :type obs_conn: OBSBucketConnector
    :return: 上传成功的文件列表和失败的文件列表
    :rtype: tuple
    """
    if obs_conn is None:
        obs_conn = new_obs_connector(OBS)
    
    local_dir_path = Path(local_dir_path)
    
    if not local_dir_path.exists():
        logging.error(f'本地目录不存在: {local_dir_path}')
        return [], []
    
    if not local_dir_path.is_dir():
        logging.error(f'路径不是目录: {local_dir_path}')
        return [], []
    
    # 确保 OBS 目录存在
    if not obs_conn.is_exists(bucket_name, obs_dir_path):
        obs_conn.mkdir(bucket_name, obs_dir_path)
        logging.info(f'创建 OBS 目录: {obs_dir_path}')
    
    success_files = []
    failed_files = []
    
    # 遍历目录下的所有文件
    for filename in os.listdir(local_dir_path):
        local_file_path = local_dir_path / filename
        
        # 只处理文件，跳过目录
        if local_file_path.is_file():
            obs_file_path = f"{obs_dir_path}/{filename}" if obs_dir_path else filename
            
            logging.info(f'开始上传文件: {local_file_path} -> obs://{bucket_name}/{obs_file_path}')
            
            # 检查文件是否已存在，存在则先删除
            if obs_conn.is_exists(bucket_name, obs_file_path):
                logging.info(f'OBS 文件已存在，先删除: {obs_file_path}')
                try:
                    resp = obs_conn.obs.deleteObject(bucket_name, obs_file_path)
                    if resp.status < 300:
                        logging.info(f'已删除 OBS 文件: {obs_file_path}')
                    else:
                        logging.warning(f'删除 OBS 文件失败: {obs_file_path}, status: {resp.status}')
                except Exception as e:
                    logging.warning(f'删除 OBS 文件失败: {obs_file_path}, 错误: {e}')
            
            # 上传文件（使用分片上传 + 重试机制）
            upload_status = upload_single_file(obs_conn, bucket_name, obs_file_path, local_file_path)
            
            if upload_status:
                logging.info(f'文件上传成功: {filename}')
                success_files.append(filename)
                
                # 如果是 staging_white_round_image2video 目录，回写 CSV
                if obs_dir_path == OBS_DIR_NEED_CSV_UPDATE:
                    update_csv_round_video(filename)
                
                # 如果是 staging_white_merged_video_image2video 目录，回写 CSV
                if obs_dir_path == OBS_DIR_MERGED_VIDEO:
                    update_csv_merged_video(filename)
                
                # 上传成功后删除本地文件
                try:
                    local_file_path.unlink()
                    logging.info(f'已删除本地文件: {filename}')
                except Exception as e:
                    logging.warning(f'删除本地文件失败: {filename}, 错误: {e}')
            else:
                logging.error(f'文件上传失败: {filename}')
                failed_files.append(filename)
    
    logging.info(f'上传完成 - 成功: {len(success_files)}, 失败: {len(failed_files)}')
    return success_files, failed_files


def main() -> int:
    """主函数"""
    logging.info(f'开始上传任务')
    logging.info(f'OBS 桶: {BUCKET_NAME}')
    
    total_success = 0
    total_failed = 0
    all_failed_files = []
    
    try:
        for local_dir, obs_dir_path, enabled in UPLOAD_TASKS:
            logging.info(f'\n{"="*60}')
            logging.info(f'本地目录: {local_dir}')
            logging.info(f'OBS 路径: {obs_dir_path}')
            
            # 检查开关状态
            if not enabled:
                logging.info(f'该任务已禁用，跳过')
                continue
            
            if not local_dir.exists():
                logging.warning(f'本地目录不存在，跳过: {local_dir}')
                continue
            
            if not local_dir.is_dir():
                logging.warning(f'路径不是目录，跳过: {local_dir}')
                continue
            
            success, failed = upload_directory_to_obs(local_dir, BUCKET_NAME, obs_dir_path)
            total_success += len(success)
            total_failed += len(failed)
            all_failed_files.extend([(local_dir.name, f) for f in failed])
        
        print(f'\n{"="*60}')
        print(f'全部上传完成！')
        print(f'成功上传: {total_success} 个文件')
        print(f'失败: {total_failed} 个文件')
        print(f'{"="*60}')
        
        if all_failed_files:
            print(f'\n失败的文件列表:')
            for dir_name, f in all_failed_files:
                print(f'  - [{dir_name}] {f}')
            return 1
        
        return 0
    except Exception as e:
        logging.error(f'上传过程中发生错误: {e}', exc_info=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())

