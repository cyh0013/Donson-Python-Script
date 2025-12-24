## PYTHON 
## ******************************************************************** ##
## author: chenyonghao
## create time: 2025/08/16 12:38:48 GMT+08:00
## ******************************************************************** ##
from obs import ObsClient
from datetime import datetime, timedelta
import re
from typing import List, Dict
import logging
import random

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class OBSPartitionManager:
    def __init__(self, access_key_id: str, secret_access_key: str,
                 server: str = 'https://obs.cn-south-1.myhuaweicloud.com'):
        """
        初始化OBS分区管理器

        Args:
            access_key_id: 访问密钥ID
            secret_access_key: 秘密访问密钥
            server: OBS服务器地址
        """
        self.obs_client = ObsClient(access_key_id=access_key_id, secret_access_key=secret_access_key, server=server)
        self.server = server

    def __del__(self):
        """析构函数，确保关闭OBS客户端连接"""
        if hasattr(self, 'obs_client'):
            self.obs_client.close()

    def list_dt_partitions(self, bucket_name: str, base_path: str, start_date: str) -> List[str]:
        """
        列出指定路径下的所有dt分区

        Args:
            bucket_name: OBS桶名
            base_path: 基础路径
            start_date: 开始日期，用于获取年份

        Returns:
            按日期排序的dt分区列表
        """
        try:
            # 确保路径以/结尾
            if not base_path.endswith('/'):
                base_path += '/'

            # 从start_date获取年份
            year = datetime.strptime(start_date, '%Y-%m-%d').year

            logger.info(f"正在查询路径: {base_path}")

            # 列出所有对象，使用动态年份
            resp = self.obs_client.listObjects(bucket_name, prefix=base_path + f"dt={year}", delimiter='/')

            if resp.status >= 300:
                logger.error(f"列出对象失败: {resp.errorMessage}")
                return []

            dt_partitions = []

            # 处理公共前缀（文件夹）
            if hasattr(resp.body, 'commonPrefixs') and resp.body.commonPrefixs:
                for prefix in resp.body.commonPrefixs:
                    # 提取dt分区名称
                    match = re.search(r'dt=(\d{4}-\d{2}-\d{2})', prefix.prefix)
                    if match:
                        dt_date = match.group(1)
                        print(dt_date)
                        # 只包含大于等于start_date的分区
                        if datetime.strptime(dt_date, '%Y-%m-%d') >= datetime.strptime(start_date, '%Y-%m-%d'):
                            dt_partitions.append(dt_date)

            # 按日期排序
            dt_partitions.sort()

            logger.info(f"找到 {len(dt_partitions)} 个dt分区: {dt_partitions}")
            return dt_partitions

        except Exception as e:
            logger.error(f"查询dt分区时发生错误: {e}")
            return []

    def list_hour_partitions(self, bucket_name: str, dt_path: str) -> List[str]:
        """
        列出指定dt分区下的所有hour分区

        Args:
            bucket_name: OBS桶名
            dt_path: dt分区路径

        Returns:
            按小时排序的hour分区列表
        """
        try:
            # 确保路径以/结尾
            if not dt_path.endswith('/'):
                dt_path += '/'

            logger.info(f"正在查询hour分区: {dt_path}")

            # 列出所有对象
            resp = self.obs_client.listObjects(bucket_name, prefix=dt_path, delimiter='/')

            if resp.status >= 300:
                logger.error(f"列出对象失败: {resp.errorMessage}")
                return []

            hour_partitions = []

            # 处理公共前缀（文件夹）
            if hasattr(resp.body, 'commonPrefixs') and resp.body.commonPrefixs:
                for prefix in resp.body.commonPrefixs:
                    # 提取hour分区名称
                    match = re.search(r'hour=(\d{1,2})', prefix.prefix)
                    if match:
                        hour_partitions.append(match.group(1))

            # 按小时排序
            hour_partitions.sort(key=lambda x: int(x))

            logger.info(f"找到 {len(hour_partitions)} 个hour分区: {hour_partitions}")
            return hour_partitions

        except Exception as e:
            logger.error(f"查询hour分区时发生错误: {e}")
            return []

    def find_missing_dt_partitions(self, existing_dt_partitions: List[str], start_date: str = "2025-07-01",
                                   end_date: str = None) -> List[str]:
        """
        找出缺失的dt分区

        Args:
            existing_dt_partitions: 已存在的dt分区列表
            start_date: 开始日期，默认为2025-07-01。格式：'YYYY-MM-DD'
            end_date: 结束日期，默认为今天。格式：'YYYY-MM-DD'

        Returns:
            缺失的dt分区列表
        """
        if not existing_dt_partitions:
            return []

        # 确定开始和结束日期
        start_dt = datetime.strptime(start_date, '%Y-%m-%d')

        # 如果没有指定结束日期，使用昨天作为结束日期
        if end_date is None:
            end_dt = datetime.now()
        else:
            end_dt = datetime.strptime(end_date, '%Y-%m-%d')

        # 确保开始日期不晚于结束日期
        if start_dt > end_dt:
            logger.warning(f"开始日期 {start_date} 晚于结束日期 {end_dt.strftime('%Y-%m-%d')}")
            return []

        missing_dates = []
        current_date = start_dt

        while current_date <= end_dt:
            date_str = current_date.strftime('%Y-%m-%d')
            if date_str not in existing_dt_partitions:
                missing_dates.append(date_str)
            current_date += timedelta(days=1)

        logger.info(f"检查范围: {start_date} 到 {end_dt.strftime('%Y-%m-%d')}")
        logger.info(f"发现 {len(missing_dates)} 个缺失的dt分区: {missing_dates}")
        return missing_dates

    def find_missing_hour_partitions(self, existing_hour_partitions: List[str]) -> List[str]:
        """
        找出缺失的hour分区（0-23小时）

        Args:
            existing_hour_partitions: 已存在的hour分区列表

        Returns:
            缺失的hour分区列表
        """
        expected_hours = [str(i).zfill(2) for i in range(24)]
        missing_hours = [hour for hour in expected_hours if hour not in existing_hour_partitions]

        logger.info(f"发现 {len(missing_hours)} 个缺失的hour分区: {missing_hours}")
        return missing_hours

    def _try_copy_from_source(self, bucket_name: str, source_dt: str, target_dt: str, hour: str,
                               base_path: str) -> bool:
        """
        尝试从指定源复制hour分区

        Args:
            bucket_name: OBS桶名
            source_dt: 源dt分区
            target_dt: 目标dt分区
            hour: 小时分区
            base_path: 基础路径

        Returns:
            是否复制成功
        """
        try:
            source_path = f"{base_path}/dt={source_dt}/hour={hour}/"
            target_path = f"{base_path}/dt={target_dt}/hour={hour}/"

            logger.info(f"尝试复制: {source_path} -> {target_path}")

            # 首先验证源分区是否有实际文件
            if not self._has_files_in_hour_partition(bucket_name, source_path):
                logger.warning(f"源分区没有实际文件，跳过复制: {source_path}")
                return False

            # 列出源路径下的所有对象
            resp = self.obs_client.listObjects(bucket_name, prefix=source_path)

            if resp.status >= 300:
                logger.error(f"列出对象失败: {resp.errorMessage}")
                return False

            if not resp.body.contents:
                logger.warning(f"源路径为空: {source_path}")
                return False

            success_count = 0
            total_count = len(resp.body.contents)

            logger.info(f"发现 {total_count} 个文件需要复制")

            # 复制所有文件
            for content in resp.body.contents:
                source_key = content.key
                # 构建目标文件路径
                relative_path = source_key.replace(source_path, "")
                target_key = target_path + relative_path

                logger.info(f"复制文件: {source_key} -> {target_key}")

                # 执行复制操作
                copy_resp = self.obs_client.copyObject(
                    sourceBucketName=bucket_name,
                    sourceObjectKey=source_key,
                    destBucketName=bucket_name,
                    destObjectKey=target_key
                )

                if copy_resp.status < 300:
                    success_count += 1
                    logger.info(f"成功复制: {source_key} -> {target_key}")
                else:
                    logger.error(f"复制失败: {source_key}, 错误: {copy_resp.errorMessage}")

            logger.info(f"hour分区复制完成: {success_count}/{total_count} 个文件")

            if success_count == total_count:
                logger.info(f"所有文件复制成功: {source_path} -> {target_path}")
            else:
                logger.warning(f"部分文件复制失败: {success_count}/{total_count}")

            return success_count == total_count

        except Exception as e:
            logger.error(f"尝试复制时发生错误: {e}")
            return False

    def copy_hour_partition_random(self, bucket_name: str, target_dt: str, hour: str, base_path: str,
                                   available_dts: List[str]) -> bool:
        """
        随机复制指定hour分区从任意已存天极的任意已存小时分区到目标dt

        Args:
            bucket_name: OBS桶名
            target_dt: 目标dt分区
            hour: 小时分区
            base_path: 基础路径
            available_dts: 可用的dt分区列表

        Returns:
            是否复制成功
        """
        try:
            # 随机打乱可用dt分区列表
            random_dts = available_dts.copy()
            random.shuffle(random_dts)

            # 尝试从随机排序的dt分区中复制
            for source_dt in random_dts:
                logger.info(f"尝试使用随机源: {source_dt}")

                success = self._try_copy_from_source(bucket_name, source_dt, target_dt, hour, base_path)
                if success:
                    logger.info(f"成功使用随机源 {source_dt} 填充 {target_dt}/hour={hour}")
                    return True

            logger.warning(f"无法为 {target_dt}/hour={hour} 找到可用的源分区")
            return False

        except Exception as e:
            logger.error(f"随机复制hour分区时发生错误: {e}")
            return False

    def _has_files_in_hour_partition(self, bucket_name: str, hour_path: str) -> bool:
        """
        检查hour分区是否有实际文件

        Args:
            bucket_name: OBS桶名
            hour_path: hour分区路径

        Returns:
            是否有文件
        """
        try:
            # 列出hour分区下的所有对象
            resp = self.obs_client.listObjects(bucket_name, prefix=hour_path)

            if resp.status >= 300:
                logger.debug(f"列出对象失败: {resp.errorMessage}")
                return False

            # 检查是否有实际文件（排除目录本身）
            has_files = False
            for content in resp.body.contents:
                # 如果对象key不等于路径本身，说明有实际文件
                if content.key != hour_path:
                    has_files = True
                    break

            return has_files

        except Exception as e:
            logger.error(f"检查hour分区文件时发生错误: {e}")
            return False

    def get_available_hour_partitions(self, bucket_name: str, dt_partitions: List[str], base_path: str) -> Dict[
        str, List[str]]:
        """
        获取所有可用dt分区的hour分区信息（只包含有实际文件的hour分区）

        Args:
            bucket_name: OBS桶名
            dt_partitions: dt分区列表
            base_path: 基础路径

        Returns:
            每个dt分区对应的有效hour分区列表
        """
        available_hours = {}

        for dt in dt_partitions:
            dt_path = f"{base_path}/dt={dt}/"
            existing_hours = self.list_hour_partitions(bucket_name, dt_path)

            # 验证每个hour分区是否有实际文件
            valid_hours = []
            for hour in existing_hours:
                hour_path = f"{dt_path}hour={hour}/"
                if self._has_files_in_hour_partition(bucket_name, hour_path):
                    valid_hours.append(hour)
                    logger.debug(f"验证有效hour分区: {dt}/hour={hour}")
                else:
                    logger.debug(f"跳过空hour分区: {dt}/hour={hour}")

            if valid_hours:  # 只记录有实际文件的hour分区的dt
                available_hours[dt] = valid_hours

        logger.info(f"找到 {sum(len(hours) for hours in available_hours.values())} 个有效的hour分区")
        return available_hours

    def fill_missing_hour_partitions_random(self, bucket_name: str, dt_partitions: List[str], base_path: str, start_date: str = None) -> Dict[
        str, List[str]]:
        """
        使用随机策略填充缺失的hour分区

        Args:
            bucket_name: OBS桶名
            dt_partitions: dt分区列表
            base_path: 基础路径
            start_date: 开始日期，用于确定有效分区的范围

        Returns:
            填充结果统计
        """
        results = {}

        # 获取复制源分区
        if start_date:
            # 计算复制源的日期范围：使用start_date之前的分区作为复制源
            start_date_obj = datetime.strptime(start_date, '%Y-%m-%d')
            end_date_for_source = start_date_obj - timedelta(days=1)  # start_date前一天作为结束日期

            # 获取start_date之前的所有dt分区作为复制源
            all_dt_partitions = self.list_dt_partitions(bucket_name, base_path, "2025-06-01")
            source_dt_partitions = [dt for dt in all_dt_partitions
                                  if datetime.strptime(dt, '%Y-%m-%d') <= end_date_for_source]

            logger.info(f"使用{start_date}之前的 {len(source_dt_partitions)} 个dt分区作为复制源")
        else:
            # 如果没有指定start_date，使用所有可用的dt分区
            source_dt_partitions = dt_partitions

        # 获取所有可用的hour分区信息
        available_hours = self.get_available_hour_partitions(bucket_name, source_dt_partitions, base_path)

        if not available_hours:
            logger.warning("未找到任何可用的hour分区")
            return results

        # 创建所有可用hour分区的列表，用于随机选择
        all_available_hours = []
        for dt, hours in available_hours.items():
            for hour in hours:
                all_available_hours.append((dt, hour))

        logger.info(f"找到 {len(all_available_hours)} 个可用的hour分区用于随机选择")

        for dt in dt_partitions:
            logger.info(f"正在处理dt分区: {dt}")

            dt_path = f"{base_path}/dt={dt}/"
            existing_hours = self.list_hour_partitions(bucket_name, dt_path)
            missing_hours = self.find_missing_hour_partitions(existing_hours)

            if not missing_hours:
                logger.info(f"dt分区 {dt} 的hour分区已完整（00-23），跳过修复")
                continue

            logger.info(f"dt分区 {dt} 缺失 {len(missing_hours)} 个hour分区: {missing_hours}")

            filled_hours = []
            for hour in missing_hours:
                if self.copy_hour_partition_random(bucket_name, dt, hour, base_path, list(available_hours.keys())):
                    filled_hours.append(hour)

            results[dt] = filled_hours
            logger.info(f"dt分区 {dt} 填充完成: {filled_hours}")

        return results

    def fill_missing_dt_partitions_random(self, bucket_name: str, existing_dt_partitions: List[str],
                                          missing_dt_partitions: List[str], base_path: str, start_date: str = None) -> Dict[str, List[str]]:
        """
        使用随机策略填充缺失的dt分区

        Args:
            bucket_name: OBS桶名
            existing_dt_partitions: 已存在的dt分区列表
            missing_dt_partitions: 缺失的dt分区列表
            base_path: 基础路径
            start_date: 开始日期，用于确定有效分区的范围

        Returns:
            填充结果统计
        """
        results = {}

        # 获取复制源分区
        if start_date:
            # 计算复制源的日期范围：使用start_date之前的分区作为复制源
            start_date_obj = datetime.strptime(start_date, '%Y-%m-%d')
            end_date_for_source = start_date_obj - timedelta(days=1)  # start_date前一天作为结束日期

            # 获取start_date之前的所有dt分区作为复制源
            all_dt_partitions = self.list_dt_partitions(bucket_name, base_path, "2025-06-01")
            source_dt_partitions = [dt for dt in all_dt_partitions
                                  if datetime.strptime(dt, '%Y-%m-%d') <= end_date_for_source]

            logger.info(f"使用{start_date}之前的 {len(source_dt_partitions)} 个dt分区作为复制源")
        else:
            # 如果没有指定start_date，使用所有可用的dt分区
            source_dt_partitions = existing_dt_partitions

        # 获取所有可用的hour分区信息
        available_hours = self.get_available_hour_partitions(bucket_name, source_dt_partitions, base_path)

        if not available_hours:
            logger.warning("未找到任何可用的hour分区")
            return results

        # 创建所有可用hour分区的列表，用于随机选择
        all_available_hours = []
        for dt, hours in available_hours.items():
            for hour in hours:
                all_available_hours.append((dt, hour))

        logger.info(f"找到 {len(all_available_hours)} 个可用的hour分区用于随机选择")

        for missing_dt in missing_dt_partitions:
            logger.info(f"正在填充缺失的dt分区: {missing_dt}")

            # 填充hour分区（00-23）
            filled_hours = []
            for hour_num in range(24):
                hour = str(hour_num).zfill(2)

                # 随机选择一个可用的hour分区作为源
                if all_available_hours:
                    random_source_dt, random_source_hour = random.choice(all_available_hours)
                    logger.info(f"为hour={hour}随机选择源分区: {random_source_dt}/hour={random_source_hour}")

                    if self._try_copy_from_source(bucket_name, random_source_dt, missing_dt, hour, base_path):
                        filled_hours.append(hour)
                else:
                    logger.warning(f"没有可用的hour分区作为源")
                    break

            results[missing_dt] = filled_hours
            logger.info(f"dt分区 {missing_dt} 填充完成: {filled_hours}")

        return results

    def manage_partitions(self, bucket_name: str, base_path: str, start_date: str) -> Dict:
        """
        管理分区：查询并填充缺失的分区（使用随机策略）

        Args:
            bucket_name: OBS桶名
            base_path: 基础路径
            start_date: 开始日期

        Returns:
            管理结果统计
        """
        logger.info(f"开始管理分区: {bucket_name}/{base_path}")

        # 1. 查询所有已存在的dt分区
        existing_dt_partitions = self.list_dt_partitions(bucket_name, base_path, start_date)
        logger.info(f"找到 {len(existing_dt_partitions)} 个已存在的dt分区")

        # 2. 计算需要处理的完整日期范围（从start_date到今天）
        start_dt = datetime.strptime(start_date, '%Y-%m-%d')
        end_dt = datetime.now()

        # 生成完整的日期列表
        all_required_dates = []
        current_date = start_dt
        while current_date <= end_dt:
            all_required_dates.append(current_date.strftime('%Y-%m-%d'))
            current_date += timedelta(days=1)

        logger.info(f"需要处理的日期范围: {start_date} 到 {end_dt.strftime('%Y-%m-%d')}，共 {len(all_required_dates)} 天")

        # 3. 分类处理：已存在的分区和缺失的分区
        existing_dates = [dt for dt in all_required_dates if dt in existing_dt_partitions]
        missing_dates = [dt for dt in all_required_dates if dt not in existing_dt_partitions]

        logger.info(f"已存在的分区: {len(existing_dates)} 个")
        logger.info(f"缺失的分区: {len(missing_dates)} 个")

        # 4. 第一步：补全已存在分区的缺失hour分区
        hour_fill_results = {}
        if existing_dates:
            logger.info("=== 第一步：补全已存在分区的缺失hour分区 ===")
            hour_fill_results = self.fill_missing_hour_partitions_random(bucket_name, existing_dates, base_path, start_date)
        else:
            logger.info("=== 第一步：没有已存在的分区需要处理 ===")

        # 5. 第二步：创建并填充缺失的分区
        dt_fill_results = {}
        if missing_dates:
            logger.info("=== 第二步：创建并填充缺失的分区 ===")
            dt_fill_results = self.fill_missing_dt_partitions_random(bucket_name, existing_dt_partitions, missing_dates,
                                                                     base_path, start_date)
        else:
            logger.info("=== 第二步：没有缺失的分区需要创建 ===")

        # 6. 返回结果统计
        results = {
            "total_required_dates": len(all_required_dates),
            "existing_dates": existing_dates,
            "missing_dates": missing_dates,
            "hour_fill_results": hour_fill_results,
            "dt_fill_results": dt_fill_results
        }

        logger.info("分区管理完成")
        return results


def main(base_path, start_date):
    """主函数"""
    # OBS配置
    AK = "SFDDLWTCP3BEQUP0JPIK"
    SK = "HGqOMwVce3sa0U0fjidtuKLPeKinxzfLFSuBUvYh"
    BUCKET_NAME = "donson-mip-data-warehouse"
    # 创建分区管理器
    manager = OBSPartitionManager(AK, SK)
    print("start_date:" + start_date)

    try:
        # 执行分区管理
        results = manager.manage_partitions(BUCKET_NAME, base_path, start_date)

        # 打印结果
        print("\n" + "=" * 50)
        print("分区管理结果")
        print("=" * 50)
        print(f"需要处理的日期范围: {start_date} 到 {datetime.now().strftime('%Y-%m-%d')}")
        print(f"总需要处理的天数: {results.get('total_required_dates', 0)}")
        print(f"已存在的分区: {len(results.get('existing_dates', []))} 个")
        print(f"缺失的分区: {len(results.get('missing_dates', []))} 个")

        if results.get('missing_dates'):
            print(f"缺失的分区列表: {results.get('missing_dates', [])}")

        print("\n小时分区填充结果:")
        for dt, hours in results.get('hour_fill_results', {}).items():
            print(f"  {dt}: {hours}")

        print("\ndt分区填充结果:")
        for dt, hours in results.get('dt_fill_results', {}).items():
            print(f"  {dt}: {hours}")

    except Exception as e:
        logger.error(f"执行过程中发生错误: {e}")
    finally:
        # 确保关闭连接
        del manager


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description='OBS分区管理器')
    parser.add_argument('--base_path', type=str, default="prod/ods/media", help='表路径')
    parser.add_argument('--start_date', type=str, default='2025-07-01', help='开始日期')
    args = parser.parse_args()

    main(args.base_path, args.start_date)
