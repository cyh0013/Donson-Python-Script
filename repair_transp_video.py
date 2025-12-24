#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
transp_video 修复脚本

用途：
- 从 batch_process.log 中解析遗留的 transp_video task_id
- 基于日志中的行号映射回 Excel 行，轮询查询任务结果（60s/次，最长30分钟）
- 成功后上传到 OBS，并把结果写回 Excel 对应行（transp_bg_video_url）

使用方式：
  python repair_transp_video.py --log batch_process.log --workers 10
"""

import argparse
import concurrent.futures
import os
import re
import sys
import time
from typing import Dict, List, Optional

from batch_processor import BatchProcessor, logger


TASK_ID_REGEXES: List[re.Pattern] = [
    # transp_video任务运行中 (行123), task_id: xxxxx
    re.compile(r"transp_video任务运行中 \(行(?P<row>\d+)\), task_id: (?P<task>[A-Za-z0-9-]+)")
]


def parse_log_for_tasks(log_path: str) -> Dict[str, Optional[int]]:
    """从日志中解析 transp_video 的 task_id 到 row_index 的映射。
    优先采用带行号的日志；只有 taskId 无行号时，row_index 记为 None。
    返回: task_id -> row_index
    """
    if not os.path.exists(log_path):
        raise FileNotFoundError(f"日志文件不存在: {log_path}")

    task_map: Dict[str, Optional[int]] = {}

    with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if 'transp_video' not in line and 'video_matting' not in line and 'taskId' not in line:
                continue
            for pattern in TASK_ID_REGEXES:
                m = pattern.search(line)
                if m:
                    task_id = m.group('task') if 'task' in m.groupdict() else None
                    if not task_id:
                        continue
                    row = None
                    if 'row' in m.groupdict():
                        try:
                            row = int(m.group('row'))
                        except Exception:
                            row = None
                    # 优先保留带行号的映射
                    if task_id not in task_map or (task_map[task_id] is None and row is not None):
                        task_map[task_id] = row
                    break

    logger.info(f"日志解析完成，发现transp_video任务: {len(task_map)}")
    return task_map


def main():
    parser = argparse.ArgumentParser(description='transp_video 修复脚本')
    parser.add_argument('--log', default='batch_process.log', help='日志文件路径')
    parser.add_argument('--workers', type=int, default=10, help='并行查询/上传并发数')
    args = parser.parse_args()

    task_map = parse_log_for_tasks(args.log)
    if not task_map:
        logger.info('未在日志中解析到transp_video的task_id，退出')
        return

    processor = BatchProcessor('tv')
    df = processor.read_excel_data()

    # 构建运行中的任务集合，只处理 Excel 中结果为空的行（若能定位行）
    running_tasks: List[Dict] = []
    for task_id, row_index in task_map.items():
        # 如果能定位到行，且该行已存在结果，则跳过
        if row_index is not None:
            try:
                existing = str(processor.updated_df.at[row_index, 'transp_bg_video_url'])
                if existing and existing.strip() and existing.strip().lower() != 'nan':
                    continue
                original_row = df.iloc[row_index]
            except Exception:
                original_row = None
        else:
            original_row = None

        running_tasks.append({
            'task_id': task_id,
            'row_index': row_index if row_index is not None else -1,
            'original_row': original_row,
            'start_time': time.time(),
            'last_query_time': 0,
            'status': 'running'
        })

    if not running_tasks:
        logger.info('没有需要修复的任务（可能均已写回Excel）')
        return

    logger.info(f"进入修复流程，共{len(running_tasks)}个任务需要查询")

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        completed = 0
        while running_tasks:
            # 选择需要查询的任务（间隔 >= 60 秒）
            now = time.time()
            to_query = [t for t in running_tasks if now - t.get('last_query_time', 0) >= 60]
            if not to_query:
                time.sleep(5)
                continue

            future_to_task = {}
            for t in to_query:
                t['last_query_time'] = now
                future = executor.submit(
                    processor.query_transp_video_result,
                    t['task_id'],
                    t['row_index'] if t['row_index'] is not None else -1,
                )
                future_to_task[future] = t

            for future in concurrent.futures.as_completed(future_to_task):
                t = future_to_task[future]
                try:
                    result = future.result()
                except Exception as e:
                    logger.error(f"查询异常 task_id={t['task_id']}: {e}")
                    result = None

                elapsed = time.time() - t['start_time']

                if result:
                    # 有结果，执行上传 & 写回
                    file_url = processor.extract_file_url(result)
                    if not file_url:
                        logger.error(f"未获取到文件URL，跳过 task_id={t['task_id']}")
                        running_tasks.remove(t)
                        continue

                    # 取digital_id（优先Excel行）
                    if t['original_row'] is not None and 'digital_id' in t['original_row']:
                        digital_id = str(t['original_row']['digital_id'])
                    else:
                        # 兜底：使用task_id命名，避免丢失
                        digital_id = t['task_id']

                    obs_url = processor.upload_to_obs(file_url, digital_id, 'temp.mp4')
                    if obs_url and t['row_index'] is not None and t['row_index'] >= 0:
                        processor.update_excel_with_obs_url(t['row_index'], obs_url)
                        completed += 1
                        logger.info(f"修复完成: 行{t['row_index']} -> {obs_url}")
                    else:
                        logger.warning(f"修复上传或写回失败 task_id={t['task_id']}")

                    running_tasks.remove(t)
                else:
                    if elapsed >= 1800:  # 30分钟
                        logger.error(f"任务超时丢弃 task_id={t['task_id']} 运行{elapsed:.1f}s")
                        running_tasks.remove(t)
                    # 否则继续等待下一轮

            # 进度
            logger.info(f"修复进度: {completed} 已完成，剩余 {len(running_tasks)}")

    # 保存Excel
    ts = time.strftime('%Y%m%d_%H%M%S')
    out = f"数字人素材v1.1跑批_tv_repair_{ts}.xlsx"
    processor.save_updated_excel(out)
    logger.info(f"修复流程结束，已输出: {out}")


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        logger.warning('用户中断')
        sys.exit(1)


