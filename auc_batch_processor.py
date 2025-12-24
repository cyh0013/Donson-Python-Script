#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AUC 音频转文字跑批脚本
支持并发提交和查询任务，保持固定并行度
"""

import pandas as pd
import requests
import json
import time
import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional, Tuple
from datetime import datetime
from queue import Queue, Empty
import threading
from urllib.parse import urlparse
from pathlib import Path

# 禁用代理设置
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('auc_batch_process.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# API 配置
API_BASE_URL = 'https://openspeech.bytedance.com/api/v3/auc/bigmodel'
API_APP_KEY = '2400327505'
API_ACCESS_KEY = 'tcH2IjekgTNTsH0Tn3vr1T8Jl9_vQRZJ'
API_RESOURCE_ID = 'volc.bigasr.auc'
UID = '388808087185088'

# 状态码定义
STATUS_SUCCESS = '20000000'
STATUS_PROCESSING = '20000001'
STATUS_QUEUED = '20000002'
STATUS_SILENT = '20000003'
STATUS_INVALID_PARAM = '45000001'
STATUS_EMPTY_AUDIO = '45000002'
STATUS_INVALID_FORMAT = '45000151'
STATUS_SERVER_BUSY = '55000031'

# 并行度
SUBMIT_CONCURRENCY = 4
QUERY_CONCURRENCY = 4


def create_session():
    """创建 requests 会话"""
    session = requests.Session()
    session.proxies = {
        'http': None,
        'https': None,
    }
    return session


def get_filename_from_url(url: str) -> str:
    """从 URL 中提取文件名（不含扩展名）作为 request_id"""
    try:
        parsed = urlparse(url)
        filename = Path(parsed.path).stem
        return filename
    except Exception as e:
        logger.warning(f"无法从 URL 提取文件名: {url}, 使用时间戳: {e}")
        return str(int(time.time() * 1000))


def submit_task(session: requests.Session, audio_url: str, request_id: str) -> Dict:
    """
    提交任务
    
    Args:
        session: requests 会话
        audio_url: 音频 URL
        request_id: 请求 ID（使用文件名）
    
    Returns:
        提交结果，包含 status_code, message, logid 和可能的 error
    """
    url = f'{API_BASE_URL}/submit'
    headers = {
        'X-Api-App-Key': API_APP_KEY,
        'X-Api-Access-Key': API_ACCESS_KEY,
        'X-Api-Resource-Id': API_RESOURCE_ID,
        'X-Api-Request-Id': request_id,
        'X-Api-Sequence': '-1',
        'Content-Type': 'application/json'
    }
    
    # 从 URL 提取格式（默认为 wav）
    audio_format = 'wav'
    if audio_url.lower().endswith('.mp3'):
        audio_format = 'mp3'
    elif audio_url.lower().endswith('.m4a'):
        audio_format = 'm4a'
    
    data = {
        'user': {
            'uid': UID
        },
        'audio': {
            'format': audio_format,
            'url': audio_url
        },
        'request': {
            'model_name': 'bigmodel',
            'enable_itn': True,
            'model_version': '400',
            'enable_lid': True
        }
    }
    
    try:
        response = session.post(url, headers=headers, json=data, timeout=30)
        response.raise_for_status()
        
        # 从响应头中读取状态码、消息和 logid
        status_code = response.headers.get('X-Api-Status-Code', '')
        message = response.headers.get('X-Api-Message', '')
        logid = response.headers.get('X-Tt-Logid', '')
        
        # 记录 logid 方便定位问题
        if logid:
            logger.debug(f"提交任务 logid [request_id={request_id}]: {logid}")
        
        result = {
            'status_code': status_code,
            'message': message,
            'logid': logid
        }
        
        # 尝试解析响应体（如果有）
        try:
            body = response.json()
            result.update(body)
        except:
            pass
        
        return result
    except Exception as e:
        logger.error(f"提交任务失败 [request_id={request_id}]: {e}")
        return {'error': str(e)}


def query_task(session: requests.Session, request_id: str) -> Dict:
    """
    查询任务状态
    
    Args:
        session: requests 会话
        request_id: 请求 ID
    
    Returns:
        查询结果，包含 status_code, message, logid 和响应体数据
    """
    url = f'{API_BASE_URL}/query'
    headers = {
        'X-Api-App-Key': API_APP_KEY,
        'X-Api-Access-Key': API_ACCESS_KEY,
        'X-Api-Resource-Id': API_RESOURCE_ID,
        'X-Api-Request-Id': request_id,
        'Content-Type': 'application/json'
    }
    
    data = {}
    
    try:
        response = session.post(url, headers=headers, json=data, timeout=30)
        response.raise_for_status()
        
        # 从响应头中读取状态码、消息和 logid
        status_code = response.headers.get('X-Api-Status-Code', '')
        message = response.headers.get('X-Api-Message', '')
        logid = response.headers.get('X-Tt-Logid', '')
        
        # 记录 logid 方便定位问题
        if logid:
            logger.debug(f"查询任务 logid [request_id={request_id}]: {logid}")
        
        result = {
            'status_code': status_code,
            'message': message,
            'logid': logid
        }
        
        # 解析响应体
        try:
            body = response.json()
            result.update(body)
        except:
            pass
        
        return result
    except Exception as e:
        logger.error(f"查询任务失败 [request_id={request_id}]: {e}")
        return {'error': str(e)}


def calculate_speech_duration(result: Dict) -> Optional[float]:
    """
    计算说话时长（毫秒）
    对每个 utterance 的 words 中每个字的 end_time - start_time 求和
    
    Args:
        result: 查询结果
    
    Returns:
        总时长（毫秒），如果计算失败返回 None
    """
    try:
        if 'result' not in result or 'utterances' not in result['result']:
            return None
        
        total_duration = 0.0
        utterances = result['result']['utterances']
        
        for utterance in utterances:
            if 'words' not in utterance:
                continue
            
            for word in utterance['words']:
                if 'end_time' in word and 'start_time' in word:
                    duration = word['end_time'] - word['start_time']
                    total_duration += duration
        
        return total_duration if total_duration > 0 else None
    except Exception as e:
        logger.error(f"计算说话时长失败: {e}")
        return None


def query_task_until_complete(session: requests.Session, request_id: str, audio_url: str, row_index: int) -> Tuple[int, Optional[float], str]:
    """
    轮询查询任务直到完成
    
    Args:
        session: requests 会话
        request_id: 请求 ID
        audio_url: 音频 URL（用于重新提交）
        row_index: Excel 行索引
    
    Returns:
        (row_index, duration, status_message)
    """
    max_retries = 300  # 最多查询 300 次（约 5 分钟）
    retry_count = 0
    query_interval = 1  # 查询间隔 1 秒
    
    while retry_count < max_retries:
        time.sleep(query_interval)
        query_result = query_task(session, request_id)
        
        if 'error' in query_result:
            retry_count += 1
            continue
        
        status_code = query_result.get('status_code', '')
        logid = query_result.get('logid', '')
        logid_str = f", logid={logid}" if logid else ""
        
        if status_code == STATUS_SUCCESS:
            # 计算说话时长
            duration = calculate_speech_duration(query_result)
            if duration is not None:
                logger.info(f"任务完成 [row={row_index}, request_id={request_id}{logid_str}, duration={duration}ms]")
                return (row_index, duration, '成功')
            else:
                return (row_index, None, '计算时长失败：结果格式异常')
        
        elif status_code in [STATUS_PROCESSING, STATUS_QUEUED]:
            # 继续等待
            retry_count += 1
            if retry_count % 10 == 0:
                logger.info(f"任务处理中 [row={row_index}, request_id={request_id}{logid_str}, retry={retry_count}]")
            continue
        
        elif status_code == STATUS_SILENT:
            # 静音音频，重新提交
            logger.warning(f"静音音频 [request_id={request_id}{logid_str}], 重新提交")
            submit_result = submit_task(session, audio_url, request_id)
            if 'error' in submit_result:
                submit_logid = submit_result.get('logid', '')
                submit_logid_str = f", logid={submit_logid}" if submit_logid else ""
                return (row_index, None, f"重新提交失败: {submit_result['error']}")
            retry_count = 0  # 重置重试计数
            continue
        
        else:
            # 其他错误
            error_msg = query_result.get('message', '未知错误')
            logger.error(f"查询失败 [row={row_index}, request_id={request_id}, status={status_code}{logid_str}]: {error_msg}")
            return (row_index, None, f"查询失败 [status={status_code}]: {error_msg}")
    
    # 超时
    return (row_index, None, f'查询超时（超过 {max_retries} 次）')


class AUCBatchProcessor:
    """AUC 批处理器"""
    
    def __init__(self, excel_file: str):
        """
        初始化批处理器
        
        Args:
            excel_file: Excel 文件路径
        """
        self.excel_file = excel_file
        self.submit_session = create_session()
        self.query_session = create_session()
        self.results = {}  # {row_index: (duration, status_message)}
        self.lock = threading.Lock()
        
        # 任务队列
        self.pending_tasks = Queue()  # 待提交任务队列
        self.running_tasks = {}  # 正在执行的任务 {request_id: (row_index, audio_url)}
        self.running_tasks_lock = threading.Lock()
        
        # 统计
        self.completed_count = 0
        self.total_count = 0
    
    def read_excel_data(self) -> pd.DataFrame:
        """读取 Excel 数据"""
        try:
            df = pd.read_excel(self.excel_file)
            logger.info(f"成功读取 Excel 文件，共 {len(df)} 行数据")
            return df
        except Exception as e:
            logger.error(f"读取 Excel 文件失败: {e}")
            raise
    
    def submit_worker(self, df: pd.DataFrame):
        """
        提交任务工作线程
        从待提交队列中取出任务并提交，提交成功后放入运行队列
        保持运行队列最多10个任务
        """
        while True:
            try:
                # 检查运行队列是否已满
                with self.running_tasks_lock:
                    if len(self.running_tasks) >= SUBMIT_CONCURRENCY:
                        # 运行队列已满，等待
                        time.sleep(0.5)
                        continue
                
                # 从队列中获取任务（非阻塞）
                try:
                    task = self.pending_tasks.get(timeout=1)
                except Empty:
                    # 队列为空，检查是否还有运行中的任务
                    with self.running_tasks_lock:
                        if not self.running_tasks and self.completed_count >= self.total_count:
                            break
                    continue
                
                if task is None:  # 结束信号
                    break
                
                row_index, audio_url = task
                request_id = get_filename_from_url(audio_url)
                
                logger.info(f"提交任务 [row={row_index}, request_id={request_id}]")
                
                # 提交任务
                submit_result = submit_task(self.submit_session, audio_url, request_id)
                
                if 'error' in submit_result:
                    # 提交失败，直接记录结果
                    logid = submit_result.get('logid', '')
                    logid_str = f", logid={logid}" if logid else ""
                    with self.lock:
                        # 检查是否已经处理过（避免重复计数）
                        if row_index in self.results:
                            logger.warning(f"任务重复处理，跳过 [row={row_index}, request_id={request_id}{logid_str}]")
                            self.pending_tasks.task_done()
                            continue
                        
                        self.results[row_index] = (None, f"提交失败: {submit_result['error']}")
                        df.at[row_index, '处理状态'] = f"提交失败: {submit_result['error']}"
                        self.completed_count += 1
                        logger.error(f"提交失败 [row={row_index}, request_id={request_id}{logid_str}]: {submit_result['error']}")
                    self.pending_tasks.task_done()
                    continue
                
                # 检查提交结果的状态码
                status_code = submit_result.get('status_code', '')
                logid = submit_result.get('logid', '')
                logid_str = f", logid={logid}" if logid else ""
                
                if status_code == STATUS_SILENT:
                    logger.warning(f"静音音频 [request_id={request_id}{logid_str}], 重新提交")
                    submit_result = submit_task(self.submit_session, audio_url, request_id)
                    if 'error' in submit_result:
                        retry_logid = submit_result.get('logid', '')
                        retry_logid_str = f", logid={retry_logid}" if retry_logid else ""
                        with self.lock:
                            # 检查是否已经处理过（避免重复计数）
                            if row_index in self.results:
                                logger.warning(f"任务重复处理，跳过 [row={row_index}, request_id={request_id}{retry_logid_str}]")
                                self.pending_tasks.task_done()
                                continue
                            
                            self.results[row_index] = (None, f"重新提交失败: {submit_result['error']}")
                            df.at[row_index, '处理状态'] = f"重新提交失败: {submit_result['error']}"
                            self.completed_count += 1
                        logger.error(f"重新提交失败 [row={row_index}, request_id={request_id}{retry_logid_str}]: {submit_result['error']}")
                        self.pending_tasks.task_done()
                        continue
                    status_code = submit_result.get('status_code', '')
                    logid = submit_result.get('logid', '')
                    logid_str = f", logid={logid}" if logid else ""
                
                if status_code not in [STATUS_SUCCESS, STATUS_PROCESSING, STATUS_QUEUED]:
                    error_msg = submit_result.get('message', '未知错误')
                    with self.lock:
                        # 检查是否已经处理过（避免重复计数）
                        if row_index in self.results:
                            logger.warning(f"任务重复处理，跳过 [row={row_index}, request_id={request_id}{logid_str}]")
                            self.pending_tasks.task_done()
                            continue
                        
                        self.results[row_index] = (None, f"提交失败 [status={status_code}]: {error_msg}")
                        df.at[row_index, '处理状态'] = f"提交失败 [status={status_code}]: {error_msg}"
                        self.completed_count += 1
                        logger.error(f"提交失败 [row={row_index}, request_id={request_id}, status={status_code}{logid_str}]: {error_msg}")
                    self.pending_tasks.task_done()
                    continue
                
                # 提交成功，加入运行队列
                with self.running_tasks_lock:
                    self.running_tasks[request_id] = (row_index, audio_url)
                
                logger.info(f"任务已提交 [row={row_index}, request_id={request_id}], 运行中任务数: {len(self.running_tasks)}")
                self.pending_tasks.task_done()
                
            except Exception as e:
                logger.error(f"提交任务工作线程异常: {e}", exc_info=True)
                if 'task' in locals() and task is not None:
                    self.pending_tasks.task_done()
    
    def query_worker(self, df: pd.DataFrame):
        """
        查询任务工作线程
        轮询运行队列中的所有任务，查询它们的状态
        """
        while True:
            try:
                # 获取当前运行中的任务列表（复制一份避免长时间持有锁）
                tasks_to_query = {}
                with self.running_tasks_lock:
                    if not self.running_tasks:
                        # 如果没有运行中的任务，检查是否还有待提交的任务
                        if self.pending_tasks.empty() and self.completed_count >= self.total_count:
                            break
                        time.sleep(0.5)  # 等待新任务
                        continue
                    tasks_to_query = self.running_tasks.copy()
                
                # 查询所有运行中的任务
                for request_id, (row_index, audio_url) in tasks_to_query.items():
                    # 先检查任务是否还在运行队列中（避免重复处理）
                    with self.running_tasks_lock:
                        if request_id not in self.running_tasks:
                            # 任务已被其他线程处理，跳过
                            continue
                    
                    # 查询任务
                    query_result = query_task(self.query_session, request_id)
                    
                    if 'error' in query_result:
                        continue  # 查询失败，下次再查
                    
                    status_code = query_result.get('status_code', '')
                    logid = query_result.get('logid', '')
                    logid_str = f", logid={logid}" if logid else ""
                    
                    if status_code == STATUS_SUCCESS:
                        # 任务完成，计算时长并移除
                        # 使用原子操作确保任务只被处理一次
                        with self.running_tasks_lock:
                            if request_id not in self.running_tasks:
                                # 任务已被其他线程处理，跳过
                                continue
                            # 原子性地删除任务
                            task_info = self.running_tasks.pop(request_id, None)
                            if task_info is None:
                                # 任务已被删除，跳过
                                continue
                        
                        # 计算时长并记录结果
                        duration = calculate_speech_duration(query_result)
                        status_message = '成功' if duration is not None else '计算时长失败：结果格式异常'
                        
                        with self.lock:
                            # 检查是否已经处理过（避免重复计数）
                            if row_index in self.results:
                                logger.warning(f"任务重复处理，跳过 [row={row_index}, request_id={request_id}{logid_str}]")
                                continue
                            
                            self.results[row_index] = (duration, status_message)
                            if duration is not None:
                                df.at[row_index, '说话时长'] = duration
                            df.at[row_index, '处理状态'] = status_message
                            self.completed_count += 1
                            logger.info(f"进度: {self.completed_count}/{self.total_count} - [row={row_index}, request_id={request_id}{logid_str}] {status_message}")
                        
                        # 释放资源，提交线程可以继续提交新任务
                    
                    elif status_code in [STATUS_PROCESSING, STATUS_QUEUED]:
                        # 继续等待，不处理
                        continue
                    
                    elif status_code == STATUS_SILENT:
                        # 静音音频，从运行队列移除，重新提交
                        with self.running_tasks_lock:
                            if request_id not in self.running_tasks:
                                continue
                            task_info = self.running_tasks.pop(request_id, None)
                            if task_info is None:
                                continue
                        
                        logger.warning(f"静音音频 [request_id={request_id}{logid_str}], 重新提交")
                        # 重新加入待提交队列
                        self.pending_tasks.put((row_index, audio_url))
                    
                    else:
                        # 其他错误，移除任务
                        with self.running_tasks_lock:
                            if request_id not in self.running_tasks:
                                continue
                            task_info = self.running_tasks.pop(request_id, None)
                            if task_info is None:
                                continue
                        
                        error_msg = query_result.get('message', '未知错误')
                        with self.lock:
                            # 检查是否已经处理过（避免重复计数）
                            if row_index in self.results:
                                logger.warning(f"任务重复处理，跳过 [row={row_index}, request_id={request_id}{logid_str}]")
                                continue
                            
                            self.results[row_index] = (None, f"查询失败 [status={status_code}]: {error_msg}")
                            df.at[row_index, '处理状态'] = f"查询失败 [status={status_code}]: {error_msg}"
                            self.completed_count += 1
                            logger.error(f"查询失败 [row={row_index}, request_id={request_id}, status={status_code}{logid_str}]: {error_msg}")
                
                # 查询间隔
                time.sleep(1)
                
            except Exception as e:
                logger.error(f"查询任务工作线程异常: {e}", exc_info=True)
                time.sleep(1)
    
    def check_and_prepare_task(self, df: pd.DataFrame, row_index: int, audio_url: str) -> str:
        """
        检查任务状态并准备处理
        1. 先检查表格中是否已有数据
        2. 如果没有，通过查询接口检查任务是否已存在
        3. 返回处理方式：'skip'(跳过), 'query'(继续查询), 'submit'(需要提交)
        
        Args:
            df: DataFrame
            row_index: 行索引
            audio_url: 音频 URL
        
        Returns:
            处理方式：'skip', 'query', 'submit'
        """
        request_id = get_filename_from_url(audio_url)
        
        # 1. 检查表格中是否已有说话时长数据
        if '说话时长' in df.columns:
            existing_duration = df.at[row_index, '说话时长']
            if pd.notna(existing_duration) and existing_duration != '' and existing_duration != 0:
                logger.info(f"表格中已有数据，跳过 [row={row_index}, request_id={request_id}]")
                with self.lock:
                    if row_index not in self.results:
                        self.results[row_index] = (existing_duration, '表格中已有数据')
                        self.completed_count += 1
                return 'skip'
        
        # 2. 通过查询接口检查任务是否已存在
        query_result = query_task(self.query_session, request_id)
        
        if 'error' in query_result:
            # 查询失败，可能是任务不存在，需要提交
            logger.info(f"查询任务不存在或失败，需要提交 [row={row_index}, request_id={request_id}]")
            return 'submit'
        
        status_code = query_result.get('status_code', '')
        logid = query_result.get('logid', '')
        logid_str = f", logid={logid}" if logid else ""
        
        if status_code == STATUS_SUCCESS:
            # 任务已完成，直接计算时长并记录
            duration = calculate_speech_duration(query_result)
            status_message = '成功' if duration is not None else '计算时长失败：结果格式异常'
            
            with self.lock:
                if row_index in self.results:
                    logger.warning(f"任务重复处理，跳过 [row={row_index}, request_id={request_id}{logid_str}]")
                    return 'skip'
                
                self.results[row_index] = (duration, status_message)
                if duration is not None:
                    df.at[row_index, '说话时长'] = duration
                df.at[row_index, '处理状态'] = status_message
                self.completed_count += 1
                logger.info(f"任务已完成，直接记录 [row={row_index}, request_id={request_id}{logid_str}]: {status_message}")
            
            return 'skip'
        
        elif status_code in [STATUS_PROCESSING, STATUS_QUEUED]:
            # 任务正在处理中，加入运行队列继续查询
            logger.info(f"任务正在处理中，加入查询队列 [row={row_index}, request_id={request_id}{logid_str}]")
            with self.running_tasks_lock:
                # 避免重复添加
                if request_id not in self.running_tasks:
                    self.running_tasks[request_id] = (row_index, audio_url)
            return 'query'
        
        elif status_code == STATUS_SILENT:
            # 静音音频，需要重新提交
            logger.warning(f"静音音频，需要重新提交 [row={row_index}, request_id={request_id}{logid_str}]")
            return 'submit'
        
        else:
            # 其他状态码，可能是任务不存在，需要提交
            error_msg = query_result.get('message', '未知错误')
            logger.info(f"任务状态异常，需要提交 [row={row_index}, request_id={request_id}, status={status_code}{logid_str}]: {error_msg}")
            return 'submit'
    
    def process_all_tasks(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        处理所有任务，保持固定并行度
        使用两个独立的线程池：一个用于提交，一个用于查询
        
        Args:
            df: DataFrame
        
        Returns:
            更新后的 DataFrame
        """
        # 获取 audio_url 列
        if 'audio_url' not in df.columns:
            raise ValueError("Excel 文件中缺少 audio_url 列")
        
        # 过滤掉空的 audio_url
        valid_df = df[df['audio_url'].notna() & (df['audio_url'] != '')].copy()
        logger.info(f"有效数据: {len(valid_df)} 行")
        
        if len(valid_df) == 0:
            logger.warning("没有有效数据需要处理")
            return df
        
        # 创建说话时长列（如果不存在）
        if '说话时长' not in df.columns:
            df['说话时长'] = None
        if '处理状态' not in df.columns:
            df['处理状态'] = ''
        
        # 预处理：检查每个任务的状态
        logger.info("开始检查任务状态...")
        task_list = []
        for idx, row in valid_df.iterrows():
            audio_url = row['audio_url']
            action = self.check_and_prepare_task(df, idx, audio_url)
            
            if action == 'submit':
                # 需要提交的任务加入待提交队列
                task_list.append((idx, audio_url))
            elif action == 'query':
                # 正在处理中的任务已在运行队列中，不需要操作
                pass
            elif action == 'skip':
                # 已完成的任务，不需要操作
                pass
        
        # 统计需要提交的任务数
        self.total_count = len(valid_df)
        pending_count = len(task_list)
        logger.info(f"任务检查完成: 总计={self.total_count}, 需要提交={pending_count}, 已处理={self.completed_count}, 正在处理={len(self.running_tasks)}")
        
        # 将需要提交的任务加入待提交队列
        for task in task_list:
            self.pending_tasks.put(task)
        
        # 启动提交线程池（10个线程）
        submit_executor = ThreadPoolExecutor(max_workers=SUBMIT_CONCURRENCY, thread_name_prefix='submit')
        for _ in range(SUBMIT_CONCURRENCY):
            submit_executor.submit(self.submit_worker, df)
        
        # 启动查询线程池（10个线程）
        query_executor = ThreadPoolExecutor(max_workers=QUERY_CONCURRENCY, thread_name_prefix='query')
        for _ in range(QUERY_CONCURRENCY):
            query_executor.submit(self.query_worker, df)
        
        # 等待所有任务完成
        logger.info("等待所有任务完成...")
        while True:
            with self.running_tasks_lock:
                running_count = len(self.running_tasks)
            pending_count = self.pending_tasks.qsize()
            
            if pending_count == 0 and running_count == 0 and self.completed_count >= self.total_count:
                break
            
            if self.completed_count % 10 == 0 or running_count > 0:
                logger.info(f"等待中... 待提交: {pending_count}, 运行中: {running_count}, 已完成: {self.completed_count}/{self.total_count}")
            
            time.sleep(2)
        
        # 关闭线程池
        for _ in range(SUBMIT_CONCURRENCY):
            self.pending_tasks.put(None)  # 发送结束信号
        
        submit_executor.shutdown(wait=True)
        query_executor.shutdown(wait=True)
        
        return df
    
    def save_results(self, df: pd.DataFrame):
        """保存结果到 Excel"""
        try:
            # 生成输出文件名
            base_name = Path(self.excel_file).stem
            suffix = Path(self.excel_file).suffix
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            output_file = f"{base_name}_auc_{timestamp}{suffix}"
            
            df.to_excel(output_file, index=False)
            logger.info(f"结果已保存到: {output_file}")
        except Exception as e:
            logger.error(f"保存结果失败: {e}")
            raise
    
    def run(self):
        """运行批处理"""
        try:
            logger.info("=" * 60)
            logger.info("开始 AUC 批处理任务")
            logger.info("=" * 60)
            
            # 读取数据
            df = self.read_excel_data()
            
            # 处理任务
            df = self.process_all_tasks(df)
            
            # 保存结果
            self.save_results(df)
            
            # 统计结果
            success_count = sum(1 for _, (duration, _) in self.results.items() if duration is not None)
            total_count = len(self.results)
            logger.info("=" * 60)
            logger.info(f"批处理完成！成功: {success_count}/{total_count}")
            logger.info("=" * 60)
            
        except Exception as e:
            logger.error(f"批处理失败: {e}", exc_info=True)
            raise


def main():
    """主函数"""
    excel_file = '数字人口播音频标注集.xlsx'
    
    if not os.path.exists(excel_file):
        logger.error(f"Excel 文件不存在: {excel_file}")
        return
    
    processor = AUCBatchProcessor(excel_file)
    processor.run()


if __name__ == '__main__':
    main()

