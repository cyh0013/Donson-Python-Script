#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MiniMax 指定台词文本转语音跑批脚本

功能：
1. 使用 MiniMax 语音克隆 API 生成指定台词的音频文件
2. 输入音频、参考音频和参考文本均保持不变
3. 为每个指定台词生成音频文件并保存到本地

使用前请确认：
- 安装依赖：pip install requests python-dotenv
- 在 .env 中配置 MINIMAX_API_KEY 或自行在代码中设置 api_key
- 本地已有素材文件：普通话女青年.wav、英语男青年.wav、普通话女青年2.wav、英语男青年2.mp3
"""

import argparse
import logging
import os
import time
from dataclasses import dataclass
from typing import List, Optional

import requests
from dotenv import load_dotenv


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# -------------------- 基本配置 --------------------

MINIMAX_API_BASE = "https://api.minimaxi.com/v1"
MINIMAX_MODEL = "speech-2.6-hd"

# 本地素材路径
# MANDARIN_WAV = "普通话女青年.wav"
MANDARIN_WAV = "12092c5150fa0001cd491b233b92374f.mp3"
ENGLISH_WAV = "英语男青年.wav"

# 参考音频路径
MANDARIN_PROMPT_WAV = "普通话女青年2.wav"
ENGLISH_PROMPT_WAV = "英语男青年2.mp3"

# 参考文本
MANDARIN_PROMPT_TEXT = "大家好，我是hilight数字人，欢迎大家使用hilight创作更多短视频素材"
ENGLISH_PROMPT_TEXT = "i am the hilight digital human, welcome to hilight,i'm excited to help you create amazing short video content"

# 输出文件夹
OUTPUT_DIR = "minimax_output"

# 指定台词列表
TARGET_TEXTS = [
"打(zhe2)力(du4)超大",
"(zhang3)大(chang2)跑(chang2)头发，(chang2)江(chang2)城(chang2)年累月",
"(shao4)年(shao3)见(shao3)言寡语，(shao3)数(shao3)量(shao3)安毋躁",
"(hao3)人(hao4)客(hao4)奇(hao4)玩，(hao4)学(hao4)胜(hao4)高骛远",
"(zhong1)午(zhong4)奖(zhong4)意(zhong4)用，(zhong1)间(zhong1)心(zhong1)流砥柱",
"近乎零(cha4)评的市场反馈，让我们在如此内(juan3)的竞争环境中，(ji3)予(le)用户十足的信心。",
"(dang1)时(dang1)然(dang1)家作主，(dang1)心(dang4)铺(dang1)机立断",
"(fa1)现(fa1)明(fa1)火(fa1)愁，头(fa4)(fa4)卡(fa1)人深省",
"看(zhe)书(zhao2)火(zhao2)急，(zhuo2)装(zhao2)凉(zhao2)迷",
"慢慢(de)(di4)面上种(di4)，草(di4)(di4)方(di4)大物博",
"(fen1)数(fen1)开(fen1)工合作，(fen1)明(fen1)心(fen1)秒必争",
"跑(de)快(de2)奖(de2)力助手，心(de2)(de2)体(de2)寸进尺",
"(zhuan4)记(chuan2)颂(chuan2)神，(chuan2)球(chuan2)话(chuan2)宗接代",
"音乐厅里(yue4)师(le4)呵呵奏乐，观众(le4)得直拍手",
"人(shen1)(cen1)差(cen1)差不齐，(can1)会者(can1)透(cen1)差之美",
"(sheng4)夏(cheng2)饭(cheng2)满(sheng4)情，(sheng4)典(sheng4)装(sheng4)行(sheng4)况空前",
"(cha4)生出(chai1)(cha1)错多，(cha1)别(cha1)异(cha1)强人意",
"轻松(de)奔跑，享受每一次户外之(xing2)。",
"(liang2)杯(liang2)身高(liang4)力而行，(shu4)(liang4)(zhi4)(liang4)(liang4)入为出",
"头(fa4)(chang2)(le)别(qia3)住，(fa4)(qia3)要戴(hao3)",
"为了(chen4)职，他必须(cheng1)一(cheng1)货物重量，并写一份(chen4)心(de1)报告。",
"(sai1)车(sai4)外(sai1)满(feng4)隙，(se4)责(se4)听(sai4)翁失马",
"我们的一切努力，皆(wei4)助您有所作(wei2)；这份(wei4)您打造的礼物，终(wei2)您所用",
"(cheng1)呼(chen4)心(cheng1)体重，(dui4)(chen4)(chen4)职(cheng1)兄道弟",
"我们关注您资产的(chang2)远增(zhang3)，(chang2)期陪伴，与时间做朋友，见证财富之树(zhang3)成，收获(chang2)久的丰盈",
"颜色(zheng4)(de)(mei2)话(shuo1)，怎么搭配(dou1)特别出色",
"(san4)步(san4)心(san4)场(jie3)(san4)，(san3)装(san3)漫(san3)兵游勇",
"(bao2)饼(bo2)情(bo2)利多销，(bo2)雾(bo2)弱(bo2)(dai4)客人",
"一(hang2)不(xing2)，(hang2)(hang2)不(xing2)",
"一(zhi1)鸡(zhi3)吃玉米，(zhi3)身(zhi3)言片语",
"这(di2)确是我所见过(de)最棒(de)设计，它(de)创意是别出心裁(de)。",
"这款(ying4)用能适(ying4)不同场景，让工作与娱(le4)无缝切换。"
]



@dataclass
class SimpleTask:
    text: str
    voice_name: str
    file_id: str  # 源音频文件的 file_id
    prompt_audio_file_id: str  # 参考音频文件的 file_id
    prompt_text: str  # 参考音频对应的文本
    voice_id: str = ""  # 将在克隆时设置
    status: Optional[str] = None
    error_msg: Optional[str] = None
    output_file: Optional[str] = None  # 本地音频文件路径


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
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"音频文件不存在: {file_path}")
    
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


def clone_voice_with_text(api_key: str, task: SimpleTask, custom_voice_id: str) -> SimpleTask:
    """
    调用克隆 API，使用指定的文本生成预览音频。
    克隆 API 会返回预览音频，我们将其保存到本地文件。
    
    Args:
        api_key: MiniMax API Key
        task: 任务对象，包含 text、file_id 等信息
        custom_voice_id: 自定义的 voice_id（用于标识不同的克隆声音）
        
    Returns:
        更新后的 task 对象，包含 status、output_file 等信息
    """
    try:
        url = f"{MINIMAX_API_BASE}/voice_clone"
        headers = _auth_headers(api_key)
        headers["Content-Type"] = "application/json"
        
        # 构建 clone_prompt
        clone_prompt = {
            "prompt_text": task.prompt_text,
            "prompt_audio": task.prompt_audio_file_id,
        }
        
        payload = {
            "file_id": task.file_id,
            "voice_id": custom_voice_id,
            "clone_prompt": clone_prompt,
            "text": task.text,
            "model": MINIMAX_MODEL,
            "language_boost": "Chinese",
        }
        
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
        
        # 生成安全的文件名（使用文本的前几个字符，去除特殊字符）
        safe_text = "".join(c if c.isalnum() or c in ("，", "。", "、", "？", "！", "；", "：") else "_" for c in task.text[:30])
        safe_voice_name = task.voice_name.replace(" ", "_").replace("女", "female").replace("男", "male").replace("普通话", "mandarin").replace("英语", "english").replace("青年", "youth")
        safe_voice_name = "".join(c if ord(c) < 128 else "_" for c in safe_voice_name)
        timestamp = int(time.time() * 1000)
        file_name = f"{safe_voice_name}_{safe_text}_{timestamp}.mp3"
        file_path = os.path.join(OUTPUT_DIR, file_name)
        
        with open(file_path, "wb") as f:
            f.write(audio_data)
        
        task.status = "success"
        task.output_file = file_path
        task.error_msg = None
        task.voice_id = custom_voice_id
        
        logger.info(f"✓ 成功生成音频: {file_path}")
        
    except Exception as e:
        logger.exception(f"克隆失败 text={task.text[:30]}..., voice_name={task.voice_name}: {e}")
        task.status = "failed"
        task.error_msg = str(e)
    
    return task


# -------------------- 任务构造 --------------------


def build_tasks(api_key: str, texts: List[str], use_mandarin: bool = True) -> List[SimpleTask]:
    """
    生成任务列表。
    
    Args:
        api_key: MiniMax API Key
        texts: 要生成的台词文本列表
        use_mandarin: True 使用普通话女青年，False 使用英语男青年
        
    Returns:
        任务列表
    """
    # 上传源音频文件
    if use_mandarin:
        logger.info("上传普通话女青年音频文件...")
        source_file_id = upload_source_audio(api_key, MANDARIN_WAV)
        logger.info(f"普通话女青年 file_id = {source_file_id}")
        
        logger.info("上传参考音频：普通话女青年2.wav...")
        prompt_file_id = upload_source_audio(api_key, MANDARIN_PROMPT_WAV, purpose="prompt_audio")
        logger.info(f"普通话女青年2 file_id = {prompt_file_id}")
        
        voice_name = "普通话女青年"
        prompt_text = MANDARIN_PROMPT_TEXT
    else:
        logger.info("上传英语男青年音频文件...")
        source_file_id = upload_source_audio(api_key, ENGLISH_WAV)
        logger.info(f"英语男青年 file_id = {source_file_id}")
        
        logger.info("上传参考音频：英语男青年2.mp3...")
        prompt_file_id = upload_source_audio(api_key, ENGLISH_PROMPT_WAV, purpose="prompt_audio")
        logger.info(f"英语男青年2 file_id = {prompt_file_id}")
        
        voice_name = "英语男青年"
        prompt_text = ENGLISH_PROMPT_TEXT
    
    # 为每个文本创建任务
    tasks: List[SimpleTask] = []
    for text in texts:
        tasks.append(
            SimpleTask(
                text=text,
                voice_name=voice_name,
                file_id=source_file_id,
                prompt_audio_file_id=prompt_file_id,
                prompt_text=prompt_text,
            )
        )
    
    logger.info(f"共生成 {len(tasks)} 条任务")
    return tasks


# -------------------- 主流程 --------------------


def run_batch(texts: List[str], use_mandarin: bool = True, limit: Optional[int] = None) -> None:
    """
    执行批量生成任务。
    
    Args:
        texts: 要生成的台词文本列表
        use_mandarin: True 使用普通话女青年，False 使用英语男青年
        limit: 最多处理多少条任务（用于测试，默认全部）
    """
    api_key = get_api_key()
    tasks = build_tasks(api_key, texts, use_mandarin=use_mandarin)
    
    if limit is not None and limit > 0:
        tasks = tasks[:limit]
        logger.info(f"限制处理数量为 {limit} 条")
    
    logger.info(f"开始执行 MiniMax 语音克隆跑批，共 {len(tasks)} 条任务")
    
    success_count = 0
    failed_count = 0
    
    # 为每个任务生成唯一的 voice_id
    for i, task in enumerate(tasks, start=1):
        logger.info(
            f"\n--- [{i}/{len(tasks)}] 处理任务 ---"
        )
        logger.info(f"文本: {task.text}")
        logger.info(f"声音: {task.voice_name}")
        
        # 为每个任务生成唯一的 voice_id
        safe_name = task.voice_name.replace(" ", "_").replace("女", "female").replace("男", "male").replace("普通话", "mandarin").replace("英语", "english").replace("青年", "youth")
        safe_name = "".join(c if ord(c) < 128 else "_" for c in safe_name)
        timestamp = int(time.time() * 1000)
        custom_voice_id = f"{safe_name}_{i}_{timestamp}"
        
        task = clone_voice_with_text(api_key, task, custom_voice_id)
        
        if task.status == "success":
            success_count += 1
        else:
            failed_count += 1
            logger.error(f"✗ 任务失败: {task.error_msg}")
        
        # MiniMax API 可能有速率限制，添加短暂延迟
        if i < len(tasks):
            time.sleep(0.5)
    
    logger.info(f"\n=== 批量处理完成 ===")
    logger.info(f"成功: {success_count} 条")
    logger.info(f"失败: {failed_count} 条")
    logger.info(f"输出目录: {os.path.abspath(OUTPUT_DIR)}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="MiniMax 指定台词文本转语音跑批脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python minimax_voice_simple_batch.py
  python minimax_voice_simple_batch.py --limit 5
  python minimax_voice_simple_batch.py --english
  python minimax_voice_simple_batch.py --english --limit 3
""",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="最多处理多少条任务（用于测试，默认全部）",
    )
    parser.add_argument(
        "--english",
        action="store_true",
        help="使用英语男青年（默认使用普通话女青年）",
    )
    
    args = parser.parse_args()
    run_batch(
        texts=TARGET_TEXTS,
        use_mandarin=not args.english,
        limit=args.limit,
    )


if __name__ == "__main__":
    main()




