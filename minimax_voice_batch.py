#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MiniMax 语音克隆跑批脚本

功能：
1. 使用 MiniMax 语音克隆 API：
   - 遍历 origin 目录下的所有音频文件
   - 上传每个音频文件获取 file_id
   - 为每个音频文件生成语音克隆任务
   - 不使用参考音频和参考音频文本
   - 统一使用指定的台词文本："大家好，我是hilight数字人，欢迎大家使用hilight创作更多短视频素材，很荣幸能为大家提供帮助"
2. 结果写入 Excel：minimax_emotion_language_effect.xlsx
   - demo_audio_url 字段写入本地生成的音频文件名

使用前请确认：
- 安装依赖：pip install requests python-dotenv openpyxl pandas
- 在 .env 中配置 MINIMAX_API_KEY 或自行在代码中设置 api_key
- origin 目录下已有音频文件（支持 .mp3, .wav, .m4a 格式）
"""

import argparse
import logging
import os
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import requests
from dotenv import load_dotenv

from topview_voice_batch import (  # 复用 Excel 工具
    EXCEL_SHEET,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# -------------------- 基本配置 --------------------

MINIMAX_API_BASE = "https://api.minimaxi.com/v1"
MINIMAX_MODEL = "speech-2.6-hd"

# origin 目录路径
ORIGIN_DIR = "origin"

# 统一台词文本
UNIFIED_TEXT = "大家好，我是hilight数字人，欢迎大家使用hilight创作更多短视频素材，很荣幸能为大家提供帮助"

# Excel 文件
EXCEL_PATH = "minimax_emotion_language_effect.xlsx"

# 输出文件夹
OUTPUT_DIR = "minimax"


@dataclass
class MiniMaxTask:
    language: str
    text: str
    voice_id: str
    voice_name: str
    file_id: str  # 源音频文件的 file_id
    prompt_audio_file_id: Optional[str] = None  # 参考音频文件的 file_id
    prompt_text: Optional[str] = None  # 参考音频对应的文本
    task_id: Optional[str] = None  # MiniMax 这里没有任务 ID，可以留空
    status: Optional[str] = None
    error_msg: Optional[str] = None
    demo_audio_url: Optional[str] = None  # 本地音频文件名


# -------------------- 语种映射 --------------------


def get_language_boost(language: str) -> Optional[str]:
    """
    将内部语言代码映射到 MiniMax API 的 language_boost 参数值。
    
    Args:
        language: 内部语言代码（如 mandarin, english, cantonese 等）
        
    Returns:
        MiniMax API 的 language_boost 值，如果未匹配则返回 None（使用默认值）
    """
    language_map = {
        "mandarin": "Chinese",  # 普通话
        "cantonese": "Yue",  # 粤语
        "english": "English",
        "arabic": "Arabic",
        "russian": "Russian",
        "spanish": "Spanish",
        "french": "French",
        "portuguese": "Portuguese",
        "german": "German",
        "japanese": "Japanese",
        # 其他语言可以根据需要添加
    }
    return language_map.get(language.lower())


# -------------------- MiniMax API 封装 --------------------


def get_api_key() -> str:
    """获取 API Key，优先从环境变量读取"""
    load_dotenv()
    api_key = os.getenv("MINIMAX_API_KEY")
    if not api_key:
        raise RuntimeError("环境变量 MINIMAX_API_KEY 未设置，请在 .env 中配置后重试")
    return api_key


def _auth_headers(api_key: str) -> dict:
    """构建认证头"""
    return {"Authorization": f"Bearer {api_key}"}


def upload_source_audio(api_key: str, file_path: str, purpose: str = "voice_clone") -> str:
    """
    上传源音频文件，返回 file_id。
    
    Args:
        api_key: MiniMax API Key
        file_path: 本地音频文件路径
        purpose: 上传目的，voice_clone 或 prompt_audio
        
    Returns:
        file_id: 上传后获得的文件 ID
    """
    url = f"{MINIMAX_API_BASE}/files/upload"
    headers = _auth_headers(api_key)
    
    # 根据文件扩展名确定 MIME 类型
    ext = os.path.splitext(file_path)[1].lower()
    mime_type = "audio/wav"
    if ext == ".mp3":
        mime_type = "audio/mpeg"
    elif ext == ".m4a":
        mime_type = "audio/mp4"
    
    with open(file_path, "rb") as f:
        files = [("file", (os.path.basename(file_path), f, mime_type))]
        payload = {"purpose": purpose}
        response = requests.post(url, headers=headers, data=payload, files=files, timeout=60)
        response.raise_for_status()
        data = response.json()
        
        # 检查错误
        if "base_resp" in data:
            base_resp = data["base_resp"]
            if base_resp.get("status_code") != 0:
                raise RuntimeError(f"上传文件失败: {base_resp.get('status_msg', 'unknown error')}")
        
        file_id = data.get("file", {}).get("file_id")
        if not file_id:
            raise RuntimeError(f"上传文件失败，响应中未找到 file_id: {data}")
        return file_id


def clone_voice_with_text(
    api_key: str, task: MiniMaxTask, custom_voice_id: str
) -> MiniMaxTask:
    """
    调用克隆 API，使用指定的文本生成预览音频。
    克隆 API 会返回预览音频，我们将其保存到本地文件。
    
    Args:
        api_key: MiniMax API Key
        task: 任务对象，包含 text、file_id 等信息
        custom_voice_id: 自定义的 voice_id（用于标识不同的克隆声音）
        
    Returns:
        更新后的 task 对象，包含 status、demo_audio_url 等信息
    """
    try:
        url = f"{MINIMAX_API_BASE}/voice_clone"
        headers = _auth_headers(api_key)
        headers["Content-Type"] = "application/json"
        
        payload = {
            "file_id": task.file_id,
            "voice_id": custom_voice_id,
            "text": task.text,
            "model": MINIMAX_MODEL,
        }
        
        # 添加 language_boost 参数（如果支持该语种）
        language_boost = get_language_boost(task.language)
        if language_boost:
            payload["language_boost"] = 'auto'
        
        logger.debug(f"克隆 API 请求 payload: {payload}")
        response = requests.post(url, headers=headers, json=payload, timeout=60)
        response.raise_for_status()
        
        # 检查响应 Content-Type
        content_type = response.headers.get("content-type", "").lower()
        
        if content_type.startswith("audio/"):
            # 响应直接是音频流
            audio_data = response.content
        elif content_type.startswith("application/json"):
            # 响应是 JSON，可能包含音频 URL 或其他信息
            data = response.json()
            
            # 检查 base_resp 中的错误
            if "base_resp" in data:
                base_resp = data["base_resp"]
                if base_resp.get("status_code") != 0:
                    error_msg = base_resp.get("status_msg", "unknown error")
                    raise RuntimeError(f"克隆 API 返回错误 (status_code={base_resp.get('status_code')}): {error_msg}")
            
            # 检查是否有错误字段
            if "error" in data:
                error_msg = data.get("error", {}).get("message", str(data))
                raise RuntimeError(f"克隆 API 返回错误: {error_msg}")
            
            # 尝试从 JSON 中获取音频 URL 或音频数据
            # 根据 API 文档，demo_audio 以链接形式返回
            audio_url = data.get("demo_audio") or data.get("audio_url") or data.get("audio") or data.get("result", {}).get("audio_url")
            if audio_url:
                # 下载音频
                audio_response = requests.get(audio_url, timeout=60)
                audio_response.raise_for_status()
                audio_data = audio_response.content
            else:
                raise RuntimeError(f"响应中未找到音频数据: {data}")
        else:
            # 其他情况，尝试直接使用响应内容
            audio_data = response.content
        
        # 确保输出文件夹存在
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        
        # 保存音频到本地文件
        # 使用时间戳确保文件名唯一
        safe_voice_name = task.voice_name.replace(" ", "_").replace("/", "_").replace("\\", "_")
        timestamp = int(time.time() * 1000)
        file_name = f"minimax_{safe_voice_name}_{timestamp}.mp3"
        file_path = os.path.join(OUTPUT_DIR, file_name)
        
        with open(file_path, "wb") as f:
            f.write(audio_data)
        
        task.status = "success"
        task.demo_audio_url = file_path
        task.error_msg = None
        task.voice_id = custom_voice_id
        
    except Exception as e:
        logger.exception(
            f"克隆失败 language={task.language}, voice_name={task.voice_name}: {e}"
        )
        task.status = "failed"
        task.error_msg = str(e)
    
    return task


# -------------------- 任务构造 --------------------


def build_all_tasks(api_key: str) -> List[MiniMaxTask]:
    """
    遍历 origin 目录下的所有音频文件，为每个音频文件生成语音克隆任务。
    - 源音频：origin 目录下的所有音频文件
    - 不使用参考音频和参考音频文本
    - 统一使用指定的台词文本
    """
    tasks: List[MiniMaxTask] = []
    
    # 获取 origin 目录下的所有音频文件
    if not os.path.exists(ORIGIN_DIR):
        raise RuntimeError(f"origin 目录不存在: {ORIGIN_DIR}")
    
    audio_extensions = {'.mp3', '.wav', '.m4a', '.MP3', '.WAV', '.M4A'}
    audio_files = [
        f for f in os.listdir(ORIGIN_DIR)
        if os.path.splitext(f)[1] in audio_extensions
    ]
    
    if not audio_files:
        raise RuntimeError(f"origin 目录下没有找到音频文件")
    
    logger.info(f"找到 {len(audio_files)} 个音频文件")
    
    # 为每个音频文件上传并创建任务
    for audio_file in audio_files:
        audio_path = os.path.join(ORIGIN_DIR, audio_file)
        audio_name = os.path.splitext(audio_file)[0]  # 文件名（不含扩展名）
        
        logger.info(f"上传音频文件: {audio_file}...")
        file_id = upload_source_audio(api_key, audio_path)
        logger.info(f"{audio_file} file_id = {file_id}")
        
        # 为每个音频文件创建一个任务，使用统一的台词文本
        tasks.append(
            MiniMaxTask(
                language="mandarin",  # 统一使用普通话
                text=UNIFIED_TEXT,  # 统一台词文本
                voice_id="",  # 将在克隆时设置
                voice_name=audio_name,  # 使用文件名作为 voice_name
                file_id=file_id,
                prompt_audio_file_id=None,  # 不使用参考音频
                prompt_text=None,  # 不使用参考音频文本
            )
        )
    
    logger.info(f"共生成 MiniMax 任务 {len(tasks)} 条")
    return tasks


# -------------------- Excel 写入 --------------------


def ensure_excel_and_sheet_minimax(path: str, sheet_name: str):
    """
    确保 Excel 文件和指定工作表存在，返回 Worksheet。
    如果文件不存在则新建，并创建表头。
    """
    from openpyxl import Workbook, load_workbook
    
    try:
        wb = load_workbook(path)
        if sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
        else:
            ws = wb.create_sheet(sheet_name)
    except FileNotFoundError:
        wb = Workbook()
        ws = wb.active
        ws.title = sheet_name

    # 如果表是新建的，或者第一行为空，则写表头
    if ws.max_row == 1 and ws["A1"].value is None:
        ws.append(
            [
                "id",
                "language",
                "voice_name",
                "voice_text",
                "origin_voice_file_id",
                "task_id",
                "status",
                "demo_audio_url",
                "error_msg",
                "created_at",
            ]
        )
        wb.save(path)
    return ws


def append_minimax_task_to_excel(task: MiniMaxTask) -> None:
    """
    将 MiniMaxTask 写入 minimax_emotion_language_effect.xlsx。
    - id：使用行号
    - language：task.language
    - voice_name：task.voice_name（音频文件名）
    - voice_text：task.text（要合成的文本）
    - origin_voice_file_id：这里写 MiniMax 的 file_id（源音频文件 ID）
    - task_id：MiniMax 当前无任务 ID，可留空
    - status：success / failed
    - demo_audio_url：本地音频文件名
    - error_msg：错误信息
    - created_at：当前时间
    """
    ws = ensure_excel_and_sheet_minimax(EXCEL_PATH, EXCEL_SHEET)
    wb = ws.parent
    new_id = ws.max_row  # 简单用行号作为 id
    now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    ws.append(
        [
            new_id,
            task.language,
            task.voice_name,
            task.text,
            task.file_id,  # 使用 file_id 作为 origin_voice_file_id
            task.task_id or "",
            task.status,
            task.demo_audio_url,
            task.error_msg,
            now_str,
        ]
    )
    wb.save(EXCEL_PATH)


# -------------------- 主流程 --------------------


def run_batch(limit: Optional[int] = None) -> None:
    api_key = get_api_key()
    tasks = build_all_tasks(api_key)
    
    if limit is not None and limit > 0:
        tasks = tasks[:limit]
    
    logger.info(f"开始执行 MiniMax 语音克隆跑批，共 {len(tasks)} 条任务")
    
    # 为每个任务生成唯一的 voice_id
    # MiniMax API 不允许重复使用同一个 voice_id，所以每个任务都需要唯一的 voice_id
    for i, task in enumerate(tasks, start=1):
        logger.info(
            f"--- [{i}/{len(tasks)}] language={task.language} "
            f"voice_name={task.voice_name} ---"
        )
        
        # 为每个任务生成唯一的 voice_id
        # voice_id 只能包含字母、数字、下划线和连字符，不能包含中文字符
        # voice_id 必须以字母开头（MiniMax API 要求）
        safe_name = task.voice_name.replace(" ", "_").replace("/", "_").replace("\\", "_")
        # 移除所有非 ASCII 字符
        safe_name = "".join(c if ord(c) < 128 else "_" for c in safe_name)
        # 确保 voice_id 以字母开头：如果第一个字符不是字母，添加 "v_" 前缀
        if not safe_name or not safe_name[0].isalpha():
            safe_name = f"v_{safe_name}" if safe_name else "v"
        # 使用 file_id、language 和任务索引生成唯一的 voice_id
        timestamp = int(time.time() * 1000)
        task_index = i
        custom_voice_id = f"{safe_name}_{task_index}_{timestamp}"
        
        task = clone_voice_with_text(api_key, task, custom_voice_id)
        append_minimax_task_to_excel(task)
        logger.info(
            f"完成任务 language={task.language}, voice_name={task.voice_name}, "
            f"status={task.status}, file={task.demo_audio_url}"
        )
        # MiniMax API 可能有速率限制，添加短暂延迟
        time.sleep(0.5)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="MiniMax 语音克隆跑批脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python minimax_voice_batch.py
  python minimax_voice_batch.py --limit 10
""",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="最多处理多少条任务（用于测试，默认全部）",
    )
    
    args = parser.parse_args()
    run_batch(limit=args.limit)


if __name__ == "__main__":
    main()

