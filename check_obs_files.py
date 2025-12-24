#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
检查OBS文件并更新Excel脚本
读取'核心数字人形象生成任务划分.xlsx'，检查每个digital_id在指定OBS目录下是否有对应文件
如果存在，将文件路径写回到'正白底视频'列
"""

import pandas as pd
import logging
import argparse
from typing import Optional
from datetime import datetime
from obs import ObsClient

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('check_obs_files.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class OBSFileChecker:
    """OBS文件检查器"""
    
    def __init__(self, obs_directory: str):
        """
        初始化OBS文件检查器
        
        Args:
            obs_directory: OBS目录路径（例如：staging_white_video）
        """
        self.excel_file = "数字人素材v1.1跑批1.xlsx"
        self.obs_directory = obs_directory
        self.obs_domain = "https://mip-spider.obs.cn-south-1.myhuaweicloud.com"
        
        # OBS配置
        self.obs_ak = "SFDDLWTCP3BEQUP0JPIK"
        self.obs_sk = "HGqOMwVce3sa0U0fjidtuKLPeKinxzfLFSuBUvYh"
        self.obs_bucket = "mip-spider"
        
        # 结果列名
        self.result_column = "正白底视频"
        
        # 文件扩展名（正白底视频应该是mp4）
        self.file_extension = "mp4"
        
        # 初始化OBS客户端
        self.obs_client = ObsClient(
            access_key_id=self.obs_ak,
            secret_access_key=self.obs_sk,
            server='https://obs.cn-south-1.myhuaweicloud.com'
        )
        
        # 存储Excel数据
        self.df = None
        
    def __del__(self):
        """析构函数，关闭OBS客户端"""
        if hasattr(self, 'obs_client'):
            self.obs_client.close()
    
    def read_excel_data(self) -> pd.DataFrame:
        """读取Excel数据"""
        try:
            self.df = pd.read_excel(self.excel_file)
            logger.info(f"成功读取Excel文件，共{len(self.df)}行数据")
            
            # 检查必要字段
            if 'digital_id' not in self.df.columns:
                raise ValueError("Excel文件中缺少'digital_id'列")
            
            # 如果结果列不存在，创建它
            if self.result_column not in self.df.columns:
                logger.info(f"Excel文件中不存在'{self.result_column}'列，将创建该列")
                self.df[self.result_column] = ''
            
            return self.df
        except Exception as e:
            logger.error(f"读取Excel文件失败: {e}")
            raise
    
    def check_obs_file_exists(self, obs_path: str) -> bool:
        """检查OBS文件是否存在"""
        try:
            # 使用OBS SDK检查文件是否存在
            result = self.obs_client.headObject(self.obs_bucket, obs_path)
            return result.status < 300
        except Exception as e:
            logger.debug(f"检查OBS文件失败 {obs_path}: {e}")
            return False
    
    def get_obs_url(self, obs_path: str) -> str:
        """获取OBS文件的完整URL"""
        return f"{self.obs_domain}/{obs_path}"
    
    def process_batch(self):
        """处理批量检查任务"""
        logger.info(f"开始检查OBS文件，目录: {self.obs_directory}")
        
        # 读取Excel数据
        df = self.read_excel_data()
        
        # 统计信息
        total_count = len(df)
        found_count = 0
        not_found_count = 0
        updated_count = 0
        skipped_count = 0
        
        # 遍历每一行
        for index, row in df.iterrows():
            try:
                digital_id = str(row['digital_id']).strip()
                
                # 跳过空的digital_id
                if not digital_id or digital_id.lower() == 'nan':
                    logger.warning(f"行{index}: digital_id为空，跳过")
                    skipped_count += 1
                    continue
                
                # 构建OBS文件路径
                obs_filename = f"{digital_id}.{self.file_extension}"
                obs_path = f"{self.obs_directory}/{obs_filename}"
                
                # 检查文件是否存在
                if self.check_obs_file_exists(obs_path):
                    # 文件存在，获取完整URL
                    obs_url = self.get_obs_url(obs_path)
                    
                    # 检查是否需要更新（如果已有值且相同，则跳过）
                    current_value = str(df.at[index, self.result_column]).strip()
                    if current_value == obs_url:
                        logger.debug(f"行{index}: 文件已存在且URL已更新，跳过 (digital_id: {digital_id})")
                        found_count += 1
                        continue
                    
                    # 更新Excel中的URL
                    df.at[index, self.result_column] = obs_url
                    found_count += 1
                    updated_count += 1
                    logger.info(f"行{index}: 文件存在，已更新URL (digital_id: {digital_id}, URL: {obs_url})")
                else:
                    # 文件不存在
                    not_found_count += 1
                    logger.debug(f"行{index}: 文件不存在 (digital_id: {digital_id}, 路径: {obs_path})")
                
                # 每处理100行输出一次进度
                if (index + 1) % 100 == 0:
                    logger.info(f"进度: {index + 1}/{total_count} (已找到: {found_count}, 未找到: {not_found_count}, 已更新: {updated_count})")
                    
            except Exception as e:
                logger.error(f"处理行{index}时出错: {e}")
                continue
        
        # 保存更新后的数据
        self.df = df
        output_file = self.save_updated_excel()
        
        # 输出统计信息
        logger.info("=" * 60)
        logger.info("处理完成！统计信息：")
        logger.info(f"  总行数: {total_count}")
        logger.info(f"  找到文件: {found_count}")
        logger.info(f"  未找到文件: {not_found_count}")
        logger.info(f"  已更新URL: {updated_count}")
        logger.info(f"  跳过行数: {skipped_count}")
        logger.info(f"  结果已保存到: {output_file}")
        logger.info("=" * 60)
    
    def save_updated_excel(self, output_file: Optional[str] = None) -> str:
        """保存更新后的Excel文件"""
        try:
            if output_file is None:
                # 生成输出文件名
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                base_name = self.excel_file.rsplit('.', 1)[0]
                output_file = f"{base_name}_updated_{timestamp}.xlsx"
            
            # 保存Excel文件
            self.df.to_excel(output_file, index=False)
            logger.info(f"已保存更新后的Excel文件: {output_file}")
            return output_file
        except Exception as e:
            logger.error(f"保存Excel文件失败: {e}")
            raise


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='检查OBS文件并更新Excel脚本')
    parser.add_argument('obs_directory', type=str,
                       help='OBS目录路径（例如：staging_white_video）')
    parser.add_argument('--excel', type=str, default="核心数字人形象生成任务划分.xlsx",
                       help='Excel文件路径（默认：核心数字人形象生成任务划分.xlsx）')
    parser.add_argument('--column', type=str, default="正白底视频",
                       help='结果列名（默认：正白底视频）')
    parser.add_argument('--extension', type=str, default="mp4",
                       help='文件扩展名（默认：mp4）')
    parser.add_argument('--output', type=str, default=None,
                       help='输出文件名（默认：自动生成）')
    
    args = parser.parse_args()
    
    try:
        checker = OBSFileChecker(args.obs_directory)
        
        # 如果指定了自定义参数，更新配置
        if args.excel != "核心数字人形象生成任务划分.xlsx":
            checker.excel_file = args.excel
        if args.column != "正白底视频":
            checker.result_column = args.column
        if args.extension != "mp4":
            checker.file_extension = args.extension
        
        checker.process_batch()
        
    except Exception as e:
        logger.error(f"脚本执行失败: {e}")
        raise


if __name__ == "__main__":
    main()


