#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ElevenLabs 多语言情绪文本转语音跑批脚本

功能：
1. 生成各语言随机台词（复用 topview_voice_batch.generate_random_sentences）：
   - 普通话、英文、粤语、法语、西班牙语、葡萄牙语、德语、日语、阿拉伯语、俄语
   - 每种语言多条，从中取第 1 条
2. 使用 ElevenLabs 已有的两个克隆声音：
   - 英语男青年：voice_id="zcXdWQqqOwEgtMFMMrwt"
   - 普通话女青年：voice_id="TSfSALoK8WyevUg4ux5i"
   对每种语言各 1 条文本，分别用这 2 个声音做 TTS，一共 2 x 10 x 1 = 20 条记录
3. 结果写入 Excel：eleventlab_emotion_language_effect.xlsx
   - 格式与 topview_emotion_language_effect.xlsx 相同
   - demo_audio_url 字段写入本地生成的音频文件名

使用前请确认：
- 安装依赖：pip install elevenlabs python-dotenv openpyxl pandas
- 在 .env 中配置 ELEVENLABS_API_KEY 或自行在代码中设置 api_key
"""

import argparse
import logging
import os
import time
from dataclasses import dataclass
from typing import List, Optional

from dotenv import load_dotenv
from elevenlabs.client import ElevenLabs

from topview_voice_batch import (  # 复用随机台词生成与 Excel 工具
    EXCEL_SHEET,
    append_task_to_excel,
    generate_unified_sentences,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# -------------------- 基本配置 --------------------

ELEVENLABS_MODEL_ID = "eleven_multilingual_v2"

# 你提供的两个克隆声音 voice_id
VOICE_ID_ENGLISH_MALE = "zcXdWQqqOwEgtMFMMrwt"
VOICE_ID_MANDARIN_FEMALE = "jNuB4A6gdQZfbxJvhfpG"
# VOICE_ID_MANDARIN_MALE = "TSfSALoK8WyevUg4ux5i"

# Excel 文件
EXCEL_PATH = "eleventlab_emotion_language_effect.xlsx"

# 输出文件夹
OUTPUT_DIR = "eleventlab"


@dataclass
class ElevenLabsTask:
    language: str
    text: str
    voice_id: str
    voice_name: str
    task_id: Optional[str] = None  # ElevenLabs 这里没有任务 ID，可以留空
    status: Optional[str] = None
    error_msg: Optional[str] = None
    demo_audio_url: Optional[str] = None  # 本地音频文件名


# -------------------- ElevenLabs 客户端 --------------------


def build_client() -> ElevenLabs:
    """
    构建 ElevenLabs 客户端。
    优先从环境变量 ELEVENLABS_API_KEY 读取，如果没有则抛错提示。
    """
    load_dotenv()
    api_key = os.getenv("ELEVENLABS_API_KEY")
    if not api_key:
        raise RuntimeError("环境变量 ELEVENLABS_API_KEY 未设置，请在 .env 中配置后重试")
    return ElevenLabs(api_key=api_key)


def run_tts(client: ElevenLabs, task: ElevenLabsTask) -> ElevenLabsTask:
    """
    对单条任务执行文本转语音，并将结果写入本地文件。
    demo_audio_url 字段会写入文件名。
    """
    try:
        audio = client.text_to_speech.convert(
            text=task.text,
            voice_id=task.voice_id,
            model_id=ELEVENLABS_MODEL_ID,
            output_format="mp3_44100_128",
        )

        # 确保输出文件夹存在
        os.makedirs(OUTPUT_DIR, exist_ok=True)

        # 按 语言 + 声音名 生成一个可读的文件名
        safe_voice_name = task.voice_name.replace(" ", "_")
        file_name = f"eleventlab_{task.language}_{safe_voice_name}.mp3"
        file_path = os.path.join(OUTPUT_DIR, file_name)

        # SDK 返回的是一个按块(streaming) 的 generator，需要逐块写入文件
        with open(file_path, "wb") as f:
            for chunk in audio:
                if not chunk:
                    continue
                f.write(chunk)

        task.status = "success"
        task.demo_audio_url = file_path
        task.error_msg = None
    except Exception as e:
        logger.exception(
            f"TTS 失败 language={task.language}, voice_name={task.voice_name}: {e}"
        )
        task.status = "failed"
        task.error_msg = str(e)
    return task


# -------------------- 任务构造（与 topview 逻辑对齐） --------------------


def build_all_tasks() -> List[ElevenLabsTask]:
    """
    生成 2 个声音 x 10 个语种 x 1 条台词 = 20 条 ElevenLabsTask。
    - 文本复用 topview_voice_batch.generate_unified_sentences()
    - 使用统一的台词文本
    - 对每条台词分别用 普通话女青年 / 英语男青年 两个 voice_id 跑一次
    """
    sentences_by_lang = generate_unified_sentences()

    tasks: List[ElevenLabsTask] = []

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

        # 普通话女青年 voice
        tasks.append(
            ElevenLabsTask(
                language=lang_key,
                text=text,
                voice_id=VOICE_ID_MANDARIN_FEMALE,
                voice_name="普通话女青年",
            )
        )

        # 英语男青年 voice
        tasks.append(
            ElevenLabsTask(
                language=lang_key,
                text=text,
                voice_id=VOICE_ID_ENGLISH_MALE,
                voice_name="英语男青年",
            )
        )

    logger.info(f"共生成 ElevenLabs 任务 {len(tasks)} 条（期望为 20 条）")
    return tasks


# -------------------- Excel 写入（复用 topview 的结构） --------------------


def append_eleventlab_task_to_excel(task: ElevenLabsTask) -> None:
    """
    将 ElevenLabsTask 按与 topview_emotion_language_effect.xlsx 相同的结构写入
    eleventlab_emotion_language_effect.xlsx。
    - id：使用行号
    - language：task.language
    - voice_name：task.voice_name（如 普通话女青年 / 英语男青年）
    - voice_text：task.text
    - origin_voice_file_id：这里写 ElevenLabs 的 voice_id
    - task_id：ElevenLabs 当前无任务 ID，可留空
    - status：success / failed
    - demo_audio_url：本地音频文件名
    - error_msg：错误信息
    - created_at：当前时间
    """
    # 直接复用 topview_voice_batch.append_task_to_excel，以保持格式一致
    class _Proxy:
        # 构造一个具备相同属性名的对象给 append_task_to_excel 使用
        def __init__(self, t: ElevenLabsTask):
            self.language = t.language
            self.name = t.voice_name
            self.text = t.text
            self.origin_voice_file_id = t.voice_id
            self.task_id = t.task_id or ""
            self.status = t.status
            self.demo_audio_url = t.demo_audio_url
            self.error_msg = t.error_msg

    proxy = _Proxy(task)
    append_task_to_excel(EXCEL_PATH, EXCEL_SHEET, proxy)


# -------------------- 主流程 --------------------


def run_batch(limit: Optional[int] = None) -> None:
    client = build_client()
    tasks = build_all_tasks()

    if limit is not None and limit > 0:
        tasks = tasks[:limit]

    logger.info(f"开始执行 ElevenLabs TTS 跑批，共 {len(tasks)} 条任务")

    for i, task in enumerate(tasks, start=1):
        logger.info(
            f"--- [{i}/{len(tasks)}] language={task.language} "
            f"voice_name={task.voice_name} ---"
        )
        task = run_tts(client, task)
        append_eleventlab_task_to_excel(task)
        logger.info(
            f"完成任务 language={task.language}, voice_name={task.voice_name}, "
            f"status={task.status}, file={task.demo_audio_url}"
        )
        # ElevenLabs 是实时生成，一般不需要额外 sleep，这里略过


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ElevenLabs 多语言情绪文本转语音跑批脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python eleventlab_voice_batch.py
  python eleventlab_voice_batch.py --limit 10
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


