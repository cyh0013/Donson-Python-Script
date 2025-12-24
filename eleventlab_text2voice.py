from dotenv import load_dotenv
from elevenlabs.client import ElevenLabs
from elevenlabs.play import play
import os

load_dotenv()

elevenlabs = ElevenLabs(
  api_key="sk_f4fa9d181e7f74f64814e9017ef87309e52c58993bb30fd5",
)

audio = elevenlabs.text_to_speech.convert(
    text="""你好，我係hight數字人，好高興開源認識大家，我希望可以幫你創作更多短視頻內容，歡迎大家一齊溝通交流
""",
    voice_id="kkVBFjLTlaakSsheut1Q",
    model_id="eleven_multilingual_v2",
    output_format="mp3_44100_128",
)

play(audio)

