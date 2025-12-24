#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
头像图片转视频 API 接口封装
提供 submit_task 和 poll_result 函数
"""

import time
import requests
from typing import Optional, Dict, Any


def submit_task(
    image_url: str,
    req_key: Optional[str],
    env: str,
    retries: int = 3,
    retry_delay: int = 2
) -> str:
    """
    提交图片转视频任务
    
    Args:
        image_url: 图片 URL
        req_key: 请求密钥（可选）
        env: API 环境地址（如 http://116.204.106.247:8125）
        retries: 重试次数
        retry_delay: 重试延迟（秒）
    
    Returns:
        任务 UUID
    """
    submit_url = f"{env}/submit"  # 根据常见 API 设计推测
    
    headers = {
        'Content-Type': 'application/json'
    }
    
    if req_key:
        headers['Authorization'] = f'Bearer {req_key}'
        # 或者根据实际 API 使用其他认证方式
        # headers['X-API-Key'] = req_key
    
    payload = {
        'image_url': image_url
    }
    
    for attempt in range(retries):
        try:
            response = requests.post(
                submit_url,
                headers=headers,
                json=payload,
                timeout=30
            )
            response.raise_for_status()
            
            result = response.json()
            
            # 根据实际 API 响应格式提取 task_uuid
            # 常见格式可能是：
            # - {"task_id": "xxx"} 
            # - {"data": {"task_id": "xxx"}}
            # - {"uuid": "xxx"}
            
            task_uuid = (
                result.get('task_id') or
                result.get('uuid') or
                result.get('task_uuid') or
                (result.get('data') or {}).get('task_id') or
                (result.get('data') or {}).get('uuid')
            )
            
            if task_uuid:
                return str(task_uuid)
            else:
                raise ValueError(f"API 响应中未找到 task_id/uuid: {result}")
                
        except requests.exceptions.RequestException as e:
            if attempt < retries - 1:
                time.sleep(retry_delay)
                continue
            else:
                raise RuntimeError(f"提交任务失败（已重试 {retries} 次）: {e}")
    
    raise RuntimeError(f"提交任务失败（已重试 {retries} 次）")


def poll_result(
    task_uuid: str,
    req_key: Optional[str],
    env: str,
    interval: int = 3,
    timeout: int = 360
) -> Dict[str, Any]:
    """
    轮询任务结果
    
    Args:
        task_uuid: 任务 UUID
        req_key: 请求密钥（可选）
        env: API 环境地址
        interval: 轮询间隔（秒）
        timeout: 超时时间（秒）
    
    Returns:
        包含 video_url 的响应字典，格式为 {"data": {"video_url": "..."}}
    
    Raises:
        TimeoutError: 超时
    """
    query_url = f"{env}/query"  # 根据常见 API 设计推测
    
    headers = {
        'Content-Type': 'application/json'
    }
    
    if req_key:
        headers['Authorization'] = f'Bearer {req_key}'
        # 或者根据实际 API 使用其他认证方式
        # headers['X-API-Key'] = req_key
    
    payload = {
        'task_id': task_uuid
        # 或者可能是 'uuid': task_uuid
    }
    
    start_time = time.time()
    
    while True:
        if time.time() - start_time > timeout:
            raise TimeoutError(f"任务 {task_uuid} 超时（{timeout} 秒）")
        
        try:
            response = requests.post(
                query_url,
                headers=headers,
                json=payload,
                timeout=30
            )
            response.raise_for_status()
            
            result = response.json()
            
            # 检查任务状态
            # 常见状态字段：status, state, task_status
            status = (
                result.get('status') or
                result.get('state') or
                result.get('task_status') or
                (result.get('data') or {}).get('status') or
                (result.get('data') or {}).get('state')
            )
            
            # 提取 video_url
            video_url = (
                result.get('video_url') or
                result.get('videoUrl') or
                (result.get('data') or {}).get('video_url') or
                (result.get('data') or {}).get('videoUrl')
            )
            
            # 如果任务完成且有 video_url，返回结果
            if status in ['completed', 'success', 'done', 'finished'] and video_url:
                return {
                    'data': {
                        'video_url': video_url
                    }
                }
            
            # 如果任务失败
            if status in ['failed', 'error', 'fail']:
                error_msg = result.get('message') or result.get('error') or '任务失败'
                raise RuntimeError(f"任务失败: {error_msg}")
            
            # 任务仍在运行中，继续等待
            time.sleep(interval)
            
        except requests.exceptions.RequestException as e:
            # 网络错误，等待后重试
            time.sleep(interval)
            continue

