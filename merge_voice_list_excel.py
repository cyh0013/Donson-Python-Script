#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
合并语音列表 Excel 文件
将补充文件的数据合并到原始文件中
"""

import os
from openpyxl import load_workbook
from openpyxl.styles import Font, Alignment, PatternFill
from datetime import datetime
import sys

def merge_excel_files(original_file: str, supplement_file: str, output_file: str = None):
    """
    合并两个 Excel 文件
    
    Args:
        original_file: 原始 Excel 文件路径
        supplement_file: 补充 Excel 文件路径
        output_file: 输出文件路径（如果为 None，则覆盖原始文件）
    """
    if not os.path.exists(original_file):
        print(f"❌ 错误：原始文件不存在: {original_file}")
        return False
    
    if not os.path.exists(supplement_file):
        print(f"❌ 错误：补充文件不存在: {supplement_file}")
        return False
    
    print(f"📖 读取原始文件: {original_file}")
    wb_original = load_workbook(original_file)
    ws_original = wb_original.active
    
    print(f"📖 读取补充文件: {supplement_file}")
    wb_supplement = load_workbook(supplement_file)
    ws_supplement = wb_supplement.active
    
    # 获取原始文件的数据行数
    original_row_count = ws_original.max_row
    print(f"   原始文件数据行数: {original_row_count - 1} (不含表头)")
    
    # 获取补充文件的数据行数
    supplement_row_count = ws_supplement.max_row
    print(f"   补充文件数据行数: {supplement_row_count - 1} (不含表头)")
    
    # 从补充文件复制数据（跳过表头）
    new_row = original_row_count + 1
    for row_idx in range(2, supplement_row_count + 1):
        for col_idx in range(1, ws_supplement.max_column + 1):
            cell_value = ws_supplement.cell(row=row_idx, column=col_idx).value
            ws_original.cell(row=new_row, column=col_idx, value=cell_value)
        new_row += 1
    
    # 确定输出文件名
    if output_file is None:
        # 备份原文件
        backup_file = original_file.replace('.xlsx', f'_backup_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx')
        print(f"💾 备份原始文件: {backup_file}")
        wb_backup = load_workbook(original_file)
        wb_backup.save(backup_file)
        output_file = original_file
    
    # 保存合并后的文件
    print(f"💾 保存合并文件: {output_file}")
    wb_original.save(output_file)
    
    final_row_count = ws_original.max_row
    print(f"\n✅ 合并完成！")
    print(f"   最终数据行数: {final_row_count - 1} (不含表头)")
    print(f"   新增数据: {final_row_count - original_row_count} 条")
    
    return True


def main():
    """主函数"""
    print("=" * 60)
    print("Excel 文件合并工具")
    print("=" * 60)
    
    # 默认文件路径（可以根据实际情况修改）
    original_file = "voice_list_20251223_095620.xlsx"
    supplement_file = "voice_list_supplement_20251223_095906.xlsx"
    
    # 如果命令行提供了参数，使用命令行参数
    if len(sys.argv) >= 3:
        original_file = sys.argv[1]
        supplement_file = sys.argv[2]
        if len(sys.argv) >= 4:
            output_file = sys.argv[3]
        else:
            output_file = None
    else:
        # 查找最新的文件
        print("🔍 自动查找文件...")
        files = [f for f in os.listdir('.') if f.startswith('voice_list') and f.endswith('.xlsx')]
        if files:
            # 按修改时间排序
            files.sort(key=lambda x: os.path.getmtime(x), reverse=True)
            if len(files) >= 2:
                supplement_file = files[0]  # 最新的（补充文件）
                original_file = files[1]   # 第二新的（原始文件）
                print(f"   找到原始文件: {original_file}")
                print(f"   找到补充文件: {supplement_file}")
            elif len(files) == 1:
                print(f"   只找到一个文件: {files[0]}")
                print("   请手动指定文件路径")
                return
        output_file = None
    
    # 确认操作
    print(f"\n📋 合并计划:")
    print(f"   原始文件: {original_file}")
    print(f"   补充文件: {supplement_file}")
    if output_file:
        print(f"   输出文件: {output_file}")
    else:
        print(f"   输出文件: {original_file} (覆盖原始文件)")
    
    # 执行合并
    success = merge_excel_files(original_file, supplement_file, output_file)
    
    if success:
        print("\n🎉 合并成功！")
    else:
        print("\n❌ 合并失败！")


if __name__ == "__main__":
    main()

