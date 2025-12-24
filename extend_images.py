#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
图片拓展处理脚本
读取extent_image_urls.txt中的URL，依次执行下载、上传、拓展、下载结果
"""

import requests
import json
import os
import time
import logging
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import urlparse
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('extend_images.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# API配置
API_KEY = "11910a8ec6d84e2ca612c8a94007094c_9c6c9ab274b84b1494123490e7c941a1_andoraitools"
UPLOAD_IMAGE_URL = "https://api.lightxeditor.com/external/api/v2/uploadImageUrl"
EXPAND_PHOTO_URL = "https://api.lightxeditor.com/external/api/v2/expand-photo"
ORDER_STATUS_URL = "https://api.lightxeditor.com/external/api/v2/order-status"

# 拓展参数
PADDING = {
    "leftPadding": 500,
    "rightPadding": 500,
    "topPadding": 500,
    "bottomPadding": 500
}

# 目录配置
INPUT_FILE = "extent_image_urls.txt"
OUTPUT_DIR = "output_image_urls"
TEMP_DIR = "temp_images"

# 创建必要的目录
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)


class ImageExtender:
    """图片拓展处理器"""
    
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'x-api-key': API_KEY
        })
    
    def download_image(self, url: str):
        """
        下载图片到本地
        
        Returns:
            (文件路径, 文件大小) 或 (None, None) 如果失败
        """
        try:
            logger.info(f"开始下载图片: {url}")
            response = self.session.get(url, timeout=30, stream=True)
            response.raise_for_status()
            
            # 从URL中提取文件名
            parsed_url = urlparse(url)
            filename = os.path.basename(parsed_url.path)
            
            # 如果URL中有查询参数，需要去掉
            if '?' in filename:
                filename = filename.split('?')[0]
            
            if not filename or '.' not in filename:
                # 如果无法从URL获取文件名，使用临时文件名
                # 尝试从Content-Type获取扩展名
                content_type = response.headers.get('Content-Type', '')
                ext = '.jpg'
                if 'png' in content_type.lower():
                    ext = '.png'
                elif 'jpeg' in content_type.lower() or 'jpg' in content_type.lower():
                    ext = '.jpg'
                filename = f"temp_{int(time.time())}{ext}"
            
            file_path = os.path.join(TEMP_DIR, filename)
            
            # 下载文件
            total_size = 0
            with open(file_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        total_size += len(chunk)
            
            logger.info(f"图片下载成功: {file_path}, 大小: {total_size} 字节")
            return file_path, total_size
            
        except Exception as e:
            logger.error(f"下载图片失败 {url}: {e}")
            return None, None
    
    def get_upload_url(self, size: int, content_type: str = "image/jpeg") -> Optional[Dict]:
        """
        获取上传地址
        
        Returns:
            包含uploadImage和imageUrl的字典，或None
        """
        try:
            logger.info(f"获取上传地址，大小: {size} 字节")
            headers = {
                'Content-Type': 'application/json',
                'x-api-key': API_KEY
            }
            
            data = {
                "uploadType": "imageUrl",
                "size": size,
                "contentType": content_type
            }
            
            response = self.session.post(UPLOAD_IMAGE_URL, headers=headers, json=data, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            if result.get('statusCode') == 2000:
                body = result.get('body', {})
                upload_image = body.get('uploadImage')
                image_url = body.get('imageUrl')
                
                logger.info(f"获取上传地址成功: {upload_image}")
                return {
                    'uploadImage': upload_image,
                    'imageUrl': image_url,
                    'size': body.get('size')
                }
            else:
                logger.error(f"获取上传地址失败: {result.get('message')}")
                return None
                
        except Exception as e:
            logger.error(f"获取上传地址异常: {e}")
            return None
    
    def upload_image(self, file_path: str, upload_url: str, content_type: str = "image/jpeg") -> bool:
        """
        上传图片到指定地址
        
        Returns:
            True if success, False otherwise
        """
        try:
            logger.info(f"开始上传图片: {file_path}")
            
            with open(file_path, 'rb') as f:
                file_content = f.read()
            
            headers = {
                'Content-Type': content_type,
                'x-api-key': API_KEY
            }
            
            response = requests.put(upload_url, headers=headers, data=file_content, timeout=60)
            response.raise_for_status()
            
            logger.info(f"图片上传成功")
            return True
            
        except Exception as e:
            logger.error(f"上传图片失败: {e}")
            return False
    
    def expand_photo(self, image_url: str) -> Optional[str]:
        """
        调用图片拓展接口
        
        Returns:
            orderId 或 None
        """
        try:
            logger.info(f"开始拓展图片: {image_url}")
            
            headers = {
                'Content-Type': 'application/json',
                'x-api-key': API_KEY
            }
            
            data = {
                "imageUrl": image_url,
                **PADDING
            }
            
            response = self.session.post(EXPAND_PHOTO_URL, headers=headers, json=data, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            if result.get('statusCode') == 2000:
                order_id = result.get('body', {}).get('orderId')
                logger.info(f"拓展任务已创建，orderId: {order_id}")
                return order_id
            else:
                logger.error(f"创建拓展任务失败: {result.get('message')}")
                return None
                
        except Exception as e:
            logger.error(f"创建拓展任务异常: {e}")
            return None
    
    def check_order_status(self, order_id: str) -> Optional[Dict]:
        """
        查询任务状态
        
        Returns:
            包含status和output的字典，或None
        """
        try:
            headers = {
                'Content-Type': 'application/json',
                'x-api-key': API_KEY
            }
            
            data = {
                "orderId": order_id
            }
            
            response = self.session.post(ORDER_STATUS_URL, headers=headers, json=data, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            if result.get('statusCode') == 2000:
                body = result.get('body', {})
                return {
                    'status': body.get('status'),
                    'output': body.get('output'),
                    'orderId': body.get('orderId')
                }
            else:
                logger.error(f"查询任务状态失败: {result.get('message')}")
                return None
                
        except Exception as e:
            logger.error(f"查询任务状态异常: {e}")
            return None
    
    def wait_for_completion(self, order_id: str, max_wait_time: int = 300, poll_interval: int = 5) -> Optional[str]:
        """
        轮询等待任务完成
        
        Returns:
            最终输出URL，或None
        """
        logger.info(f"开始轮询任务状态，orderId: {order_id}")
        start_time = time.time()
        
        while time.time() - start_time < max_wait_time:
            status_info = self.check_order_status(order_id)
            
            if not status_info:
                time.sleep(poll_interval)
                continue
            
            status = status_info.get('status')
            output = status_info.get('output')
            
            logger.info(f"任务状态: {status}")
            
            if status in ['completed', 'active'] and output:
                logger.info(f"任务完成，输出URL: {output}")
                return output
            
            if status == 'failed':
                logger.error(f"任务失败，orderId: {order_id}")
                return None
            
            # 等待后继续轮询
            time.sleep(poll_interval)
        
        logger.error(f"任务超时，orderId: {order_id}")
        return None
    
    def download_result(self, url: str, original_filename: str) -> bool:
        """
        下载最终结果图片
        
        Returns:
            True if success, False otherwise
        """
        try:
            logger.info(f"开始下载结果图片: {url}")
            
            response = self.session.get(url, timeout=60, stream=True)
            response.raise_for_status()
            
            # 保持原始文件名和扩展名
            output_path = os.path.join(OUTPUT_DIR, original_filename)
            
            with open(output_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            logger.info(f"结果图片下载成功: {output_path}")
            return True
            
        except Exception as e:
            logger.error(f"下载结果图片失败: {e}")
            return False
    
    def get_output_filename(self, image_url: str) -> str:
        """
        从URL获取输出文件名
        
        Returns:
            输出文件名
        """
        parsed_url = urlparse(image_url)
        filename = os.path.basename(parsed_url.path)
        
        # 如果URL中有查询参数，需要去掉
        if '?' in filename:
            filename = filename.split('?')[0]
        
        # 如果无法从URL获取文件名，使用URL的hash
        if not filename or '.' not in filename:
            import hashlib
            url_hash = hashlib.md5(image_url.encode()).hexdigest()[:16]
            filename = f"{url_hash}.jpg"
        
        return filename
    
    def is_already_processed(self, image_url: str) -> bool:
        """
        检查图片是否已经处理过
        
        Returns:
            True if already processed, False otherwise
        """
        filename = self.get_output_filename(image_url)
        output_path = os.path.join(OUTPUT_DIR, filename)
        return os.path.exists(output_path)
    
    def process_image(self, image_url: str) -> bool:
        """
        处理单个图片的完整流程
        
        Returns:
            True if success, False otherwise
        """
        try:
            logger.info("=" * 60)
            logger.info(f"开始处理图片: {image_url}")
            
            # 检查是否已经处理过
            if self.is_already_processed(image_url):
                filename = self.get_output_filename(image_url)
                logger.info(f"图片已存在，跳过处理: {filename}")
                return True
            
            # 步骤1: 下载图片
            file_path, file_size = self.download_image(image_url)
            if not file_path or not file_size:
                logger.error("步骤1失败: 下载图片")
                return False
            
            # 获取原始文件名
            original_filename = os.path.basename(file_path)
            
            # 确定content type
            content_type = "image/jpeg"
            if original_filename.lower().endswith('.png'):
                content_type = "image/png"
            
            # 步骤2: 获取上传地址
            upload_info = self.get_upload_url(file_size, content_type)
            if not upload_info:
                logger.error("步骤2失败: 获取上传地址")
                return False
            
            upload_url = upload_info['uploadImage']
            image_url_for_expand = upload_info['imageUrl']
            
            # 步骤3: 上传图片
            if not self.upload_image(file_path, upload_url, content_type):
                logger.error("步骤3失败: 上传图片")
                return False
            
            # 步骤4: 调用拓展接口
            order_id = self.expand_photo(image_url_for_expand)
            if not order_id:
                logger.error("步骤4失败: 创建拓展任务")
                return False
            
            # 步骤5: 轮询等待完成
            result_url = self.wait_for_completion(order_id)
            if not result_url:
                logger.error("步骤5失败: 等待任务完成")
                return False
            
            # 步骤6: 下载结果
            if not self.download_result(result_url, original_filename):
                logger.error("步骤6失败: 下载结果")
                return False
            
            logger.info(f"图片处理完成: {image_url}")
            logger.info("=" * 60)
            return True
            
        except Exception as e:
            logger.error(f"处理图片异常: {e}")
            return False
        finally:
            # 清理临时文件
            if 'file_path' in locals() and file_path and os.path.exists(file_path):
                try:
                    os.remove(file_path)
                    logger.debug(f"已清理临时文件: {file_path}")
                except Exception as e:
                    logger.warning(f"清理临时文件失败: {e}")


def process_single_url(extender: ImageExtender, url: str, index: int, total: int) -> tuple[str, bool]:
    """
    处理单个URL的包装函数（用于并发）
    
    Returns:
        (url, success)
    """
    try:
        logger.info(f"\n处理进度: {index}/{total}")
        success = extender.process_image(url)
        return (url, success)
    except Exception as e:
        logger.error(f"处理URL异常 {url}: {e}")
        return (url, False)


def main():
    """主函数"""
    # 读取URL列表
    if not os.path.exists(INPUT_FILE):
        logger.error(f"文件不存在: {INPUT_FILE}")
        return
    
    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        urls = [line.strip() for line in f if line.strip()]
    
    if not urls:
        logger.warning("URL列表为空")
        return
    
    logger.info(f"共读取到 {len(urls)} 个URL")
    
    # 创建处理器（每个线程使用独立的session）
    extenders = [ImageExtender() for _ in range(3)]
    
    # 统计信息
    success_count = 0
    fail_count = 0
    skipped_count = 0
    
    # 检查已处理的文件
    logger.info("检查已处理的文件...")
    pending_urls = []
    for url in urls:
        extender = extenders[0]  # 使用第一个extender检查
        if extender.is_already_processed(url):
            skipped_count += 1
            filename = extender.get_output_filename(url)
            logger.debug(f"跳过已处理: {filename}")
        else:
            pending_urls.append(url)
    
    logger.info(f"已处理: {skipped_count}, 待处理: {len(pending_urls)}")
    
    if not pending_urls:
        logger.info("所有图片已处理完成！")
        return
    
    # 使用线程池并发处理（3个并发）
    with ThreadPoolExecutor(max_workers=3) as executor:
        # 提交所有任务
        future_to_url = {}
        for index, url in enumerate(pending_urls, 1):
            # 轮询使用不同的extender
            extender = extenders[(index - 1) % 3]
            future = executor.submit(process_single_url, extender, url, index, len(pending_urls))
            future_to_url[future] = url
        
        # 收集结果
        completed = 0
        for future in as_completed(future_to_url):
            completed += 1
            url, success = future.result()
            if success:
                success_count += 1
            else:
                fail_count += 1
            
            # 每完成10个任务输出一次进度
            if completed % 10 == 0:
                logger.info(f"已完成: {completed}/{len(pending_urls)}, 成功: {success_count}, 失败: {fail_count}")
    
    # 输出统计信息
    logger.info("=" * 60)
    logger.info("处理完成！统计信息：")
    logger.info(f"  总数量: {len(urls)}")
    logger.info(f"  已跳过: {skipped_count}")
    logger.info(f"  待处理: {len(pending_urls)}")
    logger.info(f"  成功: {success_count}")
    logger.info(f"  失败: {fail_count}")
    logger.info(f"  结果保存在: {OUTPUT_DIR}")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()

