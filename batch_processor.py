#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数字人素材跑批脚本
支持三种接口类型：wi(white_image_api)、wv(white_video_api)、tv(transp_video_api)
"""

import pandas as pd
import requests
import json
import time
import argparse
import logging
# import asyncio
# import aiohttp
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional, Tuple
from datetime import datetime
import os
import tempfile
from obs import ObsClient
import uuid

# 禁用代理设置
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 设置requests不使用代理
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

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

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('batch_process.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class BatchProcessor:
    """跑批处理器"""
    
    def __init__(self, api_type: str):
        """
        初始化跑批处理器
        
        Args:
            api_type: 接口类型 (wi/wv/tv)
        """
        self.api_type = api_type
        self.excel_file = "数字人素材v1.1跑批.xlsx"
        self.obs_domain = "https://mip-spider.obs.cn-south-1.myhuaweicloud.com"
        
        # 创建不使用代理的requests会话
        self.session = create_session()
        
        # OBS配置
        self.obs_ak = "SFDDLWTCP3BEQUP0JPIK"
        self.obs_sk = "HGqOMwVce3sa0U0fjidtuKLPeKinxzfLFSuBUvYh"
        self.obs_bucket = "mip-spider"
        
        # 根据接口类型设置目录
        self.obs_directories = {
            'wi': 'staging_white_image',
            'wv': 'staging_white_video',
            'tv': 'staging_transp_video'
        }
        
        # 任务存储
        self.tasks = []
        self.results = []
        self.original_df = None  # 存储原始Excel数据
        self.updated_df = None   # 存储更新后的Excel数据
        
        # 初始化OBS客户端
        self.obs_client = ObsClient(
            access_key_id=self.obs_ak,
            secret_access_key=self.obs_sk,
            server='https://obs.cn-south-1.myhuaweicloud.com'
        )
        
    def __del__(self):
        """析构函数，关闭OBS客户端"""
        if hasattr(self, 'obs_client'):
            self.obs_client.close()
    
    def read_excel_data(self) -> pd.DataFrame:
        """读取Excel数据"""
        try:
            df = pd.read_excel(self.excel_file)
            logger.info(f"成功读取Excel文件，共{len(df)}行数据")
            # 存储原始数据
            self.original_df = df.copy()
            self.updated_df = df.copy()
            return df
        except Exception as e:
            logger.error(f"读取Excel文件失败: {e}")
            raise
    
    def validate_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """验证和清理数据"""
        # 过滤掉不可用的数据
        valid_df = df[df['useful'] == '可用'].copy()
        logger.info(f"过滤后可用数据: {len(valid_df)}行")
        
        # 检查必要字段
        required_fields = self.get_required_fields()
        missing_fields = [field for field in required_fields if field not in valid_df.columns]
        if missing_fields:
            logger.error(f"缺少必要字段: {missing_fields}")
            raise ValueError(f"缺少必要字段: {missing_fields}")
        
        # 通过OBS文件存在性判断是否需要处理
        pending_df = self.filter_by_obs_files(valid_df)
        
        return pending_df
    
    def filter_by_obs_files(self, valid_df: pd.DataFrame) -> pd.DataFrame:
        """通过OBS文件存在性过滤需要处理的行"""
        logger.info("检查OBS文件存在性...")
        
        pending_rows = []
        completed_count = 0
        
        for index, row in valid_df.iterrows():
            digital_id = str(row['digital_id'])
            
            # 确定文件扩展名
            if self.api_type == 'wi':
                file_extension = 'jpg'
            else:
                file_extension = 'mp4'
            
            # 检查OBS文件是否存在
            obs_filename = f"{digital_id}.{file_extension}"
            obs_path = f"{self.obs_directories[self.api_type]}/{obs_filename}"
            
            if self.check_obs_file_exists(obs_path):
                # 文件存在，更新Excel中的结果列
                obs_url = f"{self.obs_domain}/{obs_path}"
                self.update_excel_with_obs_url(int(index), obs_url)
                completed_count += 1
                logger.info(f"行{index}文件已存在: {obs_url}")
            else:
                # 文件不存在，需要处理
                pending_rows.append(index)
        
        pending_df = valid_df.loc[pending_rows].copy()
        
        logger.info(f"需要处理的行数: {len(pending_df)} (通过OBS文件检查)")
        if completed_count > 0:
            logger.info(f"已完成的记录数: {completed_count}")
        
        return pending_df
    
    def check_obs_file_exists(self, obs_path: str) -> bool:
        """检查OBS文件是否存在"""
        try:
            # 使用OBS SDK检查文件是否存在
            result = self.obs_client.headObject(self.obs_bucket, obs_path)
            return result.status < 300
        except Exception as e:
            logger.debug(f"检查OBS文件失败 {obs_path}: {e}")
            return False
    
    def get_result_column(self) -> str:
        """根据接口类型获取结果列名"""
        if self.api_type == 'wi':
            return 'white_bg_image_url'
        elif self.api_type == 'wv':
            return 'white_bg_video_url'
        elif self.api_type == 'tv':
            return 'transp_bg_video_url'
        else:
            raise ValueError(f"不支持的接口类型: {self.api_type}")
    
    def get_required_fields(self) -> List[str]:
        """根据接口类型获取必要字段"""
        if self.api_type == 'wi':
            return ['face_video']  # white_image_api需要face_video
        elif self.api_type == 'wv':
            return ['gender', 'body_shape', 'age', 'ethnic', 'dress', 'pose', 'scene', 'size', 'face_video', 'face_image']
        elif self.api_type == 'tv':
            return ['white_bg_video_url']  # transp_video_api需要white_bg_video_url
        else:
            raise ValueError(f"不支持的接口类型: {self.api_type}")
    
    def validate_url_exists(self, url: str) -> bool:
        """验证URL是否真实存在"""
        try:
            # 首先检查URL是否为空或无效
            if not url or str(url).strip() == '' or str(url).lower() == 'nan':
                return False
            
            # 使用HEAD请求检查URL是否存在（HEAD比GET更轻量，只获取响应头）
            response = self.session.head(url, timeout=30, allow_redirects=True)
            # 2xx和3xx状态码表示资源存在
            return response.status_code < 400
        except requests.exceptions.RequestException as e:
            logger.warning(f"验证URL存在性时发生请求异常: {url}, 错误: {e}")
            return False
        except Exception as e:
            logger.warning(f"验证URL存在性时发生未知异常: {url}, 错误: {e}")
            return False
    
    def prepare_api_params(self, row: pd.Series) -> Dict:
        """准备API参数"""
        if self.api_type == 'wi':
            return {
                'video_url': str(row['face_video'])  # 使用face_video作为video_url
            }
        elif self.api_type == 'wv':
            # face_video和face_image二选一，优先使用face_video
            if pd.notna(row['face_video']) and str(row['face_video']).strip() != '':
                # 使用face_video
                face_param = {
                    'face_video': str(row['face_video'])
                }
            elif pd.notna(row['face_image']) and str(row['face_image']).strip() != '':
                # 使用face_image
                face_param = {
                    'face_image': str(row['face_image'])
                }
            else:
                # 两个都为空，使用空字符串
                face_param = {
                    'face_video': ''
                }
            
            return {
                'gender': str(row['gender']),
                'body_shape': str(row['body_shape']),
                'age': str(row['age']),
                'ethnic': str(row['ethnic']),
                'dress': str(row['dress']),
                'pose': str(row['pose']),
                'scene': str(row['scene']),
                'size': str(row['size']),
                **face_param  # 展开face_param字典
            }
        elif self.api_type == 'tv':
            white_bg_video_url = str(row['white_bg_video_url'])
            # 验证URL是否存在
            if not self.validate_url_exists(white_bg_video_url):
                logger.error(f"white_bg_video_url地址不存在或无法访问: {white_bg_video_url}")
                return {}
            return {
                'video_url': white_bg_video_url  # 使用white_bg_video_url作为video_url
            }
        else:
            raise ValueError(f"不支持的接口类型: {self.api_type}")
    
    def call_api(self, params: Dict, row_index: int) -> Optional[Dict]:
        """调用API"""
        try:
            if self.api_type == 'wi':
                return self.call_white_image_api(params, row_index)
            elif self.api_type == 'wv':
                return self.call_white_video_api(params, row_index)
            elif self.api_type == 'tv':
                return self.call_transp_video_api(params, row_index)
            else:
                raise ValueError(f"不支持的接口类型: {self.api_type}")
        except Exception as e:
            logger.error(f"调用API失败 (行{row_index}): {e}")
            return None
    
    def call_white_image_api(self, params: Dict, row_index: int) -> Optional[Dict]:
        """调用white_image_api"""
        url = "http://113.45.180.205/v1/workflows/run"
        headers = {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer app-ghzkBuVrl3VXfQYnqTnU0m2E'
        }
        
        data = {
            "inputs": params,
            "response_mode": "blocking",
            "user": "batch_process"
        }
        
        try:
            response = self.session.post(url, headers=headers, json=data, timeout=300)
            response.raise_for_status()
            
            result = response.json()
            logger.info(f"white_image_api调用成功 (行{row_index})")
            
            # 直接返回结果，因为这是同步接口
            return {
                'row_index': row_index,
                'task_id': None,
                'result': result,
                'api_type': 'wi'
            }
            
        except Exception as e:
            logger.error(f"white_image_api调用失败 (行{row_index}): {e}")
            return None
    
    def call_white_video_api(self, params: Dict, row_index: int) -> Optional[Dict]:
        """调用white_video_api"""
        url = "http://43.132.168.243/v1/workflows/run"
        headers = {
            'Authorization': 'Bearer app-U7JlKLJmJI6ed1s5UiCfekvW',
            'Content-Type': 'application/json'
        }
        
        data = {
            "inputs": params,
            "response_mode": "blocking",
            "user": "chenyonghao"
        }
        
        try:
            logger.info(f"发起white_video_api请求 (行{row_index}): {params}")
            response = self.session.post(url, headers=headers, json=data, timeout=600)  # 增加到10分钟超时
            
            logger.info(f"收到响应 (行{row_index}): 状态码={response.status_code}")
            
            if response.status_code != 200:
                logger.error(f"API调用失败 (行{row_index}): 状态码={response.status_code}, 响应内容={response.text}")
                return None
            
            response.raise_for_status()
            
            result = response.json()
            logger.info(f"white_video_api调用成功 (行{row_index})")
            
            # 提取task_id
            task_id = result.get('data', {}).get('outputs', {}).get('data').get('task_id')
            if not task_id:
                logger.error(f"未获取到task_id (行{row_index}), 完整响应: {result}")
                return None
            
            return {
                'row_index': row_index,
                'task_id': task_id,
                'result': result,
                'api_type': 'wv'
            }
            
        except requests.exceptions.Timeout as e:
            logger.error(f"white_video_api调用超时 (行{row_index}): {e}")
            return None
        except requests.exceptions.RequestException as e:
            logger.error(f"white_video_api网络错误 (行{row_index}): {e}")
            return None
        except Exception as e:
            logger.error(f"white_video_api调用失败 (行{row_index}): {e}")
            return None
    
    def call_transp_video_api(self, params: Dict, row_index: int) -> Optional[Dict]:
        """调用transp_video_api"""
        url = "http://118.195.129.238:2072/api/mvc/v1.1/dev/video_matting"
        headers = {
            'Content-Type': 'application/json'
        }
        
        data = {
            "call_id": str(uuid.uuid4()),
            "payload": params
        }
        logger.info(f"transp video data:{data}")
        try:
            response = self.session.post(url, headers=headers, json=data, timeout=300)
            response.raise_for_status()
            
            result = response.json()
            logger.info(f"transp_video_api调用成功 (行{row_index})")
            
            # 提取task_id
            task_id = result.get('payload', {}).get('result', {}).get('taskId')
            if not task_id:
                logger.error(f"未获取到taskId (行{row_index})")
                return None
            
            return {
                'row_index': row_index,
                'task_id': task_id,
                'result': result,
                'api_type': 'tv'
            }
            
        except Exception as e:
            logger.error(f"transp_video_api调用失败 (行{row_index}): {e}")
            return None
    
    def query_task_result(self, task_info: Dict) -> Optional[Dict]:
        """查询任务结果"""
        task_id = task_info['task_id']
        api_type = task_info['api_type']
        row_index = task_info['row_index']
        
        try:
            if api_type == 'wv':
                return self.query_white_video_result(task_id, row_index)
            elif api_type == 'tv':
                return self.query_transp_video_result(task_id, row_index)
            else:
                logger.error(f"不支持的查询类型: {api_type}")
                return None
        except Exception as e:
            logger.error(f"查询任务结果失败 (行{row_index}): {e}")
            return None
    
    def query_white_video_result(self, task_id: str, row_index: int) -> Optional[Dict]:
        """查询white_video任务结果"""
        url = "http://43.132.168.243/v1/workflows/run"
        headers = {
            'Authorization': 'Bearer app-BNHAUDHgG8D5sF9TWCkjxAFH',
            'Content-Type': 'application/json'
        }
        
        data = {
            "inputs": {
                "task_id": task_id
            },
            "response_mode": "blocking",
            "user": "chenyonghao"
        }
        
        try:
            response = self.session.post(url, headers=headers, json=data, timeout=600)  # 增加到10分钟超时
            response.raise_for_status()
            
            result = response.json()
            logger.info(f"white_video查询成功 (行{row_index})")
            
            return {
                'row_index': row_index,
                'task_id': task_id,
                'result': result,
                'api_type': 'wv'
            }
            
        except Exception as e:
            logger.error(f"white_video查询失败 (行{row_index}): {e}")
            return None
    
    def query_transp_video_result(self, task_id: str, row_index: int) -> Optional[Dict]:
        """查询transp_video任务结果"""
        url = "http://118.195.129.238:2072/api/mvc/v1.1/dev/video_matting/query"
        headers = {
            'Content-Type': 'application/json'
        }
        
        data = {
            "call_id": str(uuid.uuid4()),
            "payload": {
                "task_id": task_id
            }
        }
        
        try:
            response = self.session.post(url, headers=headers, json=data, timeout=300)
            response.raise_for_status()
            
            result = response.json()
            
            # 检查任务状态
            payload = result.get('payload', {})
            task_result = payload.get('result', {})
            status = task_result.get('status')
            video_url = task_result.get('videoUrl')
            
            if status == 'running':
                # 任务仍在运行中，返回None，让上层继续等待
                logger.info(f"transp_video任务运行中 (行{row_index}), task_id: {task_id}, status: {status}")
                return None
            elif status in ['completed', 'success'] or video_url:
                # 任务完成或已有videoUrl
                if video_url:
                    logger.info(f"transp_video查询成功 (行{row_index}), video_url: {video_url}")
                    return {
                        'row_index': row_index,
                        'task_id': task_id,
                        'result': result,
                        'api_type': 'tv'
                    }
                else:
                    logger.warning(f"transp_video状态为{status}但无videoUrl (行{row_index})")
                    return None
            else:
                logger.warning(f"transp_video未知状态 (行{row_index}), status: {status}")
                return None
            
        except Exception as e:
            logger.error(f"transp_video查询失败 (行{row_index}): {e}")
            return None
    
    def upload_to_obs(self, file_url: str, digital_id: str, original_filename: str = None) -> Optional[str]:
        """上传文件到OBS"""
        try:
            # 下载文件到临时目录
            response = self.session.get(file_url, timeout=300)
            response.raise_for_status()
            
            # 从URL或原始文件名中提取文件扩展名
            if original_filename:
                file_extension = original_filename.split('.')[-1] if '.' in original_filename else 'mp4'
            else:
                # 从URL中提取扩展名
                file_extension = file_url.split('.')[-1].split('?')[0] if '.' in file_url else 'mp4'
            
            # 创建临时文件
            with tempfile.NamedTemporaryFile(delete=False, suffix=f".{file_extension}") as temp_file:
                temp_file.write(response.content)
                temp_file_path = temp_file.name
            
            try:
                # 使用digital_id作为文件名
                obs_filename = f"{digital_id}.{file_extension}"
                obs_path = f"{self.obs_directories[self.api_type]}/{obs_filename}"
                
                # 使用putFile方法上传文件
                upload_result = self.obs_client.putFile(
                    bucketName=self.obs_bucket,
                    objectKey=obs_path,
                    file_path=temp_file_path
                )
                
                if upload_result.status < 300:
                    obs_url = f"{self.obs_domain}/{obs_path}"
                    logger.info(f"文件上传成功: {obs_url}")
                    return obs_url
                else:
                    logger.error(f"文件上传失败: {upload_result.errorMessage}")
                    return None
                    
            finally:
                # 清理临时文件
                if os.path.exists(temp_file_path):
                    os.unlink(temp_file_path)
                
        except Exception as e:
            logger.error(f"上传文件到OBS失败: {e}")
            return None
    
    def process_batch(self, max_workers: int = 10):
        """处理跑批任务"""
        logger.info(f"开始处理{self.api_type}接口的跑批任务")
        
        # 读取和验证数据
        df = self.read_excel_data()
        valid_df = self.validate_data(df)
        
        if self.api_type == 'wi':
            # wi接口是同步的，直接处理
            self.process_sync_tasks(valid_df, max_workers)
        else:
            # wv和tv接口是异步的，使用队列管理
            self.process_async_tasks(valid_df, max_workers)
        
        # 保存更新后的Excel文件
        output_file = self.save_updated_excel()
        if output_file:
            logger.info(f"跑批任务完成，结果已保存到: {output_file}")
        else:
            logger.error("跑批任务完成，但保存Excel文件失败")
    
    def process_sync_tasks(self, valid_df: pd.DataFrame, max_workers: int):
        """处理同步任务（wi接口）"""
        logger.info("处理同步任务（wi接口）")
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = []
            row_data = {}  # 存储行数据
            for index, row in valid_df.iterrows():
                params = self.prepare_api_params(row)
                future = executor.submit(self.call_api, params, int(index))
                futures.append(future)
                row_data[int(index)] = row  # 保存行数据
            
            # 收集结果并直接上传
            for future in as_completed(futures):
                result = future.result()
                if result:
                    self.results.append(result)
                    # 立即上传结果并更新Excel
                    original_row = row_data.get(result['row_index'])
                    obs_url = self.upload_single_result(result, original_row)
                    if obs_url:
                        logger.info(f"同步任务完成并上传 (行{result['row_index']})")
        
        logger.info(f"同步任务完成，成功处理{len(self.results)}个任务")
    
    def process_async_tasks(self, valid_df: pd.DataFrame, max_workers: int):
        """处理异步任务（wv和tv接口）"""
        logger.info(f"处理异步任务（{self.api_type}接口），队列大小: {max_workers}")
        
        # 任务队列管理
        task_queue = []  # 等待发起的任务
        running_tasks = []  # 正在运行的任务
        completed_tasks = []  # 已完成的任务
        
        # 初始化任务队列
        for index, row in valid_df.iterrows():
            params = self.prepare_api_params(row)
            task_queue.append({
                'params': params,
                'row_index': int(index),
                'start_time': None,
                'task_id': None,
                'status': 'pending',
                'original_row': row  # 保存原始行数据
            })
        
        total_tasks = len(task_queue)
        logger.info(f"总共{total_tasks}个任务需要处理")
        
        # 主循环：并行查询，但严格限制最多同时运行 max_workers 个任务
        with ThreadPoolExecutor(max_workers=max_workers * 3) as executor:
            while task_queue or running_tasks:
                # 1) 串行发起新任务，直到 running_tasks 达到上限
                while len(running_tasks) < max_workers and task_queue:
                    task = task_queue.pop(0)
                    logger.info(f"发起新任务 (行{task['row_index']})")
                    try:
                        result = self.call_api(task['params'], task['row_index'])
                        if result and result.get('task_id'):
                            task['task_id'] = result['task_id']
                            task['start_time'] = time.time()
                            task['last_query_time'] = task['start_time']
                            task['status'] = 'running'
                            running_tasks.append(task)
                            logger.info(f"任务发起成功 (行{task['row_index']}), task_id: {task['task_id']}")
                        else:
                            logger.error(f"任务发起失败 (行{task['row_index']})")
                    except Exception as e:
                        logger.error(f"任务发起异常 (行{task['row_index']}): {e}")
            
                # 2. 并行查询运行中的任务（每60秒查询一次）
                completed_in_this_round = []
                tasks_to_query = []
                for task in running_tasks:
                    last_query_time = task.get('last_query_time', task['start_time'])
                    time_since_last_query = time.time() - last_query_time
                    
                    # 每60秒查询一次
                    if time_since_last_query >= 60:
                        tasks_to_query.append(task)
                
                # 并行查询任务结果
                if tasks_to_query:
                    future_to_query_task = {}
                    for task in tasks_to_query:
                        elapsed_time = time.time() - task['start_time']
                        logger.info(f"开始查询任务结果 (行{task['row_index']}), task_id: {task['task_id']}, 已运行: {elapsed_time:.1f}秒")
                        query_future = executor.submit(
                            self.query_task_result,
                            {'task_id': task['task_id'], 'row_index': task['row_index'], 'api_type': self.api_type}
                        )
                        future_to_query_task[query_future] = task
                    
                    # 收集查询结果
                    for query_future in as_completed(future_to_query_task):
                        task = future_to_query_task[query_future]
                        elapsed_time = time.time() - task['start_time']
                        
                        try:
                            query_result = query_future.result()
                            task['last_query_time'] = time.time()  # 更新查询时间
                        except Exception as e:
                            logger.error(f"任务查询异常 (行{task['row_index']}): {e}")
                            query_result = None
                        
                        if query_result:
                            task['status'] = 'completed'
                            task['result'] = query_result
                            completed_tasks.append(task)
                            completed_in_this_round.append(task)
                            
                            # 并行上传结果
                            upload_future = executor.submit(
                                self.upload_single_result, 
                                query_result, 
                                task.get('original_row')
                            )
                            logger.info(f"任务完成 (行{task['row_index']})，开始上传")
                        else:
                            # 检查是否超过30分钟
                            if elapsed_time >= 1800:  # 30分钟
                                logger.error(f"任务超时丢弃 (行{task['row_index']}), 已运行: {elapsed_time:.1f}秒")
                                task['status'] = 'timeout'
                                completed_in_this_round.append(task)
                            else:
                                logger.debug(f"任务查询无结果，继续等待 (行{task['row_index']}), 已运行: {elapsed_time:.1f}秒")
                
                # 从运行队列中移除已完成的任务
                for task in completed_in_this_round:
                    if task in running_tasks:
                        running_tasks.remove(task)
                
                # 显示进度并等待
                if running_tasks or task_queue:
                    completed_count = len(completed_tasks)
                    progress = (completed_count / total_tasks) * 100 if total_tasks > 0 else 0
                    logger.info(f"进度: {completed_count}/{total_tasks} ({progress:.1f}%), 当前运行任务数: {len(running_tasks)}, 等待队列: {len(task_queue)}")
                    time.sleep(10)  # 等待10秒再检查（因为查询是并行的，可以更频繁检查）
        
        logger.info(f"异步任务完成，成功处理{len(completed_tasks)}个任务")
    
    def upload_single_result(self, result: Dict, original_row: pd.Series = None) -> Optional[str]:
        """上传单个结果文件到OBS并更新Excel"""
        try:
            file_url = self.extract_file_url(result)
            if file_url:
                # 使用digital_id作为文件名
                digital_id = str(original_row['digital_id'])
                
                # 确定文件扩展名
                if self.api_type == 'wi':
                    file_extension = 'jpg'
                else:
                    file_extension = 'mp4'
                
                # 添加到上传队列，使用并行上传
                upload_task = {
                    'file_url': file_url,
                    'digital_id': digital_id,
                    'file_extension': file_extension,
                    'row_index': result['row_index']
                }
                
                obs_url = self.parallel_upload_to_obs(upload_task)
                if obs_url:
                    logger.info(f"行{result['row_index']}结果上传成功: {obs_url}")
                    # 更新Excel数据
                    self.update_excel_with_obs_url(result['row_index'], obs_url)
                    return obs_url
                else:
                    logger.error(f"行{result['row_index']}结果上传失败")
                    return None
            else:
                logger.error(f"行{result['row_index']}未找到文件URL")
                return None
        except Exception as e:
            logger.error(f"处理行{result['row_index']}结果时出错: {e}")
            return None
    
    def parallel_upload_to_obs(self, upload_task: Dict) -> Optional[str]:
        """并行上传文件到OBS"""
        try:
            file_url = upload_task['file_url']
            digital_id = upload_task['digital_id']
            file_extension = upload_task['file_extension']
            
            # 下载文件到临时目录
            response = self.session.get(file_url, timeout=300)
            response.raise_for_status()
            
            # 创建临时文件
            with tempfile.NamedTemporaryFile(delete=False, suffix=f".{file_extension}") as temp_file:
                temp_file.write(response.content)
                temp_file_path = temp_file.name
            
            try:
                # 使用digital_id作为文件名
                obs_filename = f"{digital_id}.{file_extension}"
                obs_path = f"{self.obs_directories[self.api_type]}/{obs_filename}"
                
                # 使用putFile方法上传文件
                upload_result = self.obs_client.putFile(
                    bucketName=self.obs_bucket,
                    objectKey=obs_path,
                    file_path=temp_file_path
                )
                
                if upload_result.status < 300:
                    obs_url = f"{self.obs_domain}/{obs_path}"
                    logger.info(f"文件上传成功: {obs_url}")
                    return obs_url
                else:
                    logger.error(f"文件上传失败: {upload_result.errorMessage}")
                    return None
                    
            finally:
                # 清理临时文件
                if os.path.exists(temp_file_path):
                    os.unlink(temp_file_path)
                
        except Exception as e:
            logger.error(f"上传文件到OBS失败: {e}")
            return None
    
    def update_excel_with_obs_url(self, row_index: int, obs_url: str):
        """更新Excel数据中的OBS URL"""
        try:
            if self.api_type == 'wi':
                # wi接口结果更新到white_bg_image_url列
                self.updated_df.at[row_index, 'white_bg_image_url'] = obs_url
            elif self.api_type == 'wv':
                # wv接口结果更新到white_bg_video_url列
                self.updated_df.at[row_index, 'white_bg_video_url'] = obs_url
            elif self.api_type == 'tv':
                # tv接口结果更新到transp_bg_video_url列
                self.updated_df.at[row_index, 'transp_bg_video_url'] = obs_url
            
            logger.info(f"已更新Excel行{row_index}的{self.api_type}结果URL")
        except Exception as e:
            logger.error(f"更新Excel行{row_index}失败: {e}")
    
    def save_updated_excel(self, output_file: str = None):
        """保存更新后的Excel文件"""
        try:
            if output_file is None:
                # 生成输出文件名
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                output_file = f"数字人素材v1.1跑批_{self.api_type}_{timestamp}.xlsx"
            
            # 保存Excel文件
            self.updated_df.to_excel(output_file, index=False)
            logger.info(f"已保存更新后的Excel文件: {output_file}")
            return output_file
        except Exception as e:
            logger.error(f"保存Excel文件失败: {e}")
            return None
    
    def extract_file_url(self, result: Dict) -> Optional[str]:
        """从结果中提取文件URL"""
        try:
            if result['api_type'] == 'wi':
                # white_image_api直接返回图片URL
                return result['result']['data']['outputs']['final_url']
            elif result['api_type'] == 'wv':
                # white_video_api返回视频URL
                return result['result']['data']['outputs']['data']['video_url']
            elif result['api_type'] == 'tv':
                # transp_video_api返回视频URL
                return result['result']['payload']['result']['videoUrl']
            else:
                return None
        except Exception as e:
            logger.error(f"提取文件URL失败: {e}")
            return None


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='数字人素材跑批脚本')
    parser.add_argument('api_type', choices=['wi', 'wv', 'tv'], 
                       help='接口类型: wi(white_image_api), wv(white_video_api), tv(transp_video_api)')
    parser.add_argument('--workers', type=int, default=10, help='并行工作线程数')
    
    args = parser.parse_args()
    
    try:
        processor = BatchProcessor(args.api_type)
        processor.process_batch(max_workers=args.workers)
    except Exception as e:
        logger.error(f"跑批任务执行失败: {e}")
        raise


if __name__ == "__main__":
    main()
