"""
name: voice_face_match.py
function:
为每个数字人角色按性别、年龄和语言匹配合适的语音音频，并生成结果文件
规则：
- 东亚角色：随机决定优先匹配普通话→粤语→英语，或粤语→普通话→英语
- 其他族裔：全部匹配英语
- “中老年”角色优先匹配中年，没找到再匹配老年
- “中年”角色没找到就尝试青年
- “青年”角色没找到就尝试中年
"""

import pandas as pd
import random

original_path = "/Users/donson/Desktop/数字人核心形象/"

# 读取文件
characters = pd.read_excel(original_path + "数字人核心形象汇总.xlsx", sheet_name="合并")
voices = pd.read_excel(original_path + "完成克隆的音频.xlsx")

# 年龄映射规则
age_map = {
    "青少年": "青年",
    "青年": "青年",
    "中年": "中年",
    "中老年": "中年",  # 先尝试中年
    "老年": "老年",
}


def get_lang_priority(ethnic):
    """
    根据族裔确定语言优先级
    - 东亚：随机决定 普通话→粤语→英语 或 粤语→普通话→英语
    - 其他族裔：英语
    """
    if ethnic == "东亚":
        if random.choice([True, False]):
            return ["普通话", "粤语", "英语"]
        else:
            return ["粤语", "普通话", "英语"]
    else:
        return ["英语"]


def get_candidates(voices, used_voices, gender, char_age, target_age, target_lang):
    """
    根据角色属性筛选音频，带回退逻辑
    """
    # 先按目标年龄筛选
    candidates = voices[
        (voices["性别"] == gender) &
        (voices["年龄（儿童/青年/中年/老年）"] == target_age) &
        (voices["语言"] == target_lang) &
        (~voices["VoiceCloneURL"].isin(used_voices))
    ]

    # --- 回退逻辑 ---
    if candidates.empty:
        if char_age == "中老年" and target_age == "中年":
            # 中老年 → 中年没找到 → 老年
            candidates = voices[
                (voices["性别"] == gender) &
                (voices["年龄（儿童/青年/中年/老年）"] == "老年") &
                (voices["语言"] == target_lang) &
                (~voices["VoiceCloneURL"].isin(used_voices))
            ]
        elif char_age == "中年":
            # 中年 → 没找到 → 青年
            candidates = voices[
                (voices["性别"] == gender) &
                (voices["年龄（儿童/青年/中年/老年）"] == "青年") &
                (voices["语言"] == target_lang) &
                (~voices["VoiceCloneURL"].isin(used_voices))
            ]
        elif char_age == "青年":
            # 青年 → 没找到 → 中年
            candidates = voices[
                (voices["性别"] == gender) &
                (voices["年龄（儿童/青年/中年/老年）"] == "中年") &
                (voices["语言"] == target_lang) &
                (~voices["VoiceCloneURL"].isin(used_voices))
            ]

    return candidates


# 匹配结果列
characters["matched_voice"] = ""
characters["matched_voice_lang"] = ""
characters["matched_voice_age"] = ""
characters["matched_voice_gender"] = ""
characters["target_lang"] = ""  # 实际匹配到的语言

# 记录已使用的音频
used_voices = set()

# ----------- 主匹配逻辑 -----------
for idx, row in characters.iterrows():
    gender = row["gender"]
    char_age = row["age"]
    ethnic = row["ethnic"]

    target_age = age_map.get(char_age, "")
    lang_priority = get_lang_priority(ethnic)

    voice_url, voice_lang, voice_age, voice_gender = "", "", "", ""

    for target_lang in lang_priority:
        candidates = get_candidates(voices, used_voices, gender, char_age, target_age, target_lang)

        if not candidates.empty:
            selected = candidates.sample(n=1).iloc[0]
            voice_url = selected["VoiceCloneURL"]
            voice_lang = selected["语言"]
            voice_age = selected["年龄（儿童/青年/中年/老年）"]
            voice_gender = selected["性别"]
            used_voices.add(voice_url)
            break  # 找到就退出

    # 写入结果
    characters.at[idx, "matched_voice"] = voice_url
    characters.at[idx, "matched_voice_lang"] = voice_lang
    characters.at[idx, "matched_voice_age"] = voice_age
    characters.at[idx, "matched_voice_gender"] = voice_gender
    characters.at[idx, "target_lang"] = voice_lang

# 标记哪些音频已被使用
voices["used"] = voices["VoiceCloneURL"].apply(lambda x: "已使用" if x in used_voices else "未使用")

# 保存结果
characters.to_csv("characters_with_voices.csv", index=False, encoding="utf-8-sig")
voices.to_csv("voices_usage_status.csv", index=False, encoding="utf-8-sig")

print("匹配完成 ✅ 已保存：characters_with_voices.csv 和 voices_usage_status.csv")
print(f"共分配语音 {len(used_voices)} 条，剩余 {len(voices) - len(used_voices)} 条未使用。")
