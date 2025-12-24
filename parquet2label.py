#!usr/bin/python
# -*- coding: utf-8 -*-
import requests
import json
import pymysql
from datetime import datetime, timedelta
import pandas as pd
import os
from requests_toolbelt import MultipartEncoder
import argparse
from typing import List, Dict, Any
import s3fs
import pyarrow.parquet as pq

# ================== 全局参数 ==================
DB_CONFIG = {
    'host': '172.18.232.60',
    # 'host': '172.18.232.127',
    'port': 9030,
    'user': 'admin',
    'password': 'Pwd@1qaz&',
    'database': 'mip_ads'
}

S3_CONFIG = {
    "base_uri": "s3://donson-mip-data-warehouse/prod/mlm",
    "s3.access_key": "SFDDLWTCP3BEQUP0JPIK",
    "s3.secret_key": "HGqOMwVce3sa0U0fjidtuKLPeKinxzfLFSuBUvYh",
    "format": "parquet",
    "fs.s3a.list.version": "1",
    "s3.endpoint": "obs.cn-south-1.myhuaweicloud.com",
    "s3.region": "cn-south-1"
}

WECHAT_CONFIG = {
    'key': '58c224d8-9f5a-4448-9b6b-c12be43b3648',
    # 'key':'b1422547-bc7e-44b3-961e-2d6d64c9da4f', #测试
    'base_url': 'https://qyapi.weixin.qq.com/cgi-bin/webhook',
    'max_file_size': 20  # MB
}


class WechatBot:
    def __init__(self):
        self.key = WECHAT_CONFIG['key']
        self.base_url = WECHAT_CONFIG['base_url']
        self.send_url = f'{self.base_url}/send?key={self.key}'
        self.upload_url = f'{self.base_url}/upload_media?key={self.key}&type=file'
        self.headers = {"content-type": "application/json"}

    def upload_file(self, file_path: str) -> str:
        """上传文件到企业微信"""
        try:
            filename = os.path.basename(file_path)
            multipart = MultipartEncoder(
                fields={
                    'filename': filename,
                    'filelength': '',
                    'name': 'media',
                    'media': (filename, open(file_path, 'rb'), 'application/octet-stream')
                },
                boundary='-------------------------acebdf13572468'
            )
            headers = {**self.headers, 'Content-Type': multipart.content_type}
            resp = requests.post(self.upload_url, headers=headers, data=multipart)
            json_res = resp.json()

            if json_res.get('media_id'):
                print(f"文件上传成功: {file_path}")
                return json_res['media_id']
            raise Exception(f"上传失败: {json_res}")
        except Exception as e:
            print(f"文件上传失败 {file_path}: {e}")
            return ""

    def send_file(self, file_path: str, df: pd.DataFrame) -> None:
        """发送文件到企业微信群"""
        try:
            size_mb = os.path.getsize(file_path) / 1024 / 1024
            if size_mb <= WECHAT_CONFIG['max_file_size']:
                self._send_single_file(file_path)
            else:
                self._send_split_files(file_path, df)
        finally:
            if os.path.exists(file_path):
                os.remove(file_path)

    def _send_single_file(self, file_path: str) -> None:
        """发送单个文件"""
        media_id = self.upload_file(file_path)
        if media_id:
            msg = {"msgtype": "file", "file": {"media_id": media_id}}
            requests.post(self.send_url, headers=self.headers, json=msg)

    def _send_split_files(self, file_path: str, df: pd.DataFrame) -> None:
        """分割并发送大文件"""
        size_mb = os.path.getsize(file_path) / 1024 / 1024
        num_parts = int(size_mb // WECHAT_CONFIG['max_file_size']) + 1
        rows_per_part = len(df) // num_parts + 1

        for i in range(num_parts):
            start_idx = i * rows_per_part
            end_idx = min((i + 1) * rows_per_part, len(df))
            part_df = df.iloc[start_idx:end_idx]

            part_file = file_path.replace(".csv", f"_{i + 1}.csv")
            part_df.to_csv(part_file, index=False, encoding='utf-8')

            self._send_single_file(part_file)
            os.remove(part_file)

    def send_message(self, content: str, mentioned_list: List[str] = None) -> bool:
        """发送文本消息"""
        msg = {
            "msgtype": "text",
            "text": {
                "content": content,
                "mentioned_list": mentioned_list or []
            }
        }
        try:
            requests.post(self.send_url, headers=self.headers, json=msg)
            return True
        except Exception as e:
            print(f"消息发送失败: {e}")
            return False


def extract_hierarchy(table_name: str) -> str:
    """
    从table_name中提取hierarchy（第一个"_"之前的部分）
    
    Args:
        table_name: 表名，例如 dim_label_bgm_tag_daily_ss
        
    Returns:
        hierarchy，例如 dim
    """
    if '_' in table_name:
        return table_name.split('_')[0]
    else:
        # 如果没有下划线，返回空字符串或整个表名
        return table_name


def get_data_from_s3_direct(table_name: str, hierarchy: str = None, dt: str = None) -> pd.DataFrame:
    """
    直接从S3读取parquet文件（方法1：使用s3fs + pyarrow）
    
    Args:
        table_name: 表名
        hierarchy: 目录层级（从table_name第一个"_"之前提取）
        dt: 日期分区，如果指定则只读取该dt的数据，否则读取所有dt的数据
    """
    try:
        # 如果没有提供hierarchy，从table_name中提取
        if hierarchy is None:
            hierarchy = extract_hierarchy(table_name)
        
        # 构建S3路径
        base_uri = S3_CONFIG["base_uri"]
        if dt:
            # 如果指定了dt，只读取该dt的数据
            s3_dir = f"{base_uri}/{hierarchy}/{table_name}/dt={dt}/"
            print(f"指定dt分区: {dt}，路径: {s3_dir}")
        else:
            # 如果没指定dt，读取所有dt的数据
            s3_dir = f"{base_uri}/{hierarchy}/{table_name}/"
            print(f"未指定dt分区，将读取所有dt的数据，路径: {s3_dir}")

        # 配置s3fs
        fs = s3fs.S3FileSystem(
            key=S3_CONFIG["s3.access_key"],
            secret=S3_CONFIG["s3.secret_key"],
            endpoint_url=f"https://{S3_CONFIG['s3.endpoint']}",
            client_kwargs={'region_name': S3_CONFIG['s3.region']}
        )

        # 列出所有文件（递归查找子文件夹，不限制扩展名）
        # 使用 ** 递归匹配所有子目录中的文件
        all_files = fs.glob(f"{s3_dir}**/*")
        
        # 如果递归查找没找到，也尝试当前目录
        if not all_files:
            all_files = fs.glob(f"{s3_dir}*")

        if not all_files:
            print(f"警告: 在 {s3_dir} 下未找到任何文件（包括子文件夹）")
            return pd.DataFrame()

        # 过滤出文件（排除目录），并尝试识别 parquet 文件
        parquet_files = []
        for file_path in all_files:
            # 跳过目录（s3fs glob 可能返回目录）
            try:
                if fs.isfile(file_path):
                    # 尝试读取文件，如果能成功读取为 parquet 格式，就认为是 parquet 文件
                    try:
                        # 先尝试读取文件头来判断是否是 parquet 文件
                        with fs.open(file_path, 'rb') as f:
                            # 读取 parquet 文件的魔数（前4字节应该是 "PAR1"）
                            magic = f.read(4)
                            if magic == b'PAR1':
                                parquet_files.append(file_path)
                    except Exception:
                        # 如果读取失败，跳过该文件
                        continue
            except Exception:
                continue

        if not parquet_files:
            print(f"警告: 在 {s3_dir} 下未找到parquet文件（包括子文件夹，已检查所有文件）")
            return pd.DataFrame()

        print(f"找到 {len(parquet_files)} 个parquet文件")

        # 读取所有parquet文件并合并
        dfs = []
        for file_path in parquet_files:
            try:
                print(f"正在读取: {file_path}")
                df = pd.read_parquet(f"s3://{file_path}", filesystem=fs)
                dfs.append(df)
            except Exception as e:
                print(f"警告: 读取文件 {file_path} 失败: {e}，跳过该文件")
                continue

        # 合并所有DataFrame
        if dfs:
            result_df = pd.concat(dfs, ignore_index=True)
            print(f"成功读取数据，共 {len(result_df)} 行，{len(result_df.columns)} 列")
            print(f"字段列表: {', '.join(result_df.columns.tolist())}")
            return result_df
        else:
            return pd.DataFrame()

    except Exception as e:
        print(f"直接从S3读取失败: {e}")
        raise


def get_data_from_sql(table_name: str, hierarchy: str = None, dt: str = None) -> pd.DataFrame:
    """
    通过SQL从S3获取数据（方法2：使用SELECT *自动获取所有字段）
    
    Args:
        table_name: 表名
        hierarchy: 目录层级（从table_name第一个"_"之前提取）
        dt: 日期分区，如果指定则只读取该dt的数据，否则读取所有dt的数据
    """
    try:
        # 如果没有提供hierarchy，从table_name中提取
        if hierarchy is None:
            hierarchy = extract_hierarchy(table_name)
        
        # 构建S3 URI
        base_uri = S3_CONFIG["base_uri"]
        if dt:
            # 如果指定了dt，只读取该dt的数据
            s3_uri = f"{base_uri}/{hierarchy}/{table_name}/{dt}/*"
        else:
            # 如果没指定dt，读取所有dt的数据
            s3_uri = f"{base_uri}/{hierarchy}/{table_name}/*"
        
        conn = pymysql.connect(**DB_CONFIG)
        cursor = conn.cursor()
        
        # 构建S3参数，包含uri
        s3_params_dict = {k: v for k, v in S3_CONFIG.items() if k != "base_uri"}
        s3_params_dict["uri"] = s3_uri
        s3_params = ',\n'.join([f'"{k}" = "{v}"' for k, v in s3_params_dict.items()])
        
        # 使用 SELECT * 自动获取所有字段
        query_sql = f'''
            SELECT *
            FROM s3({s3_params})
        '''
        print(f"执行SQL: {query_sql}")
        cursor.execute(query_sql)
        result = cursor.fetchall()

        # 动态获取列名
        columns = [desc[0] for desc in cursor.description]
        print(f"自动获取到字段: {', '.join(columns)}")

        df = pd.DataFrame(result, columns=columns)
        return df
    except Exception as e:
        print(f"数据获取失败: {e}")
        raise
    finally:
        cursor.close()
        conn.close()


def get_data(table_name: str, use_direct_s3: bool = False, hierarchy: str = None, dt: str = None) -> pd.DataFrame:
    """
    从数据库或S3获取数据

    Args:
        table_name: 表名
        use_direct_s3: 是否直接读取S3（True）还是通过SQL（False）
        hierarchy: 目录层级（从table_name第一个"_"之前提取）
        dt: 日期分区，如果指定则只读取该dt的数据，否则读取所有dt的数据
    """
    if use_direct_s3:
        return get_data_from_s3_direct(table_name, hierarchy=hierarchy, dt=dt)
    else:
        return get_data_from_sql(table_name, hierarchy=hierarchy, dt=dt)


def main():
    parser = argparse.ArgumentParser(description='BGM数据导出工具')
    parser.add_argument('--table_name', type=str, required=True, help='表名', default='dim_label_bgm_tag_daily_ss')
    parser.add_argument('--dt', type=str, default=None, help='日期分区（可选），如果指定则只导出该dt的数据，否则导出所有dt的数据')
    parser.add_argument('--use_direct_s3', action='store_true', help='是否直接读取S3文件（默认通过SQL）')
    args = parser.parse_args()
    format_date = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')

    try:
        # 从table_name提取hierarchy
        hierarchy = extract_hierarchy(args.table_name)
        print(f"表名: {args.table_name}, hierarchy: {hierarchy}, dt: {args.dt or '全部'}")
        
        # 获取数据
        df = get_data(args.table_name, use_direct_s3=args.use_direct_s3, hierarchy=hierarchy, dt=args.dt)
        data_count = len(df)

        print(f"获取到数据 {data_count} 条")

        if df.empty:
            print("数据为空，跳过导出")
            return

        # 检查数据量是否超过10条
        if data_count > 10:
            print(f"数据量超过10条，开始导出数据...")

            # 保存文件
            save_path = os.path.dirname(os.path.abspath(__file__))
            file_name = f'{args.table_name}_数据导出_{format_date}.csv'
            file_path = os.path.join(save_path, file_name)

            # 使用DataFrame的所有列，不硬编码字段
            df.to_csv(file_path, index=False, encoding='utf-8')
            print(f"文件已保存: {file_path}")
            print(f"导出字段: {', '.join(df.columns.tolist())}")

            # 发送文件
            wechat = WechatBot()
            wechat.send_file(file_path, df)
            print(f"数据导出完成，共导出 {data_count} 条数据")
        else:
            print(f"数据量仅有 {data_count} 条，未超过10条阈值，跳过导出环节")

    except Exception as e:
        print(f"处理失败: {e}")
        raise


if __name__ == "__main__":
    main()

