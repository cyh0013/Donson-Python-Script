#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
人物形象证件照提示词生成器

功能：
1. 从维度文件中读取各个维度的值
2. 随机抽取各维度值
3. 拼接成完整的中文提示词
4. 支持输出为文本文件或Excel文件

使用方式：
  python generate_portrait_prompt.py --count 100 --output prompts.txt
  python generate_portrait_prompt.py --count 50 --output prompts.xlsx
"""

import os
import sys
import random
import argparse
from typing import Dict, List
from pathlib import Path

try:
    import pandas as pd
except ImportError:
    print("错误：需要安装 pandas 库")
    print("请运行: pip install pandas openpyxl")
    sys.exit(1)


class PromptGenerator:
    """提示词生成器"""
    
    def __init__(self, dimensions_file: str = "portrait_prompt_dimensions.txt"):
        """
        初始化生成器
        
        Args:
            dimensions_file: 维度文件路径
        """
        self.dimensions_file = dimensions_file
        self.dimensions = {}
        self.load_dimensions()
    
    def load_dimensions(self):
        """从文件加载维度数据"""
        if not os.path.exists(self.dimensions_file):
            raise FileNotFoundError(f"维度文件不存在: {self.dimensions_file}")
        
        current_dimension = None
        
        with open(self.dimensions_file, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                
                # 跳过空行和注释
                if not line or line.startswith('#'):
                    continue
                
                # 解析维度定义
                if ':' in line:
                    parts = line.split(':', 1)
                    dimension_name = parts[0].strip()
                    values_str = parts[1].strip()
                    
                    # 分割值
                    values = [v.strip() for v in values_str.split(',') if v.strip()]
                    if values:
                        self.dimensions[dimension_name] = values
                        current_dimension = dimension_name
                elif current_dimension and line:
                    # 续行（如果值跨多行）
                    values = [v.strip() for v in line.split(',') if v.strip()]
                    if values:
                        self.dimensions[current_dimension].extend(values)
        
        # 验证必要维度（背景和构图是固定的，不需要在维度文件中）
        required_dimensions = ['age', 'gender', 'ethnicity', 'body_type']
        missing = [d for d in required_dimensions if d not in self.dimensions]
        if missing:
            raise ValueError(f"缺少必要维度: {missing}")
        
        # 检查服装维度（可选，但建议有）
        if 'clothing_male' not in self.dimensions or 'clothing_female' not in self.dimensions:
            print("警告：未找到服装维度，将使用默认值")
        
        print(f"成功加载 {len(self.dimensions)} 个维度")
        for dim_name, values in self.dimensions.items():
            print(f"  {dim_name}: {len(values)} 个值")
    
    def generate_prompt(self) -> tuple:
        """
        生成一个随机提示词
        
        Returns:
            (prompt_text, dimension_values) 元组
            prompt_text: 提示词文本
            dimension_values: 维度值字典
        """
        # 基础维度（必须）
        age = random.choice(self.dimensions['age'])
        gender = random.choice(self.dimensions['gender'])
        ethnicity = random.choice(self.dimensions['ethnicity'])
        body_type = random.choice(self.dimensions['body_type'])
        quality = random.choice(self.dimensions['quality'])
        
        # 固定要求（不随机）
        background = "纯白色背景"  # 固定
        composition = "画面构图包含完整双肩、完整胳膊（可穿着衣服）以及胸部的上半身，人物至少包含完整的胳膊肩膀和胸口，不能只是头部面部照片"  # 固定
        
        # 发型（根据性别选择）
        if gender == '男性':
            hairstyle = random.choice(self.dimensions.get('hairstyle_male', ['短发']))
        else:
            hairstyle = random.choice(self.dimensions.get('hairstyle_female', ['长发']))
        
        # 服装（根据性别选择）
        if gender == '男性':
            clothing = random.choice(self.dimensions.get('clothing_male', ['正装']))
        else:
            clothing = random.choice(self.dimensions.get('clothing_female', ['正装']))
        
        # 构建提示词（使用自然语言，而非词汇罗列）
        # 格式：一张[质量描述]的[风格]，画面中是一位[年龄][性别][人种]，[体型]，[发型描述]，[服装描述]，[构图描述]，[背景描述]
        
        # 构建自然语言描述
        prompt = f"一张{quality}的专业证件照，画面中是一位{age}{gender}{ethnicity}，{body_type}，"
        
        # 发型描述
        if "分" in hairstyle:
            prompt += f"发型{hairstyle}，"
        else:
            prompt += f"留着{hairstyle}发型，"
        
        # 服装描述
        prompt += f"穿着{clothing}，"
        
        # 构图和背景（强调包含胳膊肩膀和胸口，可以是穿着衣服的）
        prompt += f"{composition}，{background}，风格正式端庄，构图范围必须包含完整的胳膊（可穿着衣服）、肩膀和胸口"
        
        # 构建维度值字典
        dimension_values = {
            'age': age,
            'gender': gender,
            'ethnicity': ethnicity,
            'body_type': body_type,
            'quality': quality,
            'hairstyle': hairstyle,
            'clothing': clothing,
            'background': background,
            'composition': composition
        }
        
        return prompt, dimension_values
    
    def generate_negative_prompt(self) -> str:
        """生成负面提示词（固定包含所有负面词，不随机）"""
        if 'negative' in self.dimensions:
            # 包含所有负面词，不随机
            return "，".join(self.dimensions['negative'])
        return ""
    
    def generate_prompts(self, count: int) -> List[Dict]:
        """生成多个提示词"""
        prompts = []
        
        for i in range(count):
            prompt, dimension_values = self.generate_prompt()
            negative = self.generate_negative_prompt()
            
            prompts.append({
                '序号': i + 1,
                '提示词': prompt,
                '负面提示词': negative,
                '维度值': dimension_values  # 添加维度值信息
            })
        
        return prompts
    
    def save_to_txt(self, prompts: List[Dict], output_file: str):
        """保存为文本文件（同一行格式）"""
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(f"# 人物形象证件照提示词库 - 共生成 {len(prompts)} 条提示词\n")
            
            for item in prompts:
                # 同一行输出，使用 | 分隔
                line_parts = [f"序号{item['序号']}", item['提示词']]
                if item['负面提示词']:
                    line_parts.append(f"负面提示词:{item['负面提示词']}")
                f.write(" | ".join(line_parts) + "\n")
        
        print(f"提示词已保存到: {output_file}")
    
    def save_to_excel(self, prompts: List[Dict], output_file: str):
        """保存为Excel文件"""
        df = pd.DataFrame(prompts)
        df.to_excel(output_file, index=False, engine='openpyxl')
        print(f"提示词已保存到: {output_file}")
    
    def save_to_csv(self, prompts: List[Dict], output_file: str):
        """保存为CSV文件"""
        df = pd.DataFrame(prompts)
        df.to_csv(output_file, index=False, encoding='utf-8-sig')
        print(f"提示词已保存到: {output_file}")


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='人物形象证件照提示词生成器')
    parser.add_argument('--count', type=int, default=100,
                       help='生成提示词数量（默认: 100）')
    parser.add_argument('--dimensions', type=str, default='portrait_prompt_dimensions.txt',
                       help='维度文件路径（默认: portrait_prompt_dimensions.txt）')
    parser.add_argument('--output', type=str, default='portrait_prompts.txt',
                       help='输出文件路径（默认: portrait_prompts.txt，支持 .txt, .csv, .xlsx）')
    parser.add_argument('--seed', type=int, default=None,
                       help='随机种子（用于可重复生成）')
    
    args = parser.parse_args()
    
    # 设置随机种子
    if args.seed is not None:
        random.seed(args.seed)
        print(f"使用随机种子: {args.seed}")
    
    try:
        # 创建生成器
        generator = PromptGenerator(args.dimensions)
        
        # 生成提示词
        print(f"\n正在生成 {args.count} 条提示词...")
        prompts = generator.generate_prompts(args.count)
        
        # 保存文件
        output_path = Path(args.output)
        if output_path.suffix.lower() == '.xlsx':
            generator.save_to_excel(prompts, args.output)
        elif output_path.suffix.lower() == '.csv':
            generator.save_to_csv(prompts, args.output)
        else:
            generator.save_to_txt(prompts, args.output)
        
        # 显示示例（同一行格式）
        print("\n示例提示词（前3条）：")
        print("=" * 100)
        for i in range(min(3, len(prompts))):
            line_parts = [f"序号{prompts[i]['序号']}", prompts[i]['提示词']]
            if prompts[i]['负面提示词']:
                line_parts.append(f"负面提示词:{prompts[i]['负面提示词']}")
            print(" | ".join(line_parts))
        
        print(f"\n成功生成 {len(prompts)} 条提示词！")
        
    except Exception as e:
        print(f"生成提示词失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

