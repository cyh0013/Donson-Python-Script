#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
人物形象证件照图片生成脚本

功能：
1. 生成50条提示词
2. 调用API生成图片
3. 轮询任务状态直到完成
4. 下载图片到本地
5. 将结果写入Excel

使用方式：
  python generate_portrait_images.py
"""

import os
import sys
import time
import random
import requests
import logging
from typing import Dict, List, Optional
from pathlib import Path
from urllib.parse import urlparse

try:
    import pandas as pd
except ImportError:
    print("错误：需要安装 pandas 库")
    print("请运行: pip install pandas openpyxl")
    sys.exit(1)

# 导入提示词生成器
from generate_portrait_prompt import PromptGenerator

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('generate_portrait_images.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# API配置
API_BASE_URL = "https://api.apimart.ai/v1"
API_KEY = "sk-pkeAyUndTEIRuE6M6tGqJ5tR53nDKVBxS38Xry0YlHvPlp7Y"
MODEL = "doubao-seedance-4-5"
IMAGE_SIZE = "1:1"

# 目录配置
OUTPUT_DIR = "txt2white_image"


class ImageGenerator:
    """图片生成器"""
    
    def __init__(self):
        """初始化生成器"""
        self.session = requests.Session()
        self.session.headers.update({
            'Authorization': f'Bearer {API_KEY}',
            'Content-Type': 'application/json'
        })
        
        # 创建输出目录
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        
        # 提示词生成器
        self.prompt_generator = PromptGenerator()
    
    def generate_image(self, prompt: str, negative_prompt: str = "") -> Optional[str]:
        """
        调用API生成图片
        
        Args:
            prompt: 提示词
            negative_prompt: 负面提示词
        
        Returns:
            task_id 或 None（如果失败）
        """
        try:
            # 组合提示词和负面提示词
            full_prompt = prompt
            if negative_prompt:
                full_prompt = f"{prompt} | 负面提示词:{negative_prompt}"
            
            url = f"{API_BASE_URL}/images/generations"
            data = {
                "model": MODEL,
                "prompt": full_prompt,
                "size": IMAGE_SIZE,
                "n": 1
            }
            
            logger.info(f"调用生成接口，提示词: {prompt[:50]}...")
            response = self.session.post(url, json=data, timeout=60)
            response.raise_for_status()
            
            result = response.json()
            
            if result.get('code') == 200 and result.get('data'):
                task_info = result['data'][0]
                task_id = task_info.get('task_id')
                if task_id:
                    logger.info(f"任务提交成功，task_id: {task_id}")
                    return task_id
                else:
                    logger.error(f"未获取到task_id，响应: {result}")
                    return None
            else:
                logger.error(f"API调用失败，响应: {result}")
                return None
                
        except Exception as e:
            logger.error(f"调用生成接口失败: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def query_task_status(self, task_id: str) -> Optional[Dict]:
        """
        查询任务状态
        
        Args:
            task_id: 任务ID
        
        Returns:
            任务结果字典或None（如果还在处理中）
        """
        try:
            url = f"{API_BASE_URL}/tasks/{task_id}"
            response = self.session.get(url, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            
            if result.get('code') == 200 and result.get('data'):
                task_data = result['data']
                status = task_data.get('status')
                
                if status == 'completed':
                    logger.info(f"任务完成: {task_id}")
                    return task_data
                elif status in ['submitted', 'processing', 'pending']:
                    progress = task_data.get('progress', 0)
                    logger.debug(f"任务进行中: {task_id}, 进度: {progress}%")
                    return None
                else:
                    logger.warning(f"任务状态异常: {task_id}, 状态: {status}")
                    return None
            else:
                logger.error(f"查询任务状态失败，响应: {result}")
                return None
                
        except Exception as e:
            logger.error(f"查询任务状态失败: {e}")
            return None
    
    def wait_for_task_completion(self, task_id: str, max_wait_time: int = 300, poll_interval: int = 5) -> Optional[Dict]:
        """
        等待任务完成
        
        Args:
            task_id: 任务ID
            max_wait_time: 最大等待时间（秒）
            poll_interval: 轮询间隔（秒）
        
        Returns:
            任务结果字典或None（如果超时）
        """
        start_time = time.time()
        
        while time.time() - start_time < max_wait_time:
            result = self.query_task_status(task_id)
            
            if result:
                return result
            
            time.sleep(poll_interval)
        
        logger.error(f"任务超时: {task_id}")
        return None
    
    def download_image(self, image_url: str, save_path: str) -> bool:
        """
        下载图片
        
        Args:
            image_url: 图片URL
            save_path: 保存路径
        
        Returns:
            是否成功
        """
        try:
            logger.info(f"正在下载图片: {image_url}")
            response = self.session.get(image_url, timeout=60, stream=True)
            response.raise_for_status()
            
            with open(save_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            logger.info(f"图片下载完成: {save_path}")
            return True
            
        except Exception as e:
            logger.error(f"下载图片失败: {e}")
            return False
    
    def extract_digital_id(self, task_id: str) -> str:
        """
        从task_id提取digital_id（去掉task_前缀）
        
        Args:
            task_id: 任务ID，格式如 task_01KCXBR20970MJDF1NSYSHJMNG
        
        Returns:
            digital_id，如 01KCXBR20970MJDF1NSYSHJMNG
        """
        if task_id.startswith('task_'):
            return task_id[5:]  # 去掉 'task_' 前缀
        return task_id
    
    def process_single_prompt(self, prompt: str, negative_prompt: str, dimension_values: Dict) -> Optional[Dict]:
        """
        处理单条提示词：生成图片、下载、返回结果
        
        Args:
            prompt: 提示词
            negative_prompt: 负面提示词
            dimension_values: 维度值字典
        
        Returns:
            结果字典或None
        """
        # 生成图片
        task_id = self.generate_image(prompt, negative_prompt)
        if not task_id:
            return None
        
        # 提取digital_id
        digital_id = self.extract_digital_id(task_id)
        
        # 等待任务完成
        logger.info(f"等待任务完成: {task_id}")
        task_result = self.wait_for_task_completion(task_id)
        
        if not task_result:
            logger.error(f"任务未完成: {task_id}")
            return None
        
        # 获取图片URL
        result_data = task_result.get('result', {})
        images = result_data.get('images', [])
        
        if not images or not images[0].get('url'):
            logger.error(f"未获取到图片URL: {task_id}")
            return None
        
        image_urls = images[0].get('url', [])
        if not image_urls:
            logger.error(f"图片URL列表为空: {task_id}")
            return None
        
        image_url = image_urls[0]
        
        # 下载图片
        save_path = os.path.join(OUTPUT_DIR, f"{digital_id}.jpg")
        if not self.download_image(image_url, save_path):
            return None
        
        # 构建结果
        result = {
            'digital_id': digital_id,
            'file_path': f"{OUTPUT_DIR}/{digital_id}.jpg",
            'prompt': prompt,
            'negative_prompt': negative_prompt,
            **dimension_values  # 包含所有维度值
        }
        
        return result
    
    def process_batch(self, count: int = 50):
        """批量处理提示词"""
        logger.info("=" * 60)
        logger.info(f"开始批量生成图片，共 {count} 条提示词")
        logger.info("=" * 60)
        
        # 生成提示词
        logger.info(f"\n正在生成 {count} 条提示词...")
        prompts_data = self.prompt_generator.generate_prompts(count)
        
        results = []
        success_count = 0
        fail_count = 0
        
        for idx, prompt_item in enumerate(prompts_data, 1):
            logger.info(f"\n[{idx}/{count}] 处理第 {idx} 条提示词")
            logger.info(f"提示词: {prompt_item['提示词']}")
            
            prompt = prompt_item['提示词']
            negative = prompt_item['负面提示词']
            dimension_values = prompt_item.get('维度值', {})
            
            # 处理单条提示词
            result = self.process_single_prompt(prompt, negative, dimension_values)
            
            if result:
                results.append(result)
                success_count += 1
                logger.info(f"处理成功: {result['digital_id']}")
            else:
                fail_count += 1
                logger.error(f"处理失败: 第 {idx} 条")
            
            # 避免请求过快，稍作延迟
            if idx < count:
                time.sleep(2)
        
        # 保存结果到Excel
        if results:
            self.save_results_to_excel(results)
        
        # 输出统计
        logger.info("\n" + "=" * 60)
        logger.info("批量处理完成")
        logger.info(f"成功: {success_count}")
        logger.info(f"失败: {fail_count}")
        logger.info("=" * 60)
    
    def save_results_to_excel(self, results: List[Dict]):
        """保存结果到Excel"""
        try:
            # 构建DataFrame
            df = pd.DataFrame(results)
            
            # 重新排列列的顺序，让重要信息在前
            # 维度值列：age, gender, ethnicity, body_type, quality, hairstyle, clothing
            # 其他列：digital_id, file_path, prompt, negative_prompt, background, composition
            columns_order = [
                'digital_id',
                'file_path',
                'age',
                'gender',
                'ethnicity',
                'body_type',
                'quality',
                'hairstyle',
                'clothing',
                'background',
                'composition',
                'prompt',
                'negative_prompt'
            ]
            
            # 添加其他列（如果有）
            other_columns = [col for col in df.columns if col not in columns_order]
            columns_order.extend(other_columns)
            
            # 只保留存在的列
            columns_order = [col for col in columns_order if col in df.columns]
            df = df[columns_order]
            
            # 保存Excel
            output_file = f"portrait_images_result_{int(time.time())}.xlsx"
            df.to_excel(output_file, index=False, engine='openpyxl')
            logger.info(f"结果已保存到: {output_file}")
            
        except Exception as e:
            logger.error(f"保存Excel失败: {e}")
            import traceback
            traceback.print_exc()


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description='人物形象证件照图片生成脚本')
    parser.add_argument('--count', type=int, default=50,
                       help='生成图片数量（默认: 50）')
    parser.add_argument('--seed', type=int, default=None,
                       help='随机种子（用于可重复生成）')
    
    args = parser.parse_args()
    
    # 设置随机种子
    if args.seed is not None:
        random.seed(args.seed)
        logger.info(f"使用随机种子: {args.seed}")
    
    try:
        generator = ImageGenerator()
        generator.process_batch(count=args.count)
        
    except KeyboardInterrupt:
        logger.warning("\n用户中断")
        sys.exit(1)
    except Exception as e:
        logger.error(f"处理失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

