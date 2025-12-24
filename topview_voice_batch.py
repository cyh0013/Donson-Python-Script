#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Topview 多语言情绪音频跑批脚本

功能：
1. 生成各语言随机台词：
   - 普通话、英文、粤语、法语、西班牙语、葡萄牙语、德语、日语、阿拉伯语、俄语
   - 每种语言 5 条
   - 长度：约 20 字/词 ~ 40 字/词
2. 调用 Topview 接口：
   - 获取上传凭证（获取 fileId、uploadUrl）
   - 使用 originVoiceFileId + voiceText 提交克隆任务
   - 轮询查询任务结果，直到 success 或达到最大重试次数
3. 结果写入 Excel：topview_emotion_language_effect.xlsx

使用前请确认：
- 安装依赖：pip install requests openpyxl pandas
- 本地已有素材文件：
    - 普通话：普通话男青年.wav
    - 英语：英语男青年.wav
"""

import argparse
import logging
import os
import random
import string
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd
import requests
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

# -------------------- 基本配置 --------------------

TOPVIEW_API_BASE = "https://api.topview.ai/v1"
TOPVIEW_API_KEY = "sk-VoIxz65gzxMp-336wl_X0ciOkBH0EaMiISsT-AaioJI"
TOPVIEW_UID = "NozEhjGu6t28D4P0QhEp"

# 本地素材路径（请按需要调整路径）
MANDARIN_WAV = "普通话女青年.wav"
ENGLISH_WAV = "英语男青年.wav"

# Excel 文件
EXCEL_PATH = "topview_emotion_language_effect.xlsx"
EXCEL_SHEET = "voice_tasks"

# 输出文件夹
OUTPUT_DIR = "topview"

# 轮询配置
POLL_INTERVAL_SECONDS = 5
POLL_MAX_RETRY = 60  # 最多等 5 分钟


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@dataclass
class VoiceTask:
    language: str
    text: str
    origin_voice_file_id: str
    name: str
    task_id: Optional[str] = None
    status: Optional[str] = None
    error_msg: Optional[str] = None
    demo_audio_url: Optional[str] = None


# -------------------- 步骤 1：随机台词生成 --------------------

def generate_unified_sentences() -> Dict[str, str]:
    """
    生成统一的台词文本（各语种翻译）。
    统一台词："你好，我是hight数字人，很高兴开源认识大家，我希望能帮助你创作更多短视频内容，欢迎大家在一起沟通交流"

    返回：
        { language: sentence }
    """
    return {
        "mandarin": "你好，我是hight数字人，很高兴开源认识大家，我希望能帮助你创作更多短视频内容，欢迎大家在一起沟通交流",
        "english": "Hello, I am the hight digital human, very happy to meet everyone in open source, I hope to help you create more short video content, welcome everyone to communicate together",
        "cantonese": "你好，我係hight數字人，好高興開源認識大家，我希望可以幫你創作更多短視頻內容，歡迎大家一齊溝通交流",
        "french": "Bonjour, je suis l'humain numérique hight, très heureux de rencontrer tout le monde en open source, j'espère vous aider à créer plus de contenu vidéo court, bienvenue à tous pour communiquer ensemble",
        "spanish": "Hola, soy el humano digital hight, muy feliz de conocer a todos en código abierto, espero ayudarte a crear más contenido de video corto, bienvenidos todos a comunicarnos juntos",
        "portuguese": "Olá, eu sou o humano digital hight, muito feliz em conhecer todos em código aberto, espero ajudá-lo a criar mais conteúdo de vídeo curto, bem-vindos todos a se comunicarem juntos",
        "german": "Hallo, ich bin der hight digitale Mensch, sehr froh, alle im Open Source kennenzulernen, ich hoffe, Ihnen zu helfen, mehr kurze Videoinhalte zu erstellen, willkommen alle, zusammen zu kommunizieren",
        "japanese": "こんにちは、私はhightデジタルヒューマンです。オープンソースで皆さんと出会えてとても嬉しいです。皆さんがより多くのショート動画コンテンツを作成できるようお手伝いしたいと思います。皆さんで一緒にコミュニケーションを取りましょう",
        "arabic": "مرحبًا، أنا الإنسان الرقمي hight، سعيد جدًا بلقاء الجميع في المصدر المفتوح، أتمنى أن أساعدك على إنشاء المزيد من محتوى الفيديو القصير، مرحبًا بكم جميعًا للتواصل معًا",
        "russian": "Привет, я цифровой человек hight, очень рад познакомиться со всеми в open source, надеюсь помочь вам создавать больше контента для коротких видео, добро пожаловать всем общаться вместе",
    }


# -------------------- 步骤 2：Topview API 封装 --------------------

def _auth_headers() -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {TOPVIEW_API_KEY}",
        "Topview-Uid": TOPVIEW_UID,
    }


def get_upload_credential() -> Tuple[str, str]:
    """
    获取上传凭证，返回 (file_id, upload_url)
    """
    url = f"{TOPVIEW_API_BASE}/upload/credential"
    params = {"format": "mp3"}
    resp = requests.get(url, headers=_auth_headers(), params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != "200":
        raise RuntimeError(f"get_upload_credential error: {data}")
    result = data["result"]
    return result["fileId"], result["uploadUrl"]


def upload_file_to_s3(upload_url: str, file_path: str) -> None:
    """
    使用获取到的 uploadUrl 将本地音频文件上传到 S3。
    成功与否依赖 HTTP 状态码，失败会抛出异常。
    """
    with open(file_path, "rb") as f:
        # Topview 返回的是 S3 的预签名上传地址，一般是 PUT
        # Content-Type 这里用通用类型即可，后端会按 format=mp3 进行处理
        headers = {"Content-Type": "application/octet-stream"}
        resp = requests.put(upload_url, data=f, headers=headers, timeout=60)
        resp.raise_for_status()


def submit_clone_task(task: VoiceTask) -> VoiceTask:
    """
    提交克隆任务，填充 task.task_id / task.status / task.error_msg
    """
    url = f"{TOPVIEW_API_BASE}/voice/clone/task/submit"
    headers = _auth_headers()
    headers["content-type"] = "application/json"

    payload = {
        "originVoiceFileId": task.origin_voice_file_id,
        "voiceSpeed": "1",
        "name": task.name,
        "voiceText": task.text,
    }

    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != "200":
        task.status = "failed"
        task.error_msg = f"submit error: {data}"
        return task

    result = data["result"]
    task.task_id = result.get("taskId")
    task.status = result.get("status")
    task.error_msg = result.get("errorMsg")
    return task


def query_task(task: VoiceTask) -> VoiceTask:
    """
    查询任务状态，成功时填充 demoAudioUrl。
    """
    if not task.task_id:
        task.status = "failed"
        task.error_msg = "no task_id"
        return task

    url = f"{TOPVIEW_API_BASE}/voice/clone/task/query"
    params = {"taskId": task.task_id}
    resp = requests.get(url, headers=_auth_headers(), params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != "200":
        task.status = "failed"
        task.error_msg = f"query error: {data}"
        return task

    result = data["result"]
    task.status = result.get("status")
    voice_info = result.get("voice") or {}
    task.demo_audio_url = voice_info.get("demoAudioUrl")
    return task


def wait_for_task(task: VoiceTask) -> VoiceTask:
    """
    轮询等待任务完成或超时。
    """
    for i in range(POLL_MAX_RETRY):
        task = query_task(task)
        logger.info(
            f"[{task.language}] task {task.task_id} status={task.status} "
            f"retry={i + 1}/{POLL_MAX_RETRY}"
        )
        if task.status == "success":
            return task
        if task.status in {"failed", "error"}:
            return task
        time.sleep(POLL_INTERVAL_SECONDS)
    task.error_msg = f"timeout after {POLL_MAX_RETRY} retries"
    return task


def download_audio_to_local(task: VoiceTask) -> VoiceTask:
    """
    从 demo_audio_url 下载音频文件到本地 topview 文件夹，并更新 task.demo_audio_url 为本地文件名。
    """
    if not task.demo_audio_url:
        return task
    
    try:
        # 确保输出文件夹存在
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        
        # 下载音频
        resp = requests.get(task.demo_audio_url, timeout=60)
        resp.raise_for_status()
        
        # 生成文件名：topview_{language}_{voice_name}.mp3
        safe_voice_name = task.name.replace(" ", "_").replace(".wav", "").replace(".mp3", "")
        file_name = f"topview_{task.language}_{safe_voice_name}.mp3"
        file_path = os.path.join(OUTPUT_DIR, file_name)
        
        # 保存文件
        with open(file_path, "wb") as f:
            f.write(resp.content)
        
        # 更新 task.demo_audio_url 为本地相对路径
        task.demo_audio_url = file_path
        logger.info(f"音频已下载到: {file_path}")
    except Exception as e:
        logger.exception(f"下载音频失败: {e}")
        task.error_msg = f"download failed: {str(e)}"
    
    return task


# -------------------- 步骤 3：Excel 读写 --------------------

def ensure_excel_and_sheet(path: str, sheet_name: str) -> Worksheet:
    """
    确保 Excel 文件和指定工作表存在，返回 Worksheet。
    如果文件不存在则新建，并创建表头。
    """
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


def append_task_to_excel(path: str, sheet_name: str, task: VoiceTask) -> None:
    ws = ensure_excel_and_sheet(path, sheet_name)
    wb = ws.parent
    new_id = ws.max_row  # 简单用行号作为 id
    now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    ws.append(
        [
            new_id,
            task.language,
            task.name,
            task.text,
            task.origin_voice_file_id,
            task.task_id,
            task.status,
            task.demo_audio_url,
            task.error_msg,
            now_str,
        ]
    )
    wb.save(path)


# -------------------- 步骤 4：主流程 --------------------

def build_all_tasks() -> List[VoiceTask]:
    """
    生成所有语言的 VoiceTask 列表，并完成素材上传。

    需求：1 个音频素材 x 10 个语种 x 每语种 1 条台词 = 10 条记录
    - 对 10 种语言使用统一的台词文本
    - 每条台词用普通话素材跑一次
    - 在 Excel 中通过 voice_name 字段写明使用的是哪条素材（如 普通话女青年.wav）
    """
    sentences_by_lang = generate_unified_sentences()

    # 获取两个素材的上传凭证，并将本地 wav 上传到 S3
    logger.info("获取普通话素材上传凭证...")
    mandarin_file_id, mandarin_upload_url = get_upload_credential()
    logger.info(f"普通话素材 fileId = {mandarin_file_id}")
    logger.info("上传普通话本地素材到 S3...")
    upload_file_to_s3(mandarin_upload_url, MANDARIN_WAV)
    logger.info("普通话素材上传完成")

    logger.info("获取英语素材上传凭证...")
    english_file_id, english_upload_url = get_upload_credential()
    logger.info(f"英语素材 fileId = {english_file_id}")
    logger.info("上传英语本地素材到 S3...")
    upload_file_to_s3(english_upload_url, ENGLISH_WAV)
    logger.info("英语素材上传完成")

    tasks: List[VoiceTask] = []

    # 10 个语种的 key 列表（与 generate_random_sentences 返回一致）
    languages: List[str] = [
        "mandarin",
        "english",
        "cantonese",
        "french",
        "spanish",
        "portuguese",
        "german",
        "japanese",
        "arabic",
        "russian",
    ]

    for lang_key in languages:
        text = sentences_by_lang.get(lang_key)
        if not text:
            logger.warning(f"language={lang_key} 未生成台词，跳过")
            continue

        # 用普通话素材跑一遍
        tasks.append(
            VoiceTask(
                language=lang_key,
                text=text,
                origin_voice_file_id=mandarin_file_id,
                # 在表里清晰标注此条请求使用的素材
                name=MANDARIN_WAV,
            )
        )

        # 用英语素材再跑一遍
        tasks.append(
            VoiceTask(
                language=lang_key,
                text=text,
                origin_voice_file_id=english_file_id,
                name=ENGLISH_WAV,
            )
        )


    logger.info(f"共生成任务 {len(tasks)} 条（期望为 20 条）")
    return tasks


def run_batch(limit: Optional[int] = None) -> None:
    """
    跑批主入口。
    """
    tasks = build_all_tasks()
    if limit is not None and limit > 0:
        tasks = tasks[:limit]

    logger.info(f"共生成任务 {len(tasks)} 条，将依次提交并轮询结果")

    for i, task in enumerate(tasks, start=1):
        logger.info(
            f"--- [{i}/{len(tasks)}] language={task.language} name={task.name} ---"
        )
        try:
            task = submit_clone_task(task)
            if not task.task_id:
                logger.error(
                    f"提交失败 language={task.language}, error={task.error_msg}"
                )
            else:
                task = wait_for_task(task)
                # 如果任务成功，下载音频到本地
                if task.status == "success" and task.demo_audio_url:
                    task = download_audio_to_local(task)
        except Exception as e:
            logger.exception(f"任务执行异常 language={task.language}: {e}")
            task.status = "failed"
            task.error_msg = str(e)

        append_task_to_excel(EXCEL_PATH, EXCEL_SHEET, task)
        logger.info(
            f"完成任务 language={task.language}, status={task.status}, "
            f"audio={task.demo_audio_url}"
        )


def main():
    parser = argparse.ArgumentParser(
        description="Topview 多语言情绪音频跑批脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python topview_voice_batch.py
  python topview_voice_batch.py --limit 10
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