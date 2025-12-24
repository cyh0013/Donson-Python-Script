"""
name: run_voice_match_current_files.py
purpose:
使用本地两份 Excel：
- 角色信息：biao_zhu_core_digital_human_avatar_result.xlsx
- 可用音频：可用数字人口播音频素材集.xlsx
严格遵循 voice_face_match.py 的匹配规则，输出匹配结果
"""

import random
import pandas as pd
from pathlib import Path


def get_lang_priority(ethnic: str, preferred_lang: str = "") -> list[str]:
    """
    根据族裔和角色偏好语言确定语言优先级
    - 如果角色表中有 audio_language 字段且有效，优先使用该语言（精确匹配）
    - 否则按族裔规则：
      - 东亚：随机决定 普通话→粤语→英语 或 粤语→普通话→英语
      - 其他族裔：英语
    """
    # 优先使用角色表中指定的语言（精确匹配）
    if preferred_lang and preferred_lang in ["普通话", "粤语", "英语"]:
        if ethnic == "东亚":
            # 如果偏好语言是中文/粤语，则按偏好→其他中文→英语的顺序
            if preferred_lang == "普通话":
                return ["普通话", "粤语", "英语"]
            elif preferred_lang == "粤语":
                return ["粤语", "普通话", "英语"]
            else:  # 英语
                return ["英语", "普通话", "粤语"]
        else:
            # 非东亚族裔，如果偏好是英语则直接用，否则只尝试英语
            return ["英语"] if preferred_lang == "英语" else ["英语"]
    
    # 没有偏好语言时，按原规则
    if ethnic == "东亚":
        return ["普通话", "粤语", "英语"] if random.choice([True, False]) else ["粤语", "普通话", "英语"]
    return ["英语"]


def get_candidates(
    voices: pd.DataFrame,
    used_voices: set[str],
    gender: str,
    char_age: str,
    target_age: str,
    target_lang: str,
) -> pd.DataFrame:
    """
    根据角色属性筛选音频，带回退逻辑
    期望 voices 的列为：
      - 性别
      - 年龄（儿童/青年/中年/老年）
      - 语言
      - VoiceCloneURL
    """
    candidates = voices[
        (voices["性别"] == gender)
        & (voices["年龄（儿童/青年/中年/老年）"] == target_age)
        & (voices["语言"] == target_lang)
        & (~voices["VoiceCloneURL"].isin(used_voices))
    ]

    if not candidates.empty:
        return candidates

    # --- 回退逻辑 ---
    if char_age == "中老年" and target_age == "中年":
        candidates = voices[
            (voices["性别"] == gender)
            & (voices["年龄（儿童/青年/中年/老年）"] == "老年")
            & (voices["语言"] == target_lang)
            & (~voices["VoiceCloneURL"].isin(used_voices))
        ]
    elif char_age == "中年":
        candidates = voices[
            (voices["性别"] == gender)
            & (voices["年龄（儿童/青年/中年/老年）"] == "青年")
            & (voices["语言"] == target_lang)
            & (~voices["VoiceCloneURL"].isin(used_voices))
        ]
    elif char_age == "青年":
        candidates = voices[
            (voices["性别"] == gender)
            & (voices["年龄（儿童/青年/中年/老年）"] == "中年")
            & (voices["语言"] == target_lang)
            & (~voices["VoiceCloneURL"].isin(used_voices))
        ]
    elif char_age == "老年" and target_age == "老年":
        # 相互回退：老年 → 中老年
        candidates = voices[
            (voices["性别"] == gender)
            & (voices["年龄（儿童/青年/中年/老年）"] == "中老年")
            & (voices["语言"] == target_lang)
            & (~voices["VoiceCloneURL"].isin(used_voices))
        ]

    return candidates


def main() -> None:
    project_root = Path(__file__).parent
    characters_path = project_root / "biao_zhu_core_digital_human_avatar_result.xlsx"
    voices_path = project_root / "可用数字人口播音频素材集.xlsx"

    # 读取角色与音频
    characters = pd.read_excel(characters_path)
    voices_raw = pd.read_excel(voices_path)

    # 将音频表标准化为 voice_face_match.py 所需字段
    # 输入列：gender, age, audio_language, audio_url
    # 目标列：性别, 年龄（儿童/青年/中年/老年）, 语言, VoiceCloneURL
    required_cols = {"gender", "age", "audio_language", "audio_url"}
    missing = [c for c in required_cols if c not in voices_raw.columns]
    if missing:
        raise ValueError(f"音频表缺少必要列: {missing}")

    voices = voices_raw.rename(
        columns={
            "gender": "性别",
            "age": "年龄（儿童/青年/中年/老年）",
            "audio_language": "语言",
            "audio_url": "VoiceCloneURL",
        }
    ).copy()

    # 年龄映射规则
    age_map: dict[str, str] = {
        "青少年": "青年",
        "青年": "青年",
        "中年": "中年",
        "中老年": "中年",  # 先尝试中年
        "老年": "老年",
    }

    # 初始化结果列
    characters = characters.copy()
    for col in [
        "matched_voice",
        "matched_voice_lang",
        "matched_voice_age",
        "matched_voice_gender",
        "target_lang",
    ]:
        if col not in characters.columns:
            characters[col] = ""

    # 诊断日志容器
    unmatched_logs: list[dict] = []

    # 分轮次迭代匹配：每轮仅处理 matched_voice 为空的记录；轮末写回原表
    round_index = 1
    total_new_matched = 0
    while True:
        if "matched_voice" not in characters.columns:
            characters["matched_voice"] = ""
            characters["matched_voice_lang"] = ""
            characters["matched_voice_age"] = ""
            characters["matched_voice_gender"] = ""
            characters["target_lang"] = ""

        unmatched_mask = characters["matched_voice"].fillna("") == ""
        if not unmatched_mask.any():
            break

        progress_this_round = 0
        # 本轮占用集合：仅限制"同一轮次"内不复用；上一轮已匹配的不计入占用，避免跨轮抢占
        used_voices_current_round: set[str] = set()
        print(f"开始匹配轮次 {round_index} ...")

        for idx, row in characters[unmatched_mask].iterrows():
            gender = row.get("gender", "")
            char_age = row.get("age", "")
            ethnic = row.get("ethnic", "")
            # 优先使用角色表中指定的 audio_language（精确匹配）
            preferred_lang = row.get("audio_language", "")

            target_age = age_map.get(char_age, "")
            lang_priority = get_lang_priority(ethnic, preferred_lang)

            voice_url, voice_lang, voice_age, voice_gender = "", "", "", ""

            for target_lang in lang_priority:
                candidates = get_candidates(
                    voices=voices,
                    used_voices=used_voices_current_round,
                    gender=gender,
                    char_age=char_age,
                    target_age=target_age,
                    target_lang=target_lang,
                )
                if not candidates.empty:
                    selected = candidates.sample(n=1).iloc[0]
                    voice_url = selected["VoiceCloneURL"]
                    voice_lang = selected["语言"]
                    voice_age = selected["年龄（儿童/青年/中年/老年）"]
                    voice_gender = selected["性别"]
                    used_voices_current_round.add(voice_url)
                    progress_this_round += 1
                    break

            characters.at[idx, "matched_voice"] = voice_url
            characters.at[idx, "matched_voice_lang"] = voice_lang
            characters.at[idx, "matched_voice_age"] = voice_age
            characters.at[idx, "matched_voice_gender"] = voice_gender
            characters.at[idx, "target_lang"] = voice_lang

            if not voice_url:
                # 诊断未匹配原因
                missing_fields: list[str] = []
                if not isinstance(gender, str) or not gender:
                    missing_fields.append("gender")
                if not isinstance(char_age, str) or not char_age:
                    missing_fields.append("age")
                if not isinstance(ethnic, str) or not ethnic:
                    missing_fields.append("ethnic")

                tried_langs = list(lang_priority)

                age_try_sequence: list[str] = []
                if target_age:
                    age_try_sequence.append(target_age)
                if char_age == "中老年":
                    age_try_sequence.append("老年")
                elif char_age == "中年":
                    age_try_sequence.append("青年")
                elif char_age == "青年":
                    age_try_sequence.append("中年")
                elif char_age == "老年" and target_age == "老年":
                    age_try_sequence.append("中老年")

                reasons: list[str] = []
                if missing_fields:
                    reasons.append(f"缺少字段: {','.join(missing_fields)}")

                for lang in tried_langs:
                    lang_pool = voices[voices["语言"] == lang]
                    if lang_pool.empty:
                        reasons.append(f"语言[{lang}]无可用音频")
                        continue

                    lang_gender_pool = lang_pool[lang_pool["性别"] == gender]
                    if lang_gender_pool.empty:
                        reasons.append(f"语言[{lang}]下无性别[{gender}]音频")
                        continue

                    for age_try in age_try_sequence:
                        pool_total = lang_gender_pool[
                            lang_gender_pool["年龄（儿童/青年/中年/老年）"] == age_try
                        ]
                        if pool_total.empty:
                            reasons.append(f"语言[{lang}]性别[{gender}]年龄[{age_try}]无资源")
                            continue

                        pool_unassigned = pool_total[
                            ~pool_total["VoiceCloneURL"].isin(used_voices_current_round)
                        ]
                        if pool_unassigned.empty:
                            reasons.append(f"语言[{lang}]性别[{gender}]年龄[{age_try}]均已被占用")
                        else:
                            reasons.append(f"存在可用资源但未命中，请检查逻辑")

                log_row = {
                    "row_index": idx,
                    "name": row.get("name", ""),
                    "gender": gender,
                    "age": char_age,
                    "ethnic": ethnic,
                    "target_age": target_age,
                    "lang_priority": "→".join(tried_langs),
                    "reason": " | ".join(reasons) if reasons else "无匹配但未定位原因",
                    "round": round_index,
                }
                unmatched_logs.append(log_row)
                print(
                    f"[未匹配] idx={idx}, name={log_row['name']}, gender={gender}, age={char_age}, ethnic={ethnic} | "
                    f"langs={log_row['lang_priority']} | {log_row['reason']}"
                )

        if progress_this_round > 0:
            total_new_matched += progress_this_round
            # 轮末回写：写回原始 Excel 以"固化"本轮结果
            characters.to_excel(characters_path, index=False)
            print(f"轮次 {round_index} 完成：新增匹配 {progress_this_round} 条，已写回 {characters_path.name}")
            round_index += 1
        else:
            print(f"轮次 {round_index} 无新增匹配，结束。")
            break

    # 标记音频使用情况
    voices_usage = voices.copy()
    # 以"最终 characters 中的匹配结果"来判断是否使用，避免跨轮统计偏差
    final_used_set: set[str] = set(
        characters.get("matched_voice", pd.Series([], dtype=str)).fillna("").astype(str).tolist()
    )
    final_used_set.discard("")
    voices_usage["used"] = voices_usage["VoiceCloneURL"].apply(
        lambda x: "已使用" if x in final_used_set else "未使用"
    )

    # 输出
    characters_out_csv = project_root / "characters_with_voices.csv"
    voices_out_csv = project_root / "voices_usage_status.csv"
    excel_out = project_root / "matched_audio_result.xlsx"

    characters.to_csv(characters_out_csv, index=False, encoding="utf-8-sig")
    voices_usage.to_csv(voices_out_csv, index=False, encoding="utf-8-sig")

    with pd.ExcelWriter(excel_out, engine="xlsxwriter") as writer:
        characters.to_excel(writer, sheet_name="characters", index=False)
        voices_usage.to_excel(writer, sheet_name="voices_usage", index=False)
        if unmatched_logs:
            pd.DataFrame(unmatched_logs).to_excel(writer, sheet_name="unmatched", index=False)

    print("匹配完成 ✅")
    print(f"轮次数：{round_index - 1}，本次新增匹配总计：{total_new_matched}")
    print(f"已保存：{characters_out_csv.name}，{voices_out_csv.name}，{excel_out.name}")
    print(f"共分配语音 {len(final_used_set)} 条，剩余 {len(voices) - len(final_used_set)} 条未使用。")
    if unmatched_logs:
        unmatched_csv = project_root / "unmatched_diagnostics.csv"
        pd.DataFrame(unmatched_logs).to_csv(unmatched_csv, index=False, encoding="utf-8-sig")
        print(f"未匹配诊断已保存：{unmatched_csv.name}（以及 Excel 的 unmatched 工作表）")


if __name__ == "__main__":
    main()
