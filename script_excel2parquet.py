import argparse
import datetime
import logging
import os
import chardet

import pandas as pd

from dowl.common_utils import init_logging
from dowl.connector import new_obs_connector


def detect_encoding(file_path: str) -> str:
    """
    检测文件编码
    """
    with open(file_path, 'rb') as f:
        raw_data = f.read()

        # 先做 BOM 检测（比 chardet 更可靠）
        if raw_data.startswith(b"\xff\xfe\x00\x00"):
            logging.info("检测到 BOM: utf-32-le")
            return 'utf-32-le'
        if raw_data.startswith(b"\x00\x00\xfe\xff"):
            logging.info("检测到 BOM: utf-32-be")
            return 'utf-32-be'
        if raw_data.startswith(b"\xff\xfe"):
            logging.info("检测到 BOM: utf-16-le")
            return 'utf-16-le'
        if raw_data.startswith(b"\xfe\xff"):
            logging.info("检测到 BOM: utf-16-be")
            return 'utf-16-be'
        if raw_data.startswith(b"\xef\xbb\xbf"):
            logging.info("检测到 BOM: utf-8-sig")
            return 'utf-8-sig'
        result = chardet.detect(raw_data)
        encoding = (result.get('encoding') or '').lower() if result else ''
        confidence = float(result.get('confidence') or 0.0)

        # 优先考虑 UTF-8 / UTF-8-SIG：许多工具导出的 CSV 实际是 UTF-8
        for enc in ['utf-8', 'utf-8-sig']:
            try:
                raw_data.decode(enc)
                logging.info(f"优先采用编码: {enc}")
                return enc
            except UnicodeDecodeError:
                pass

        # 对 chardet 结果做保护：latin-1/cp1252 常常是误判，能解码一切但会产生乱码
        if encoding and encoding not in ['iso-8859-1', 'latin-1', 'windows-1252', 'cp1252'] and confidence >= 0.7:
            logging.info(f"检测到编码: {encoding} (置信度: {confidence:.2f})")
            return encoding

        # 回退到常见中文编码并选择第一个可无错解码的编码
        for enc in ['gb18030', 'gbk', 'gb2312', 'cp936', 'latin-1']:
            try:
                raw_data.decode(enc)
                logging.info(f"回退采用编码: {enc}")
                return enc
            except UnicodeDecodeError:
                continue

        # 最后防御：仍无法确定则返回 utf-8，后续读取时会继续多编码尝试
        logging.warning("无法可靠确定文件编码，回退 utf-8")
        return 'utf-8'


def _looks_like_mojibake(text: str) -> bool:
    """
    粗略检测是否存在 UTF-8 被按 latin-1/gbk 误解码后的常见乱码片段。
    """
    if not text:
        return False
    suspicious_tokens = ['?', '?', '?', '?', '?', '¤', '?']
    score = sum(text.count(tok) for tok in suspicious_tokens)
    return score >= 3


def read_csv_with_encoding(file_path: str) -> pd.DataFrame:
    """
    使用自动检测的编码读取CSV文件
    """
    detected = detect_encoding(file_path)

    # 组合一个更稳健的尝试序列，去重并保持顺序
    candidates = []
    for enc in [
        detected,
        'utf-8', 'utf-8-sig',
        'utf-16-le', 'utf-16-be', 'utf-16',
        'utf-32-le', 'utf-32-be', 'utf-32',
        'gb18030', 'gbk', 'gb2312', 'cp936',
        'cp1252', 'latin-1'
    ]:
        if enc and enc not in candidates:
            candidates.append(enc)

    last_error: Exception | None = None
    single_byte_encodings = {'latin-1', 'iso-8859-1', 'cp1252', 'windows-1252'}
    for enc in candidates:
        try:
            # 兼容不同 pandas 版本的编码错误参数
            try:
                df = pd.read_csv(file_path, encoding=enc, encoding_errors='strict')
            except TypeError:
                df = pd.read_csv(file_path, encoding=enc)
            # 取前几行文本做乱码启发式检查
            sample = ''
            try:
                obj_cols = [c for c in df.columns if df[c].dtype == 'object']
                if obj_cols:
                    head = df[obj_cols].head(20).astype(str)
                    sample = '\n'.join([' '.join(row) for row in head.values.tolist()])
            except Exception:
                pass
            # 只对单字节编码做乱码判定，避免误伤 utf-8/utf-16
            if enc in single_byte_encodings and _looks_like_mojibake(sample):
                logging.warning(f"编码 {enc} 读取可能存在乱码，继续尝试其它编码")
                continue
            logging.info(f"成功使用编码 {enc} 读取文件: {file_path}")
            return df
        except (UnicodeDecodeError, UnicodeError, ValueError) as e:
            last_error = e
            continue

    # 最后兜底：用 utf-8-sig 宽松模式尽量读取，避免任务整体失败
    try:
        try:
            df = pd.read_csv(file_path, encoding='utf-8-sig', encoding_errors='replace', on_bad_lines='skip')
        except TypeError:
            # 旧版 pandas 兼容
            df = pd.read_csv(file_path, encoding='utf-8-sig', engine='python')
        logging.warning(f"已使用 utf-8-sig(宽松) 兜底读取: {file_path}")
        return df
    except Exception as e:
        last_error = e

    logging.error(f"无法正确读取文件 {file_path}，所有编码尝试均失败或产生明显乱码")
    if last_error:
        raise last_error
    raise UnicodeError(f"无法解码文件 {file_path}")


def read_xlsx(file_path: str) -> pd.DataFrame:
    """
    读取 xlsx 文件
    """
    try:
        df = pd.read_excel(file_path, engine='openpyxl')
        logging.info(f"成功读取 xlsx 文件: {file_path}")
        return df
    except ImportError:
        try:
            # 如果没有 openpyxl，尝试使用 xlrd（仅支持旧格式）
            df = pd.read_excel(file_path, engine='xlrd')
            logging.info(f"成功使用 xlrd 读取 xlsx 文件: {file_path}")
            return df
        except ImportError:
            logging.error("缺少 xlsx 支持库，请安装 openpyxl 或 xlrd")
            raise ImportError("需要安装 openpyxl 来支持 xlsx 格式")
    except Exception as e:
        logging.error(f"读取 xlsx 文件失败: {file_path}, 错误: {e}")
        raise


def read_file_by_extension(file_path: str) -> pd.DataFrame:
    """
    根据文件扩展名选择对应的读取方式
    """
    file_ext = os.path.splitext(file_path)[1].lower()
    if file_ext == '.csv':
        return read_csv_with_encoding(file_path)
    elif file_ext in ['.xlsx', '.xls']:
        return read_xlsx(file_path)
    else:
        raise ValueError(f"不支持的文件格式: {file_ext}")


if __name__ == '__main__':
    init_logging()

    parser = argparse.ArgumentParser()
    parser.add_argument('--dt', type=str, default="2025-12-10", help="日期 默认昨天")
    parser.add_argument('--interval_day', type=int, default=2, help="扫描间隔天数")
    parser.add_argument('--bucket_name', type=str, default="donson-mip-data-warehouse", help='obs桶名')
    parser.add_argument('--source_path', type=str, default="prod/mlm/dim/dim_staging_bgm_tx_tag_daily_inc/", help='来源目录')
    parser.add_argument('--target_path', type=str, default="prod/mlm/dim/dim_bgm_tx_tag_daily_inc/", help='目标目录')

    parse_args = parser.parse_args()
    logging.info(parse_args)
    dt = parse_args.dt
    interval_day = parse_args.interval_day
    bucket_name = parse_args.bucket_name
    source_path = parse_args.source_path
    target_path = parse_args.target_path
    dir_local_path = "temp_"+parse_args.source_path.split("/")[-2]+"_"+datetime.datetime.now().strftime("%Y%m%d%H%M%S")

    conn = new_obs_connector()
    # 计算基准日期：优先使用传入的 dt，否则默认昨天
    base_dt_str = dt if dt else (datetime.datetime.today() - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    base_dt = datetime.datetime.strptime(base_dt_str, "%Y-%m-%d")
    # for循环 base_dt - interval_day 的每一天
    for i in range(interval_day):
        cur_dt_str = (base_dt - datetime.timedelta(days=i)).strftime("%Y-%m-%d")
        source_path_with_dt = source_path + "dt=" + cur_dt_str + "/"
        target_path_with_dt = target_path + "dt=" + cur_dt_str + "/"

        # 如果下载成功，则将文件转换为parquet格式
        if not conn.is_exists(bucket_name, source_path_with_dt):
            logging.warning(f"{source_path_with_dt}文件不存在!")
            continue
        else :
            if conn.is_null_dir(bucket_name, source_path_with_dt):
                logging.warning(f"{source_path_with_dt}文件夹为空!")
                continue
            is_success, local_path = conn.download_files(bucket_name, source_path_with_dt, local_path=dir_local_path)
            if is_success:
                # 同时支持 csv 和 xlsx 文件
                data_files = [
                    os.path.abspath(os.path.join(local_path, f))
                    for f in os.listdir(local_path)
                    if f.lower().endswith((".csv", ".xlsx", ".xls"))
                ]
                if not data_files:
                    logging.warning(f"{local_path} 下没有 csv 或 xlsx 文件")
                    continue

                # 目标目录只清一次
                if conn.is_exists(bucket_name, target_path_with_dt):
                    if not conn.is_null_dir(bucket_name, target_path_with_dt):
                        conn.recursive_delete_file(bucket_name, target_path_with_dt)
                else:
                    conn.mkdir(bucket_name, target_path_with_dt)

                for file in data_files:
                    try:
                        df = read_file_by_extension(file)
                        # 根据原始文件扩展名生成 parquet 文件名
                        file_base = os.path.splitext(file)[0]
                        parquet_file_name = file_base + ".parquet"
                    except Exception as e:
                        logging.error(f"读取文件失败: {file}, 错误: {e}")
                        continue
                    df = df.astype(str)
                    # 指定使用 pyarrow 引擎，如果没有则尝试 fastparquet
                    try:
                        df.to_parquet(parquet_file_name, engine='pyarrow')
                    except ImportError:
                        try:
                            df.to_parquet(parquet_file_name, engine='fastparquet')
                        except ImportError:
                            logging.error("缺少 parquet 支持库，请安装 pyarrow 或 fastparquet")
                            raise ImportError("需要安装 pyarrow 或 fastparquet 来支持 parquet 格式")
                    upload_key = target_path_with_dt + os.path.basename(parquet_file_name)
                    logging.info(f"开始上传文件{parquet_file_name}至{upload_key}")
                    try:
                        uploaded = conn.upload_file(bucket_name, upload_key, parquet_file_name)
                        if uploaded:
                            logging.info(f"文件{parquet_file_name}上传至{upload_key}成功")
                        else:
                            logging.warning(f"文件{parquet_file_name}上传至{upload_key}失败")
                    except Exception as e:
                        logging.warning(f"文件{parquet_file_name}上传至{upload_key}失败: {e}")
                    finally:
                        try:
                            os.remove(file)
                        except Exception:
                            pass
                        try:
                            os.remove(parquet_file_name)
                        except Exception:
                            pass

                # 循环结束后再删除目录
                try:
                    os.rmdir(local_path)
                except Exception:
                    pass
            else:
                logging.warning(f"{source_path}文件下载失败!")

