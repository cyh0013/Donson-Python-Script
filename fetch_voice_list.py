#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
调用 MiniMax 语音列表接口，获取不同性别、年龄、口音、语言组合的语音数据
并将结果写入 Excel 文件
"""

import requests
import json
import time
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter
from typing import List, Dict, Any, Optional
import itertools

# API 配置
API_URL = "https://www.minimaxi.com/v1/api/audio/voice/list"
TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJleHAiOjE3Njk5MTA0MzAsInVzZXIiOnsiaWQiOiI0NTIxMTE0MzQxMTI3NTc3NjIiLCJuYW1lIjoi5o6i57Si6ICFNzc2MiIsImF2YXRhciI6Imh0dHBzOi8vY2RuLmhhaWx1b2FpLmNvbS9wcm9kLzIwMjUtMDMtMTItMjAvdXNlcl9hdmF0YXIvMTc0MTc4MTUxMjUwNDYyNzExMy0yMTExOTE4Nzk0ODY2Njg4MDFvdmVyc2l6ZS5wbmciLCJkZXZpY2VJRCI6IjQ1MDczNzMyOTA0NDExNTQ1OCIsImlzQW5vbnltb3VzIjpmYWxzZX19.GvynQmCiZSGr_k-jaQj4CnmPnoBvYS4eu19D-42MICU"

# 请求头
HEADERS = {
    'accept': 'application/json, text/plain, */*',
    'accept-language': 'zh-CN,zh-TW;q=0.9,zh;q=0.8,en-US;q=0.7,en;q=0.6',
    'content-type': 'application/json',
    'origin': 'https://www.minimaxi.com',
    'referer': 'https://www.minimaxi.com/audio/voices',
    'token': TOKEN,
    'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36'
}

# 查询参数
QUERY_PARAMS = {
    'device_platform': 'web',
    'app_id': '3001',
    'version_code': '22201',
    'biz_id': '1',
    'uuid': 'f61033d4-23d0-4189-93e1-94aa1cc8afb8',
    'lang': 'zh-Hans',
    'device_id': '450737329044115458',
    'os_name': 'Windows',
    'browser_name': 'chrome',
    'device_memory': '8',
    'cpu_core_num': '16',
    'browser_language': 'zh-CN',
    'browser_platform': 'Win32',
    'screen_width': '1441',
    'screen_height': '961',
    'unix': str(int(time.time() * 1000))
}

# 维度定义
GENDERS = ['男', '女']
AGES = ['少年', '青年', '中青年', '中年', '中老年', '老年']
ACCENTS = ['中国-南方', '中国-北方', '英语-美音', '英语-英音', '英语-澳洲口音', '英语-印度口音']
LANGUAGES = [
    '中文-普通话', '中文-粤语', '阿拉伯语', '英语', '法语', '德语', '印尼语',
    '意大利语', '日语', '韩语', '葡萄牙语', '俄语', '西班牙语', '土耳其语',
    '荷兰语', '乌克兰语', '越南语', '泰语', '波兰语', '罗马尼亚语', '希腊语',
    '捷克语', '芬兰语', '印地语', '保加利亚语', '丹麦语', '希伯来语', '马来语',
    '波斯语', '斯洛伐克语', '瑞典语', '克罗地亚语', '菲律宾语', '匈牙利语',
    '挪威语', '斯洛文尼亚语', '尼诺斯克', '泰米尔', '阿非利卡语'
]

# 语言与口音的对应关系（用于生成合理的组合）
# 注意：口音只针对英语和中文-普通话，其他语种不会有这些口音
# 即使是普通话和英语，也不一定会携带口音，口音为空也是常见的排列组合条件
LANGUAGE_ACCENT_MAP = {
    '中文-普通话': ['中国-南方', '中国-北方', None],  # None 表示可以不选口音
    '英语': ['英语-美音', '英语-英音', '英语-澳洲口音', '英语-印度口音', None],
    # 其他所有语言（包括中文-粤语）都不选口音，只有 None
}


def generate_combinations():
    """
    生成所有可能的组合
    
    Returns:
        组合列表，每个组合是一个字典，包含 gender, age, accent, language, tag_list
    """
    combinations = []
    
    for gender in GENDERS:
        for age in AGES:
            for language in LANGUAGES:
                # 获取该语言对应的口音选项
                # 如果在映射表中，使用映射表的值；否则只允许不选口音
                accent_options = LANGUAGE_ACCENT_MAP.get(language, [None])
                
                for accent in accent_options:
                    # 构建 tag_list
                    tag_list = [gender, age]
                    
                    if accent:
                        tag_list.append(accent)
                    tag_list.append(language)
                    
                    combinations.append({
                        'gender': gender,
                        'age': age,
                        'accent': accent if accent else '',
                        'language': language,
                        'tag_list': tag_list
                    })
    
    return combinations


def call_voice_list_api(tag_list: List[str], page: int = 1, page_size: int = 30, max_retries: int = 3) -> Optional[Dict[str, Any]]:
    """
    调用语音列表接口
    
    Args:
        tag_list: 标签列表
        page: 页码
        page_size: 每页数量
        max_retries: 最大重试次数
    
    Returns:
        API 返回的 JSON 数据，失败返回 None
    """
    # 更新 unix 时间戳
    QUERY_PARAMS['unix'] = str(int(time.time() * 1000))
    
    # 请求体
    payload = {
        "is_system": True,
        "is_collect": False,
        "page": page,
        "page_size": page_size,
        "tag_list": tag_list
    }
    
    for attempt in range(max_retries):
        try:
            response = requests.post(
                API_URL,
                headers=HEADERS,
                params=QUERY_PARAMS,
                json=payload,
                timeout=60
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.Timeout as e:
            if attempt < max_retries - 1:
                wait_time = (attempt + 1) * 5
                print(f"  ⚠️  请求超时，{wait_time}秒后重试 (第 {attempt + 2}/{max_retries} 次)...")
                time.sleep(wait_time)
            else:
                print(f"  ❌ API 调用失败: 超时，已重试 {max_retries} 次")
                return None
        except requests.exceptions.RequestException as e:
            if attempt < max_retries - 1:
                wait_time = (attempt + 1) * 2
                print(f"  ⚠️  请求失败，{wait_time}秒后重试 (第 {attempt + 2}/{max_retries} 次)...")
                time.sleep(wait_time)
            else:
                print(f"  ❌ API 调用失败: {e}")
                return None
    
    return None


def fetch_all_voices(combination: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    获取指定组合的所有语音数据（处理分页）
    
    Args:
        combination: 组合字典，包含 gender, age, accent, language, tag_list
    
    Returns:
        所有语音数据列表
    """
    all_voices = []
    page = 1
    page_size = 30
    
    tag_list = combination['tag_list']
    combo_str = f"性别={combination['gender']}, 年龄={combination['age']}, 口音={combination['accent']}, 语言={combination['language']}"
    
    print(f"📡 正在获取: {combo_str}...")
    
    while True:
        result = call_voice_list_api(tag_list, page, page_size)
        
        if result is None:
            print(f"  ⚠️  第 {page} 页获取失败，跳过该页继续...")
            if page > 3:  # 如果连续3页都失败，停止获取
                break
            page += 1
            continue
        
        # 检查响应状态
        status_info = result.get('statusInfo', {})
        if status_info.get('code') != 0:
            print(f"  ⚠️  API 返回错误: {status_info.get('message', '未知错误')}")
            break
        
        # 提取数据
        data = result.get('data', {})
        voice_list = data.get('voice_list', [])
        total = data.get('total', 0)
        has_more = data.get('has_more', False)
        
        # 添加查询条件信息到每条记录
        for voice in voice_list:
            voice['query_gender'] = combination['gender']
            voice['query_age'] = combination['age']
            voice['query_accent'] = combination['accent']
            voice['query_language'] = combination['language']
        
        all_voices.extend(voice_list)
        
        print(f"  ✓ 第 {page} 页: 获取 {len(voice_list)} 条，总计 {len(all_voices)}/{total} 条")
        
        # 如果没有更多数据，退出循环
        if not has_more or len(voice_list) == 0:
            break
        
        page += 1
        time.sleep(1)  # 避免请求过快
    
    print(f"✅ 完成: {combo_str}, 共获取 {len(all_voices)} 条数据\n")
    return all_voices


def write_to_excel(all_results: List[Dict[str, Any]], filename: str = None):
    """
    将所有结果写入 Excel 文件
    
    Args:
        all_results: 所有语音数据列表
        filename: 输出文件名
    """
    if filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"voice_list_{timestamp}.xlsx"
    
    wb = Workbook()
    ws = wb.active
    ws.title = "语音列表"
    
    # 定义表头
    headers = [
        '查询性别', '查询年龄', '查询口音', '查询语言',
        '语音ID', '父语音ID', '语音名称', '唯一ID',
        '标签列表', '描述',
        '封面URL', '示例音频URL',
        '创建时间', '更新时间',
        '是否收藏', '语音状态', '生成渠道',
        '文件ID', '分组ID'
    ]
    
    # 写入表头
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    
    # 写入数据
    row_idx = 2
    for voice in all_results:
        # 标签列表转换为字符串
        tag_list = voice.get('tag_list', [])
        tag_str = ', '.join(tag_list) if isinstance(tag_list, list) else str(tag_list)
        
        # 时间戳转换
        create_time = voice.get('create_time', 0)
        update_time = voice.get('update_time', 0)
        
        create_time_str = ''
        update_time_str = ''
        if create_time:
            try:
                create_time_str = datetime.fromtimestamp(create_time / 1000).strftime("%Y-%m-%d %H:%M:%S")
            except:
                create_time_str = str(create_time)
        if update_time:
            try:
                update_time_str = datetime.fromtimestamp(update_time / 1000).strftime("%Y-%m-%d %H:%M:%S")
            except:
                update_time_str = str(update_time)
        
        row_data = [
            voice.get('query_gender', ''),
            voice.get('query_age', ''),
            voice.get('query_accent', ''),
            voice.get('query_language', ''),
            voice.get('voice_id', ''),
            voice.get('parent_voice_id', ''),
            voice.get('voice_name', ''),
            voice.get('uniq_id', ''),
            tag_str,
            voice.get('description', ''),
            voice.get('cover_url', ''),
            voice.get('sample_audio', ''),
            create_time_str,
            update_time_str,
            '是' if voice.get('collected', False) else '否',
            voice.get('voice_status', ''),
            voice.get('generate_channel', ''),
            voice.get('file_id', ''),
            voice.get('group_id', '')
        ]
        
        for col_idx, value in enumerate(row_data, 1):
            ws.cell(row=row_idx, column=col_idx, value=value)
        
        row_idx += 1
    
    # 调整列宽
    column_widths = {
        'A': 10,  # 查询性别
        'B': 10,  # 查询年龄
        'C': 15,  # 查询口音
        'D': 15,  # 查询语言
        'E': 20,  # 语音ID
        'F': 15,  # 父语音ID
        'G': 20,  # 语音名称
        'H': 25,  # 唯一ID
        'I': 40,  # 标签列表
        'J': 50,  # 描述
        'K': 60,  # 封面URL
        'L': 60,  # 示例音频URL
        'M': 20,  # 创建时间
        'N': 20,  # 更新时间
        'O': 10,  # 是否收藏
        'P': 10,  # 语音状态
        'Q': 10,  # 生成渠道
        'R': 15,  # 文件ID
        'S': 10   # 分组ID
    }
    
    for col_letter, width in column_widths.items():
        ws.column_dimensions[col_letter].width = width
    
    # 冻结首行
    ws.freeze_panes = 'A2'
    
    # 保存文件
    wb.save(filename)
    print(f"✅ Excel 文件已保存: {filename}")
    print(f"📊 共写入 {len(all_results)} 条数据")


def main():
    """主函数"""
    print("=" * 80)
    print("MiniMax 语音列表数据获取工具（完整组合版）")
    print("=" * 80)
    
    # 生成所有组合
    combinations = generate_combinations()
    total_combinations = len(combinations)
    
    print(f"📋 维度配置:")
    print(f"   性别: {len(GENDERS)} 种 ({', '.join(GENDERS)})")
    print(f"   年龄: {len(AGES)} 种 ({', '.join(AGES)})")
    print(f"   口音: {len(ACCENTS)} 种")
    print(f"   语言: {len(LANGUAGES)} 种")
    print(f"\n📊 总组合数: {total_combinations} 种\n")
    
    all_results = []
    success_count = 0
    fail_count = 0
    
    # 遍历所有组合
    for idx, combination in enumerate(combinations, 1):
        print(f"[{idx}/{total_combinations}] ", end='')
        voices = fetch_all_voices(combination)
        
        if voices:
            all_results.extend(voices)
            success_count += 1
        else:
            fail_count += 1
        
        # 每10个组合后稍作休息
        if idx % 10 == 0:
            print(f"⏸️  已处理 {idx}/{total_combinations} 个组合，休息 2 秒...\n")
            time.sleep(2)
        else:
            time.sleep(0.5)  # 避免请求过快
    
    # 写入 Excel
    if all_results:
        write_to_excel(all_results)
        print(f"\n🎉 完成！")
        print(f"   ✅ 成功组合: {success_count}/{total_combinations}")
        print(f"   ❌ 失败组合: {fail_count}/{total_combinations}")
        print(f"   📊 共获取 {len(all_results)} 条语音数据")
    else:
        print("\n⚠️  未获取到任何数据")


if __name__ == "__main__":
    main()
