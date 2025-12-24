import os
import re
import logging
from pathlib import Path
from typing import List, Dict, Optional
from urllib.parse import urlparse

import pandas as pd
from obs import ObsClient
from PIL import Image, ImageDraw

# ===================== 配置常量（根据实际环境修改） =====================
# OBS配置
AK = "QW9MW6BAFGLTJEDDTWCT"
SK = "xQSS8Mp8of8oT3LqcqLHJWtVEN8jQXGr2fjpoTkn"
ENEPOINT = 'obs.cn-south-1.myhuaweicloud.com'
OBS_BUCKETNAME = "mip-spider"
OBS_PREVIEW_DOMAIN = "https://static10.yingsaidata.com"
# 本地路径配置
LOCAL_DOWNLOAD_DIR = "data/original_images"  # 原始图片下载目录
LOCAL_SQUARE_DIR = "data/square_images"  # 正方形图片保存目录
LOCAL_CIRCLE_DIR = "data/circle_images"  # 圆形图片保存目录

# OBS上传路径配置
OBS_SQUARE_PREFIX = "digital_human/white_bg_image/"  # 正方形图OBS目录
OBS_CIRCLE_PREFIX = "digital_human/white_round_image/"  # 圆形图OBS目录

# 图片处理参数
SQUARE_SIZE = 1080  # 正方形尺寸
CIRCLE_DIAMETER = 1080  # 圆形直径

# Excel列名配置
EXCEL_COL_ORIGIN_URL = "待审核白底图片"  # 原始图片链接列
EXCEL_COL_STATUS = "构建状态"  # 构建状态列
EXCEL_COL_SQUARE_URL = "正白底图片"  # 正方图OBS地址列
EXCEL_COL_CIRCLE_URL = "圆抠图白底图片"  # 圆图OBS地址列


# ===================== 日志配置 & 主处理类 =====================
class DigitalHumanImageProcessor:
    def __init__(self):
        # 1. 初始化日志（类内复用）
        self.logger = self._init_logger()

        # 2. 初始化OBS客户端
        self.obs_client = self._init_obs_client()

        # 3. 创建本地目录（自动创建不存在的目录）
        self._create_local_dirs()

        # 4. 配置参数
        self.square_size = SQUARE_SIZE
        self.circle_diameter = CIRCLE_DIAMETER
        self.upload_obs_switch = UPLOAD_OBS_SWITCH

        # 5. Excel相关初始化
        self.excel_df = None  # 保存原始Excel的DataFrame
        self.excel_path = ""  # 保存Excel文件路径

    def _init_logger(self) -> logging.Logger:
        """初始化类内日志对象"""
        logger = logging.getLogger("DigitalHumanImageProcessor")
        logger.setLevel(logging.INFO)

        # 避免重复添加处理器
        if not logger.handlers:
            formatter = logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S"
            )
            # 控制台输出
            console_handler = logging.StreamHandler()
            console_handler.setFormatter(formatter)
            logger.addHandler(console_handler)

            # 文件输出（可选）
            file_handler = logging.FileHandler("image_process.log", encoding="utf-8")
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
        return logger

    def _init_obs_client(self) -> Optional[ObsClient]:
        """初始化OBS客户端（兼容你的伪代码）"""
        try:
            obs_client = ObsClient(
                access_key_id=AK,
                secret_access_key=SK,
                server=ENEPOINT,
                timeout=5,
            )
            # 测试连接
            resp = obs_client.listBuckets()
            if resp.status < 300:
                self.logger.info("OBS客户端初始化成功")
                return obs_client
            else:
                self.logger.error(f"OBS客户端初始化失败：{resp.errorMessage}")
                return None
        except Exception as e:
            self.logger.error(f"OBS客户端初始化异常：{str(e)}", exc_info=True)
            return None

    def _create_local_dirs(self):
        """创建所有本地目录"""
        dirs = [LOCAL_DOWNLOAD_DIR, LOCAL_SQUARE_DIR, LOCAL_CIRCLE_DIR]
        for dir_path in dirs:
            Path(dir_path).mkdir(parents=True, exist_ok=True)
            self.logger.info(f"本地目录已创建/存在：{dir_path}")

    def _extract_filename(self, obs_url: str) -> str:
        """从OBS链接提取唯一文件名（避免重复）"""
        # 示例：从 "media_download/xxx/123.png" 提取 "123.png"
        filename = os.path.basename(obs_url)
        # 去除特殊字符，保证文件名合法
        filename = re.sub(r'[^\w\.\-]', '_', filename)
        # 统一转为png格式（避免原格式问题）
        name, ext = os.path.splitext(filename)
        return f"{name}.png"

    def read_excel(self, excel_path: str, sheet_name: str = 0) -> List[Dict]:
        """
        读取Excel数据，筛选有效数据，保留原始DataFrame用于后续更新
        :param excel_path: Excel文件路径
        :param sheet_name: 工作表名/索引
        :return: 有效数据列表 [{"obs_url": "...", "filename": "...", "row_idx": 行索引, ...}, ...]
        """
        try:
            self.excel_path = excel_path
            # 读取Excel，保留原始索引
            self.excel_df = pd.read_excel(excel_path, sheet_name=sheet_name, index_col=None)
            self.logger.info(f"成功读取Excel文件：{excel_path}，总行数：{len(self.excel_df)}")

            # 检查/创建目标列（若不存在则新增）
            for col in [EXCEL_COL_SQUARE_URL, EXCEL_COL_CIRCLE_URL]:
                if col not in self.excel_df.columns:
                    self.excel_df[col] = ""  # 新增空列
                    self.logger.info(f"Excel新增列：{col}")

            # 检查必要列是否存在
            required_cols = [EXCEL_COL_ORIGIN_URL, EXCEL_COL_STATUS]
            if not all(col in self.excel_df.columns for col in required_cols):
                self.logger.error(f"Excel缺少必要列，当前列：{self.excel_df.columns.tolist()}")
                return []

            # 筛选：构建状态="已处理" 的数据
            valid_mask = (self.excel_df[EXCEL_COL_ORIGIN_URL].notna())
            df_valid = self.excel_df[valid_mask].copy()
            self.logger.info(f"Excel筛选完成，有效数据条数：{len(df_valid)}")

            # 处理每条数据，提取OBS链接和文件名，保留原始行索引
            valid_data = []
            for row_idx, row in df_valid.iterrows():
                obs_url = row[EXCEL_COL_ORIGIN_URL].strip()
                filename = self._extract_filename(obs_url)
                valid_data.append({
                    "row_idx": row_idx,  # 保留原始行索引，用于后续更新Excel
                    "obs_url": obs_url,
                    "filename": filename,
                    "local_original_path": os.path.join(LOCAL_DOWNLOAD_DIR, filename),
                    "local_square_path": os.path.join(LOCAL_SQUARE_DIR, filename),
                    "local_circle_path": os.path.join(LOCAL_CIRCLE_DIR, filename),
                    "obs_square_path": f"{OBS_SQUARE_PREFIX}{filename}",
                    "obs_circle_path": f"{OBS_CIRCLE_PREFIX}{filename}"
                })
            return valid_data
        except Exception as e:
            self.logger.error(f"读取Excel失败：{str(e)}", exc_info=True)
            return []

    def update_excel_row(self, row_idx: int, square_obs_url: str, circle_obs_url: str):
        """
        更新Excel指定行的列值
        :param row_idx: Excel原始行索引
        :param square_obs_url: 正方图OBS地址
        :param circle_obs_url: 圆图OBS地址
        """
        try:
            # 更新指定行的列值
            self.excel_df.at[row_idx, EXCEL_COL_SQUARE_URL] = square_obs_url
            self.excel_df.at[row_idx, EXCEL_COL_CIRCLE_URL] = circle_obs_url

            # 保存修改后的Excel（覆盖原文件）
            # 使用openpyxl引擎支持xlsx格式，保留原有样式（基础保留）
            self.excel_df.to_excel(self.excel_path, index=False, engine="openpyxl")
            self.logger.info(f"Excel第 {row_idx + 1} 行更新完成：\n"
                             f"  正白底图片：{square_obs_url}\n"
                             f"  圆抠图白底图片：{circle_obs_url}")
        except Exception as e:
            self.logger.error(f"更新Excel第 {row_idx + 1} 行失败：{str(e)}", exc_info=True)

    def check_obs_file_exists(self, obs_path: str, obs_bucket: str = OBS_BUCKETNAME) -> bool:
        """检查OBS文件是否存在（复用你的伪代码逻辑）"""
        if not self.obs_client:
            self.logger.warning("OBS客户端未初始化，跳过文件检查")
            return False
        try:
            result = self.obs_client.headObject(obs_bucket, obs_path)
            exists = result.status < 300
            self.logger.debug(f"OBS文件检查：{obs_path} → {'存在' if exists else '不存在'}")
            return exists
        except Exception as e:
            self.logger.debug(f"检查OBS文件失败 {obs_path}: {e}")
            return False

    def download_obs_file(self, obs_url: str, local_path: str) -> bool:
        """
        从OBS下载文件到本地（防重复）
        :param obs_url: OBS文件路径（如 "media_download/xxx/123.png"）
        :param local_path: 本地保存路径
        :return: 是否下载成功（含跳过重复）
        """
        # 状态检查：本地文件已存在，跳过下载
        if os.path.exists(local_path):
            self.logger.info(f"本地文件已存在，跳过下载：{local_path}")
            return True

        if not self.obs_client:
            self.logger.error("OBS客户端未初始化，下载失败")
            return False

        try:
            # 解析OBS桶和路径（若obs_url包含桶名，需调整解析逻辑）
            bucket_name = OBS_BUCKETNAME
            object_name = urlparse(obs_url).path.lstrip('/')

            self.logger.info(f"开始下载OBS文件：{bucket_name}/{object_name} → {local_path}")
            resp = self.obs_client.getObject(bucket_name, object_name, local_path)
            if resp.status < 300:
                self.logger.info(f"OBS文件下载成功：{local_path}")
                return True
            else:
                self.logger.error(f"OBS文件下载失败：{resp.errorCode} - {resp.errorMessage}")
                return False
        except Exception as e:
            self.logger.error(f"下载OBS文件异常 {obs_url}: {str(e)}", exc_info=True)
            return False

    def process_image(self, local_original_path: str, local_square_path: str, local_circle_path: str) -> bool:
        """
        图片处理：生成正方形+圆形图（防重复）
        :param local_original_path: 原始图片本地路径
        :param local_square_path: 正方形图保存路径
        :param local_circle_path: 圆形图保存路径
        :return: 是否处理成功（含跳过重复）
        """
        # 状态检查：正方形+圆形图都已存在，跳过处理
        if os.path.exists(local_square_path) and os.path.exists(local_circle_path):
            self.logger.info(f"正方形+圆形图已存在，跳过处理：{local_square_path} + {local_circle_path}")
            return True

        try:
            # 1. 加载原始图片
            origin_img = Image.open(local_original_path).convert("RGBA")
            self.logger.info(f"加载原始图片成功：{local_original_path}，尺寸：{origin_img.size}")

            # 2. 生成正方形图（填满画布，无空白）
            if not os.path.exists(local_square_path):
                bg_color = origin_img.getpixel((0, 0))  # 提取背景色
                img_w, img_h = origin_img.size

                # 按长边填满画布缩放
                scale = max(self.square_size / img_w, self.square_size / img_h)
                new_w = int(img_w * scale)
                new_h = int(img_h * scale)
                resized_img = origin_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

                # 居中裁剪出正方形
                crop_x = (new_w - self.square_size) // 2
                crop_y = (new_h - self.square_size) // 2
                crop_rect = (
                    max(0, crop_x),
                    max(0, crop_y),
                    max(0, crop_x) + self.square_size,
                    max(0, crop_y) + self.square_size
                )
                cropped_img = resized_img.crop(crop_rect)

                # 保存正方形图
                square_img = Image.new("RGBA", (self.square_size, self.square_size), bg_color)
                square_img.paste(cropped_img, (0, 0), cropped_img)
                square_img.save(local_square_path, format="PNG", quality=95)
                self.logger.info(f"正方形图生成成功：{local_square_path}")
            else:
                self.logger.info(f"正方形图已存在，跳过生成：{local_square_path}")

            # 3. 生成圆形图
            if not os.path.exists(local_circle_path):
                square_img = Image.open(local_square_path).convert("RGBA")
                circle_radius = self.circle_diameter // 2
                center = (self.square_size // 2, self.square_size // 2)

                # 创建圆形蒙版
                mask = Image.new("L", (self.square_size, self.square_size), 0)
                draw = ImageDraw.Draw(mask)
                circle_rect = (
                    center[0] - circle_radius,
                    center[1] - circle_radius,
                    center[0] + circle_radius,
                    center[1] + circle_radius
                )
                draw.ellipse(circle_rect, fill=255)

                # 应用蒙版生成圆形图
                circle_img = Image.new("RGBA", (self.square_size, self.square_size), (0, 0, 0, 0))
                circle_img.paste(square_img, mask=mask)
                circle_img.save(local_circle_path, format="PNG", quality=95)
                self.logger.info(f"圆形图生成成功：{local_circle_path}")
            else:
                self.logger.info(f"圆形图已存在，跳过生成：{local_circle_path}")

            return True
        except Exception as e:
            self.logger.error(f"图片处理失败 {local_original_path}: {str(e)}", exc_info=True)
            # 清理失败的临时文件
            for path in [local_square_path, local_circle_path]:
                if os.path.exists(path):
                    os.remove(path)
            return False

    def upload_to_obs(self, local_path: str, obs_path: str, obs_bucket: str = OBS_BUCKETNAME) -> bool:
        """
        上传文件到OBS（开关控制+防重复）
        :param local_path: 本地文件路径
        :param obs_path: OBS保存路径
        :return: 是否上传成功（含跳过重复）
        """
        # 开关关闭，直接返回成功（但不上传）
        if not self.upload_obs_switch:
            self.logger.info(f"OBS上传开关关闭，跳过上传：{local_path} → {obs_path}")
            return True

        # # 状态检查：OBS文件已存在，跳过上传
        # if self.check_obs_file_exists(obs_path, obs_bucket):
        #     self.logger.info(f"OBS文件已存在，跳过上传：{obs_path}")
        #     return True

        if not self.obs_client:
            self.logger.error("OBS客户端未初始化，上传失败")
            return False

        if not os.path.exists(local_path):
            self.logger.error(f"本地文件不存在，上传失败：{local_path}")
            return False

        try:
            self.logger.info(f"开始上传OBS文件：{local_path} → {obs_bucket}/{obs_path}")
            resp = self.obs_client.putFile(obs_bucket, obs_path, local_path)
            if resp.status < 300:
                self.logger.info(f"OBS文件上传成功：{obs_path}（RequestId：{resp.requestId}）")
                return True
            else:
                self.logger.error(f"OBS文件上传失败：{resp.errorCode} - {resp.errorMessage}")
                return False
        except Exception as e:
            self.logger.error(f"上传OBS文件异常 {local_path}: {str(e)}", exc_info=True)
            return False

    def run(self, excel_path: str):
        """
        主流程执行：读取Excel → 下载图片 → 处理图片 → 保存本地 → 上传OBS → 更新Excel
        :param excel_path: Excel文件路径
        """
        self.logger.info("=" * 50 + "开始处理图片" + "=" * 50)

        # 1. 读取Excel数据（保留原始DataFrame）
        valid_data = self.read_excel(excel_path)
        if not valid_data:
            self.logger.warning("无有效数据，流程终止")
            return

        # 2. 遍历处理每条数据
        total = len(valid_data)
        success_count = 0
        for idx, data in enumerate(valid_data, 1):
            self.logger.info(f"\n===== 处理第 {idx}/{total} 条数据 =====")
            self.logger.info(f"原始OBS链接：{data['obs_url']}")
            self.logger.info(f"Excel行索引：{data['row_idx'] + 1}（原始行号）")
            # if idx > 30:
            #     break
            # 初始化OBS地址（默认空）
            square_obs_url = ""
            circle_obs_url = ""

            # 步骤1：下载原始图片
            download_ok = self.download_obs_file(data["obs_url"], data["local_original_path"])
            if not download_ok:
                self.logger.error(f"第 {idx} 条数据下载失败，跳过后续处理")
                continue

            # 步骤2：处理图片（生成正方形+圆形）
            process_ok = self.process_image(
                data["local_original_path"],
                data["local_square_path"],
                data["local_circle_path"]
            )
            if not process_ok:
                self.logger.error(f"第 {idx} 条数据处理失败，跳过后续处理")
                continue

            # 步骤3：上传正方形图到OBS
            upload_square_ok = self.upload_to_obs(data["local_square_path"], data["obs_square_path"])
            if upload_square_ok:
                square_obs_url = f"{OBS_PREVIEW_DOMAIN}/{data['obs_square_path']}"  # 完整OBS地址
            else:
                square_obs_url = "上传失败"

            # 步骤4：上传圆形图到OBS
            upload_circle_ok = self.upload_to_obs(data["local_circle_path"], data["obs_circle_path"])
            if upload_circle_ok:
                circle_obs_url = f"{OBS_PREVIEW_DOMAIN}/{data['obs_circle_path']}"  # 完整OBS地址
            else:
                circle_obs_url = "上传失败"

            # 步骤5：更新Excel对应行的列值
            self.update_excel_row(data["row_idx"], square_obs_url, circle_obs_url)

            # 统计成功数（上传开关开启时，需两个都上传成功；开关关闭时，处理成功即算）
            if self.upload_obs_switch:
                if upload_square_ok and upload_circle_ok:
                    success_count += 1
                    self.logger.info(f"第 {idx} 条数据处理完成（全部成功）")
                else:
                    self.logger.warning(f"第 {idx} 条数据部分上传失败")
            else:
                success_count += 1
                self.logger.info(f"第 {idx} 条数据处理完成（仅本地保存，未上传OBS）")



        # 流程结束统计
        self.logger.info("\n" + "=" * 50 + "处理完成" + "=" * 50)
        self.logger.info(f"总数据条数：{total}，成功条数：{success_count}，失败条数：{total - success_count}")
        self.logger.info(f"Excel文件已更新：{self.excel_path}")


# ===================== 调用示例 =====================
if __name__ == "__main__":
    # 配置Excel路径
    EXCEL_PATH = "data/核心数字人形象生成任务划分.xlsx"  # 你的Excel文件路径
    UPLOAD_OBS_SWITCH = True  # OBS上传开关（True=上传，False=不上传）

    # 初始化处理器并执行
    processor = DigitalHumanImageProcessor()
    processor.run(excel_path=EXCEL_PATH)