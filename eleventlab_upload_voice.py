# example.py
import os
from io import BytesIO

from dotenv import load_dotenv
from elevenlabs.client import ElevenLabs


load_dotenv()


def main() -> None:
    """
    使用 ElevenLabs Instant Voice Clone API 上传本地语音素材并创建克隆声音。
    需要在 .env 中配置 ELEVENLABS_API_KEY=<your_api_key_here>
    """
    api_key = "sk_f4fa9d181e7f74f64814e9017ef87309e52c58993bb30fd5"
    if not api_key:
        raise RuntimeError("环境变量 ELEVENLABS_API_KEY 未设置，请在 .env 中配置后重试")

    elevenlabs = ElevenLabs(api_key=api_key)

    with open("粤语.mp3", "rb") as f:
        audio_bytes = f.read()

    voice = elevenlabs.voices.ivc.create(
        name="粤语女青年",
        # 可以传入多个 BytesIO，提高克隆质量
        files=[BytesIO(audio_bytes)],
    )

    print("voice_id:zcXdWQqqOwEgtMFMMrwt", voice.voice_id)

# 英语男青年：zcXdWQqqOwEgtMFMMrwt
# 普通话男青年：TSfSALoK8WyevUg4ux5i
# 普通话女青年：jNuB4A6gdQZfbxJvhfpG
if __name__ == "__main__":
    main()
