import datetime
import pandas as pd
import argparse
import subprocess
import pymysql
from pymysql import Error
import logging
import sys
import time
import os
import requests
from obs import ObsClient
from urllib.parse import urlparse

# 华为云obs 配置
AK = "QW9MW6BAFGLTJEDDTWCT"
SK = "xQSS8Mp8of8oT3LqcqLHJWtVEN8jQXGr2fjpoTkn"
ENEPOINT = 'obs.cn-south-1.myhuaweicloud.com'
OBS_BUCKETNAME = 'mip-spider'
OBS_DOMAIN = "https://static10.yingsaidata.com"
DORIS_CONFIG = {
    'host': '172.18.232.60',
    'port': 9030,
    'user': 'admin',
    'password': 'Pwd@1qaz&',
    'database': 'mip_ads'
}
# obs 上传目录
ALPHA_VIDEO_OBS_BASE_PATH = "round_white_video_alpha"
# parquet 文件上传地址
PARQUET_OBS_BASE_PATH = 'prod/mlm/dwd/dwd_core_digital_human_round_white_video_alpha_inc'


class ExtractAlphaVideo():

    def __init__(self):
        self.setup_logging()
        # S3配置用于查询右表
        self.s3_config = {
            "uri": "s3://donson-mip-data-warehouse/prod/mlm/dwd/dwd_biaozhu_core_digital_human_avatar_result_inc/dt={formatted_date}/*",
            "s3.access_key": "SFDDLWTCP3BEQUP0JPIK",
            "s3.secret_key": "HGqOMwVce3sa0U0fjidtuKLPeKinxzfLFSuBUvYh",
            "format": "parquet",
            "fs.s3a.list.version": "1",
            "s3.endpoint": "obs.cn-south-1.myhuaweicloud.com",
            "s3.region": "cn-south-1"
        }
        self.log_interavl_time = 5
        self.obs_client = self.init_obs_client()
        self.st = time.time()

    def setup_logging(self):
        """设置日志配置"""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('digital_human_sync.log', encoding='utf-8'),
                logging.StreamHandler(sys.stdout)
            ]
        )
        self.logger = logging.getLogger(__name__)

    def create_connection(self):
        """
        创建数据库连接
        Returns: 数据库连接对象
        """
        try:
            connection = pymysql.connect(**DORIS_CONFIG)
            self.logger.info(f"数据库连接成功 - 主机: {DORIS_CONFIG['host']}:{DORIS_CONFIG['port']}")
            return connection
        except Error as e:
            self.logger.error(f"数据库连接失败: {e}")
            if "Access denied" in str(e):
                self.logger.error("请检查用户名和密码是否正确")
            elif "Can't connect" in str(e):
                self.logger.error(f"无法连接到 {DORIS_CONFIG['host']}:{DORIS_CONFIG['port']}")
            raise

    def init_obs_client(self):
        # 创建ObsClient实例
        obsClient = ObsClient(
            access_key_id=AK,
            secret_access_key=SK,
            server=ENEPOINT,
            timeout=5,
        )
        # 使用访问OBS
        return obsClient

    # 获取上传对象的进度
    def progress_callback(self, transferredAmount, totalAmount, totalSeconds):
        # 获取上传平均速率(MB/S)   获取上传进度百分比
        if (time.time() - self.st) > self.log_interavl_time:
            self.logger.info(
                f'{transferredAmount * 1.0 / totalSeconds / 1024 / 1024}MB/s,  {transferredAmount * 100.0 / totalAmount}%， total: {int(totalAmount / 1024 / 1024)} MB')
            self.st = time.time()

    def upload_obs_file(self, objectname, file_path, is_delete=False, obs_bucktename=OBS_BUCKETNAME):
        resp = self.obs_client.putFile(obs_bucktename, objectname, file_path, progressCallback=self.progress_callback)
        if resp.status < 300:
            # 输出请求Id
            self.logger.info(f'{resp.requestId} 文件上传完毕 -》 {objectname}')
            if is_delete:
                os.remove(file_path)
            return True
        else:
            # 输出错误码
            self.logger.info('errorCode:', resp.errorCode)
            # 输出错误信息
            self.logger.info('errorMessage:', resp.errorMessage)
            return False

    def _run_ffmpeg(self, cmd: list, operation_name: str, timeout: int = 600) -> float:
        """Run FFmpeg command and return time consumed（同步版本）"""
        start_time = time.time()

        try:
            self.logger.debug(f"Executing FFmpeg command: {' '.join(cmd)}")

            # 替换异步subprocess为同步subprocess.Popen
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )

            try:
                # 同步communicate带超时，替换asyncio.wait_for
                stdout, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                process.kill()  # 终止超时进程
                process.wait()  # 等待进程退出
                raise Exception(f"{operation_name} timed out ({timeout}s)")

            if process.returncode != 0:
                error_msg = stderr.decode()[:500] if stderr else 'No error output'
                raise Exception(f"{operation_name} failed: {error_msg}")

            elapsed = time.time() - start_time
            self.logger.info(f"{operation_name} successful | Elapsed: {elapsed:.2f}s")
            return elapsed

        except FileNotFoundError:
            raise Exception("FFmpeg not found. Please ensure FFmpeg is installed and in PATH")

    def extract_alpha(self, video_path, output_path, is_delete=False) -> (bool, float):
        """Extract alpha channel and return (success status, time consumed)（同步版本）"""
        start_time = time.time()
        if os.path.exists(output_path):
            elapsed = time.time() - start_time
            self.logger.info(f"Alpha video exists, skip processing | Elapsed: {elapsed:.2f}s | {output_path}")
            return True, elapsed

        try:
            cmd = [
                'ffmpeg', '-y',
                '-i', str(video_path),
                '-filter_complex', '[0:v]alphaextract[a]',
                '-map', '[a]',
                '-c:v', 'libx264',
                '-pix_fmt', 'gray',
                '-crf', '18',
                str(output_path)
            ]
            elapsed = self._run_ffmpeg(cmd, "Alpha channel extraction")
            if is_delete:
                os.remove(video_path)
            return True, elapsed

        except Exception as e:
            elapsed = time.time() - start_time
            self.logger.error(f"Alpha extraction failed: {str(e)} | Elapsed: {elapsed:.2f}s")
            if os.path.exists(output_path):
                os.remove(output_path)
            return False, elapsed

    def download_video(self, url, save_path) -> (bool, float):
        start_time = time.time()
        max_retries = 3  # 最大重试次数
        retry_interval = 5  # 重试间隔（秒）
        chunk_size = 1024 * 1024 * 10  # 10MB chunks（控制内存占用）
        timeout = 3600  # 大文件超时设为1小时（requests的timeout参数）
        self.logger.info(f"正在下载 {url}, 保存至 {save_path}")
        # 检查文件是否已存在
        if os.path.exists(save_path):
            elapsed = time.time() - start_time
            self.logger.info(f"Video already exists, skip download | Elapsed: {elapsed:.2f}s | {save_path}")
            return True, elapsed

        for retry in range(max_retries):
            try:
                response = requests.get(
                    url,
                    stream=True,  # 流式下载（关键：分块读取大文件）
                    timeout=timeout,
                )

                # 检查HTTP状态码
                if response.status_code != 200:
                    elapsed = time.time() - start_time
                    self.logger.info(
                        f"Download failed (status: {response.status_code}) | Retry: {retry + 1}/{max_retries} | "
                        f"Elapsed: {elapsed:.2f}s | {url}"
                    )
                    if retry < max_retries - 1:
                        time.sleep(retry_interval)  # 同步休眠，替换asyncio.sleep
                        continue
                    return False, elapsed

                # 获取文件总大小（用于进度显示）
                total_size = int(response.headers.get('Content-Length', 0))
                self.logger.info(f'Total file size: {total_size / 1024 / 1024:.2f}MB')
                downloaded_size = 0

                # 分段写入文件（避免一次性加载大文件到内存）
                with open(save_path, 'wb') as f:
                    # 同步分块读取，替换aiohttp的iter_chunked
                    for chunk in response.iter_content(chunk_size=chunk_size):
                        if chunk:  # 过滤空块
                            f.write(chunk)
                            downloaded_size += len(chunk)
                            # 大文件进度提示（每下载10%显示一次）
                            if total_size > 0 and downloaded_size % (total_size // 10) == 0:
                                progress = (downloaded_size / total_size) * 100
                                self.logger.info(
                                    f"Downloading... {progress:.1f}% | {downloaded_size / 1024 / 1024:.2f}MB / "
                                    f"{total_size / 1024 / 1024:.2f}MB | {url}"
                                )

                # 下载完成后验证文件大小（可选）
                if total_size > 0 and os.path.getsize(save_path) != total_size:
                    raise Exception(
                        f"File size mismatch (expected: {total_size}, actual: {os.path.getsize(save_path)})")

                elapsed = time.time() - start_time
                self.logger.info(
                    f"Video downloaded successfully | Size: {os.path.getsize(save_path) / 1024 / 1024:.2f}MB | "
                    f"Elapsed: {elapsed:.2f}s | {save_path}"
                )
                return True, elapsed

            except Exception as e:
                elapsed = time.time() - start_time
                # 清理不完整文件
                if os.path.exists(save_path):
                    os.remove(save_path)

                # 判断是否重试
                if retry < max_retries - 1:
                    self.logger.info(
                        f"Download failed (retrying) | Error: {str(e)} | Retry: {retry + 1}/{max_retries} | "
                        f"Elapsed: {elapsed:.2f}s | {url}"
                    )
                    time.sleep(retry_interval)
                    continue

                # 达到最大重试次数
                self.logger.info(
                    f"Download failed (max retries reached) | Error: {str(e)} | Elapsed: {elapsed:.2f}s | {url}"
                )
                return False, elapsed

        # 理论上不会走到这里，保险起见返回失败
        elapsed = time.time() - start_time
        return False, elapsed

    def check_obs_file_exists(self, obs_path: str, obs_bucket=OBS_BUCKETNAME) -> bool:
        """检查OBS文件是否存在"""
        try:
            # 使用OBS SDK检查文件是否存在
            result = self.obs_client.headObject(obs_bucket, obs_path)
            return result.status < 300
        except Exception as e:
            self.logger.debug(f"检查OBS文件失败 {obs_path}: {e}")
            return False

    def query_related_obs_data(self, cursor, formatted_date, batch_size=100, limit_num=None):
        s3_config_ods = {
            "uri": "s3://donson-mip-data-warehouse/prod/mlm/dwd/dwd_biaozhu_core_digital_human_avatar_result_inc/dt={formatted_date}/*",
            "s3.access_key": "SFDDLWTCP3BEQUP0JPIK",
            "s3.secret_key": "HGqOMwVce3sa0U0fjidtuKLPeKinxzfLFSuBUvYh",
            "format": "parquet",
            "fs.s3a.list.version": "1",
            "s3.endpoint": "obs.cn-south-1.myhuaweicloud.com",
            "s3.region": "cn-south-1"
        }
        s3_params_ods = ',\n'.join([f'"{k}" = "{v}"' for k, v in s3_config_ods.items()]).format(
            formatted_date=formatted_date)
        limit_clause = f"LIMIT {limit_num}" if (limit_num is not None and limit_num > 0) else ""
        selected_fields = """
                    t1.digital_human_id,
                    t1.age,
                    t1.gender,
                    t1.ethnic,
                    t1.body_shape,
                    t1.hair_shape,
                    t1.face_shape,
                    t1.pose,
                    t1.size,
                    t1.round_white_video_url,
                    t1.round_white_image_url,
                    t1.voice_print_id,
                    t1.ctime,
                    t1.mtime
                """

        def is_table_has_data(s3_params) -> bool:
            """判断B表对应的OBS路径是否有数据"""
            count_sql = f'''
                SELECT COUNT(1) 
                FROM s3(
                    {s3_params}
                ) AS t2
                LIMIT 1;  
            '''
            try:
                cursor.execute(count_sql)
                count = cursor.fetchone()[0]
                self.logger.info(f"📊{formatted_date} 标注表存在数据：{count} 行")
                return count > 0
            except Exception as e:
                # 若查询失败（如无数据导致表结构解析失败），视为无数据
                self.logger.info(
                    f"⚠️ dwd_core_digital_human_round_white_video_alpha_inc 表查询count失败（可能无数据）：{str(e)}")
                return False

        if not is_table_has_data(s3_params_ods):
            self.logger.info(f"📝 dwd_biaozhu_core_digital_human_avatar_result_inc/dt={formatted_date}无数据")
            return []

        query_sql = f'''
                                SELECT {selected_fields}
                                FROM s3(
                                    {s3_params_ods}
                                ) AS t1
                                WHERE 
                                    t1.round_white_video_url IS NOT NULL 
                                    AND t1.round_white_video_url != ''
                                {limit_clause};

                            '''
        cursor.execute(query_sql)
        column_names = [desc[0] for desc in cursor.description]
        all_data = []
        while True:
            batch = cursor.fetchmany(batch_size)
            if not batch:
                break
            for data in batch:
                item = {}
                for index, r in enumerate(data):
                    item[column_names[index]] = r
                all_data.append(item)
            # break
        self.logger.info(f"🔍 已读取 {len(all_data)} 行数据...")
        return all_data

    @staticmethod
    def get_date_str_by_offset(days_offset: int = 0) -> str:
        """
        获取指定偏移天数的日期字符串（格式：YYYY-MM-DD）
        :param days_offset: 偏移天数，0=今天，-1=昨天，1=明天，-7=7天前，依此类推
        :return: 偏移后的日期字符串
        示例：
            get_date_str_by_offset(0) → 2025-12-11（当天）
            get_date_str_by_offset(-1) → 2025-12-10（昨天）
            get_date_str_by_offset(3) → 2025-12-14（3天后）
        """
        target_date = datetime.datetime.now() + datetime.timedelta(days=days_offset)
        return target_date.strftime("%Y-%m-%d")

    @staticmethod
    def get_date_range_str(start_date: str, end_date: str) -> list[str]:
        """
        获取指定日期范围内的所有每日日期字符串（格式：YYYY-MM-DD），包含起止日期
        :param start_date: 起始日期，如"2025-12-01"
        :param end_date: 结束日期，如"2025-12-11"
        :return: 日期字符串列表
        异常：若日期格式错误/起始日期晚于结束日期，抛出ValueError
        示例：
            get_date_range_str("2025-12-01", "2025-12-03") → ["2025-12-01", "2025-12-02", "2025-12-03"]
        """
        # 解析起止日期（校验格式）
        try:
            start = datetime.datetime.strptime(start_date, "%Y-%m-%d")
            end = datetime.datetime.strptime(end_date, "%Y-%m-%d")
        except ValueError as e:
            raise ValueError(f"日期格式错误（需YYYY-MM-DD）：{e}")

        # 校验起止顺序
        if start > end:
            raise ValueError(f"起始日期{start_date}晚于结束日期{end_date}")

        # 生成日期列表
        date_list = []
        current = start
        while current <= end:
            date_list.append(current.strftime("%Y-%m-%d"))
            current += datetime.timedelta(days=1)

        return date_list

    def delete_file(self, file_path: str):
        """
        删除指定路径的文件，文件不存在时无报错
        :param file_path: 文件的绝对/相对路径
        """
        try:
            # 先判断是文件（避免误删目录）
            if os.path.isfile(file_path):
                os.remove(file_path)
                self.logger.info(f"文件 {file_path} 已删除")
            elif os.path.exists(file_path):
                self.logger.info(f"错误：{file_path} 是目录，不是文件，不执行删除")
            else:
                self.logger.info(f"文件 {file_path} 不存在，无需删除")
        except PermissionError:
            self.logger.warning(f"错误：无权限删除文件 {file_path}")
        except Exception as e:
            self.logger.warning(f"删除文件 {file_path} 时出错：{str(e)}")

    def gen_round_white_video_alpha(self, date_str, limit_num, is_delete=True):
        # 从圆白底图视频  生成  白底圆抠图Alpha视频
        connection = self.create_connection()
        cursor = connection.cursor()
        try:
            results = self.query_related_obs_data(cursor, date_str, batch_size=100, limit_num=limit_num)
            if not results:
                return
            result_df = pd.DataFrame(
                columns=[key for key in results[0]])

            # 获取当前工作目录下的downloads路径（绝对路径）
            downloads_dir = os.path.join(os.getcwd(), "downloads")
            round_white_video_dir = os.path.join(downloads_dir, "round_white_video")
            round_white_video_alpha_dir = os.path.join(downloads_dir, "round_white_video_alpha")
            # 2. 递归创建目录（exist_ok=True：已存在则不报错，无需判断）
            os.makedirs(round_white_video_dir, exist_ok=True)
            os.makedirs(round_white_video_alpha_dir, exist_ok=True)

            for result in results:
                item = {
                    "digital_human_id": "", "age": "", "gender": "", "ethnic": "", "body_shape": "", "hair_shape": "",
                    "face_shape": "", "pose": "", "size": "", "square_white_video_url": "", "round_white_video_url": "",
                    "round_white_video_alpha_url": "", "ctime": "", "mtime": ""
                }
                item.update(result)
                item['ctime'] = int(time.time())
                item['mtime'] = self.get_date_str_by_offset()
                video_url = item['round_white_video_url']
                parsed_url = urlparse(video_url)
                video_filename = os.path.basename(parsed_url.path)
                objectname = f"{ALPHA_VIDEO_OBS_BASE_PATH}/{video_filename}"
                obs_url = f"{OBS_DOMAIN}/{objectname}"
                round_white_video_alpha_url = result.get("round_white_video_alpha_url")
                download_path = os.path.join(downloads_dir, "round_white_video", video_filename)
                alpha_path = os.path.join(downloads_dir, "round_white_video_alpha", video_filename)
                if round_white_video_alpha_url:
                    self.logger.info(f"源数据存在alpha链接，跳过后续流程 {round_white_video_alpha_url}")
                    # 更新数据
                    result_df = pd.concat([result_df, pd.DataFrame([item])], ignore_index=True)
                    continue
                else:
                    if self.check_obs_file_exists(obs_path=objectname):
                        self.logger.info(f'已存在alpha链接，跳过后续流程 {obs_url}')
                        item['round_white_video_alpha_url'] = obs_url
                        result_df = pd.concat([result_df, pd.DataFrame([item])], ignore_index=True)
                        continue
                    else:
                        download_success, download_time = self.download_video(video_url, download_path)
                        if download_success:
                            alpha_success, alpha_time = self.extract_alpha(download_path, alpha_path)
                            if alpha_success:
                                upload_success = self.upload_obs_file(objectname=objectname, file_path=alpha_path)
                                if upload_success:
                                    self.logger.info(obs_url)
                                    item['round_white_video_alpha_url'] = obs_url
                                    # 更新数据
                                    result_df = pd.concat([result_df, pd.DataFrame([item])], ignore_index=True)
                if is_delete:
                    self.delete_file(download_path)
                    self.delete_file(alpha_path)
            parquet_name = f'{int(time.time())}.parquet'
            parquet_path = os.path.join(downloads_dir, parquet_name)
            result_df.to_parquet(parquet_path, engine="pyarrow", use_dictionary=False)
            self.logger.info(f"本地parquet文件保存成功: {parquet_path}")
            objectname = f'{PARQUET_OBS_BASE_PATH}/dt={date_str}/{parquet_name}'
            self.upload_obs_file(obs_bucktename='donson-mip-data-warehouse', objectname=objectname,
                                 file_path=parquet_path)
            if is_delete:
                self.delete_file(parquet_path)

        finally:
            cursor.close()
            connection.close()


def main():
    parser = argparse.ArgumentParser(description="Doris 表 round_white_video_alpha_url 字段生成/更新工具")
    parser.add_argument("-sd", "--start_date", type=str, help="指定需要更新的数据的起始日期,如 2025-12-12", default=ExtractAlphaVideo.get_date_str_by_offset(-1))
    parser.add_argument("-ed", "--end_date", type=str, help="指定需要更新的数据的结束日期", default=ExtractAlphaVideo.get_date_str_by_offset(0))
    parser.add_argument("-ln", "--limit_num", type=int, help="指定需要更新的数据的条数", default=0)
    parser.add_argument("-nd", "--not_delete_local_files", action="store_false", help="是否保留本地生成的视频/临时文件（不传该参数则默认删除，传则保留）", default=True)
    args = parser.parse_args()
    date_start = args.start_date
    date_end = args.end_date
    limit_num = args.limit_num
    is_delete = args.not_delete_local_files
    print(is_delete)
    dates = ExtractAlphaVideo.get_date_range_str(start_date=date_start, end_date=date_end)
    e = ExtractAlphaVideo()

    for date_str in dates:
        e.logger.info(f'运行 {date_str} 时间段数据')
        e.gen_round_white_video_alpha(date_str=date_str, limit_num=limit_num, is_delete=is_delete)
        e.logger.info("----" * 20)


if __name__ == "__main__":
    main()
