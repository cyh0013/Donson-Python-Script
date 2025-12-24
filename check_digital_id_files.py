#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
检查数字人文件存在性脚本
检查'核心数字人形象生成任务划分.xlsx'表中的digital_id在指定目录下是否有对应的文件
参考batch_processor.py的实现方式
"""

import pandas as pd
import argparse
import logging
import os
from pathlib import Path
from typing import List, Optional, Tuple
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('check_files.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class FileChecker:
    """文件检查器"""
    
    def __init__(self, excel_file: str, target_dir: str, file_extensions: List[str] = None):
        """
        初始化文件检查器
        
        Args:
            excel_file: Excel文件路径
            target_dir: 目标目录路径
            file_extensions: 要检查的文件扩展名列表，如['jpg', 'mp4']，如果为None则检查所有常见扩展名
        """
        self.excel_file = excel_file
        self.target_dir = Path(target_dir)
        
        # 默认检查的扩展名
        if file_extensions is None:
            self.file_extensions = ['jpg', 'jpeg', 'png', 'mp4', 'avi', 'mov', 'webm']
        else:
            self.file_extensions = [ext.lstrip('.') for ext in file_extensions]  # 移除可能的点号
        
        # 存储原始和更新后的数据
        self.original_df = None
        self.updated_df = None
        
        # 验证目录是否存在
        if not self.target_dir.exists():
            logger.warning(f"目标目录不存在: {self.target_dir}，将尝试创建")
            try:
                self.target_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                logger.error(f"无法创建目录: {e}")
                raise
    
    def read_excel_data(self) -> pd.DataFrame:
        """读取Excel数据"""
        try:
            df = pd.read_excel(self.excel_file)
            logger.info(f"成功读取Excel文件，共{len(df)}行数据")
            logger.info(f"Excel列名: {list(df.columns)}")
            
            # 存储原始数据
            self.original_df = df.copy()
            self.updated_df = df.copy()
            return df
        except Exception as e:
            logger.error(f"读取Excel文件失败: {e}")
            raise
    
    def validate_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """验证数据"""
        # 检查是否有digital_id列
        if 'digital_id' not in df.columns:
            # 尝试查找类似的列名
            possible_cols = [col for col in df.columns if 'digital' in str(col).lower() or 'id' in str(col).lower()]
            if possible_cols:
                logger.warning(f"未找到digital_id列，找到可能的列: {possible_cols}")
                raise ValueError(f"Excel文件中缺少digital_id列，请检查列名。可能的列: {possible_cols}")
            else:
                raise ValueError("Excel文件中缺少digital_id列")
        
        # 过滤掉digital_id为空的行
        valid_df = df[df['digital_id'].notna()].copy()
        valid_df = valid_df[valid_df['digital_id'].astype(str).str.strip() != ''].copy()
        
        logger.info(f"有效数据行数: {len(valid_df)} (过滤掉空digital_id后)")
        
        return valid_df
    
    def check_file_exists(self, digital_id: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        检查指定digital_id的文件是否存在
        
        Returns:
            (文件是否存在, 找到的文件路径, 文件扩展名)
        """
        digital_id_str = str(digital_id).strip()
        
        # 尝试所有扩展名
        for ext in self.file_extensions:
            # 尝试小写扩展名
            filename = f"{digital_id_str}.{ext.lower()}"
            file_path = self.target_dir / filename
            if file_path.exists() and file_path.is_file():
                return True, str(file_path), ext.lower()
            
            # 尝试大写扩展名
            filename = f"{digital_id_str}.{ext.upper()}"
            file_path = self.target_dir / filename
            if file_path.exists() and file_path.is_file():
                return True, str(file_path), ext.upper()
        
        return False, None, None
    
    def check_single_file(self, row_index: int, digital_id: str) -> dict:
        """检查单个文件"""
        exists, file_path, extension = self.check_file_exists(digital_id)
        
        return {
            'row_index': row_index,
            'digital_id': digital_id,
            'file_exists': exists,
            'file_path': file_path,
            'file_extension': extension
        }
    
    def process_batch(self, max_workers: int = 10, update_excel: bool = True):
        """处理批量检查任务"""
        logger.info(f"开始检查文件存在性，目标目录: {self.target_dir}")
        logger.info(f"检查的文件扩展名: {self.file_extensions}")
        
        # 读取和验证数据
        df = self.read_excel_data()
        valid_df = self.validate_data(df)
        
        if len(valid_df) == 0:
            logger.warning("没有有效数据需要检查")
            return
        
        # 并行检查文件
        results = []
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = []
            for index, row in valid_df.iterrows():
                digital_id = row['digital_id']
                future = executor.submit(self.check_single_file, int(index), digital_id)
                futures.append(future)
            
            # 收集结果
            for future in as_completed(futures):
                try:
                    result = future.result()
                    results.append(result)
                    
                    status = "存在" if result['file_exists'] else "不存在"
                    logger.info(f"行{result['row_index']}: digital_id={result['digital_id']}, 文件{status}")
                    if result['file_exists']:
                        logger.debug(f"  文件路径: {result['file_path']}")
                except Exception as e:
                    logger.error(f"检查文件时出错: {e}")
        
        # 统计结果
        exists_count = sum(1 for r in results if r['file_exists'])
        missing_count = len(results) - exists_count
        logger.info(f"检查完成: 存在={exists_count}, 不存在={missing_count}, 总计={len(results)}")
        
        # 更新Excel
        if update_excel:
            self.update_excel_with_results(results)
            output_file = self.save_updated_excel()
            if output_file:
                logger.info(f"结果已保存到: {output_file}")
            else:
                logger.error("保存Excel文件失败")
        
        return results
    
    def update_excel_with_results(self, results: List[dict]):
        """使用检查结果更新Excel数据"""
        try:
            # 确保有结果列
            if 'file_exists' not in self.updated_df.columns:
                self.updated_df['file_exists'] = ''
            if 'file_path' not in self.updated_df.columns:
                self.updated_df['file_path'] = ''
            if 'file_extension' not in self.updated_df.columns:
                self.updated_df['file_extension'] = ''
            
            # 更新结果
            for result in results:
                row_index = result['row_index']
                self.updated_df.at[row_index, 'file_exists'] = '是' if result['file_exists'] else '否'
                self.updated_df.at[row_index, 'file_path'] = result['file_path'] if result['file_path'] else ''
                self.updated_df.at[row_index, 'file_extension'] = result['file_extension'] if result['file_extension'] else ''
            
            logger.info("已更新Excel数据")
        except Exception as e:
            logger.error(f"更新Excel数据失败: {e}")
            raise
    
    def save_updated_excel(self, output_file: str = None):
        """保存更新后的Excel文件"""
        try:
            if output_file is None:
                # 生成输出文件名
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                base_name = Path(self.excel_file).stem
                output_file = f"{base_name}_检查结果_{timestamp}.xlsx"
            
            # 保存Excel文件
            self.updated_df.to_excel(output_file, index=False)
            logger.info(f"已保存更新后的Excel文件: {output_file}")
            return output_file
        except Exception as e:
            logger.error(f"保存Excel文件失败: {e}")
            return None


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description='检查数字人文件存在性脚本',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 检查默认扩展名（jpg, jpeg, png, mp4等）
  python check_digital_id_files.py "核心数字人形象生成任务划分.xlsx" ./target_dir
  
  # 只检查jpg和mp4文件
  python check_digital_id_files.py "核心数字人形象生成任务划分.xlsx" ./target_dir --ext jpg mp4
  
  # 不更新Excel，只输出日志
  python check_digital_id_files.py "核心数字人形象生成任务划分.xlsx" ./target_dir --no-update
  
  # 使用更多并发线程
  python check_digital_id_files.py "核心数字人形象生成任务划分.xlsx" ./target_dir --workers 20
        """
    )
    parser.add_argument('excel_file', help='Excel文件路径')
    parser.add_argument('target_dir', help='目标目录路径')
    parser.add_argument('--ext', '--extensions', nargs='+', 
                       help='要检查的文件扩展名列表，如: --ext jpg mp4 png')
    parser.add_argument('--workers', type=int, default=10, 
                       help='并行工作线程数（默认: 10）')
    parser.add_argument('--no-update', action='store_true',
                       help='不更新Excel文件，只输出日志')
    
    args = parser.parse_args()
    
    try:
        checker = FileChecker(
            excel_file=args.excel_file,
            target_dir=args.target_dir,
            file_extensions=args.ext
        )
        checker.process_batch(
            max_workers=args.workers,
            update_excel=not args.no_update
        )
    except Exception as e:
        logger.error(f"检查任务执行失败: {e}")
        raise


if __name__ == "__main__":
    main()

