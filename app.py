from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from funasr import AutoModel
from dotenv import load_dotenv
import uvicorn
import requests
import os
import uuid
import subprocess
import base64
import json

# ==========================================
# 环境变量 - 完全从 .env 读取
# ==========================================
load_dotenv(".env")

VOLC_API_KEY = os.getenv("VOLC_API_KEY")
VOLC_SPEAKER = os.getenv("VOLC_SPEAKER")

# 检查环境变量
if not VOLC_API_KEY:
    print("❌ 错误: VOLC_API_KEY 未在 .env 中设置")
    exit(1)
if not VOLC_SPEAKER:
    print("❌ 错误: VOLC_SPEAKER 未在 .env 中设置")
    exit(1)

print(f"✅ API Key: {VOLC_API_KEY[:10]}...")
print(f"✅ Speaker: {VOLC_SPEAKER}")

# ==========================================
# FastAPI
# ==========================================
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# ... 其余代码保持不变 ...

# ==========================================
# FunASR
# ==========================================
model = AutoModel(
    model="paraformer-zh",
    model_revision="v2.0.4",
    disable_update=True
)

# ==========================================
# 临时目录
# ==========================================
TEMP_DIR = "temp"
os.makedirs(TEMP_DIR, exist_ok=True)


# ==========================================
# 数据结构
# ==========================================
class TTSRequest(BaseModel):
    text: str


# ==========================================
# webm转wav
# ==========================================
def webm_to_wav(input_path, output_path):
    ffmpeg_path = r"E:\A5\ffmpeg-8.1.1-essentials_build\bin\ffmpeg.exe"
    cmd = [
        ffmpeg_path,
        "-y",
        "-i",
        input_path,
        "-ar",
        "16000",
        "-ac",
        "1",
        output_path
    ]
    subprocess.run(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )


# ==========================================
# ASR
# ==========================================
@app.post("/asr")
async def asr(file: UploadFile = File(...)):
    file_id = str(uuid.uuid4())
    webm_path = os.path.join(TEMP_DIR, f"{file_id}.webm")
    wav_path = os.path.join(TEMP_DIR, f"{file_id}.wav")

    with open(webm_path, "wb") as f:
        f.write(await file.read())

    webm_to_wav(webm_path, wav_path)

    result = model.generate(input=wav_path)
    text = result[0]["text"] if result else ""
    text = text.replace(" ", "")

    try:
        os.remove(webm_path)
        os.remove(wav_path)
    except:
        pass

    return {"code": 200, "text": text}


# ==========================================
# TTS - 基于官方示例
# ==========================================
@app.post("/tts")
async def tts(data: TTSRequest):
    text = data.text.strip()
    if not text:
        return {"code": 400, "message": "empty"}

    try:
        url = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"

        headers = {
            "X-Api-Key": VOLC_API_KEY,
            "X-Api-Resource-Id": "seed-tts-2.0",  # 使用标准资源ID
            "Content-Type": "application/json",
            "Connection": "keep-alive",
            "X-Control-Require-Usage-Tokens-Return": "*"  # 官方示例中有这个
        }

        # additions 参数（可选）
        additions = {
            "disable_markdown_filter": False,
            "disable_emoji_filter": False,
            "enable_latex_tn": True
        }

        payload = {
            "req_params": {
                "text": text,
                "speaker": VOLC_SPEAKER,  # zh_female_vv_uranus_bigtts
                "additions": json.dumps(additions),
                "audio_params": {
                    "format": "mp3",
                    "sample_rate": 24000,
                    "enable_subtitle": False
                }
            }
        }

        print(f"[TTS] Text: {text[:30]}...")
        print(f"[TTS] Speaker: {VOLC_SPEAKER}")

        # 使用 Session 保持连接
        session = requests.Session()
        response = None

        try:
            response = session.post(url, headers=headers, json=payload, stream=True, timeout=60)

            print(f"[TTS] Status: {response.status_code}")

            if response.status_code != 200:
                error_text = response.text
                print(f"[TTS] HTTP Error: {error_text}")
                return {"code": 500, "message": f"HTTP {response.status_code}: {error_text}"}

            audio_data = bytearray()

            for chunk in response.iter_lines(decode_unicode=True):
                if not chunk:
                    continue

                try:
                    resp_data = json.loads(chunk)
                    print(f"[TTS] Response: {resp_data}")

                    code = resp_data.get("code", 0)

                    # code == 0 表示有音频数据
                    if code == 0 and "data" in resp_data and resp_data["data"]:
                        chunk_audio = base64.b64decode(resp_data["data"])
                        audio_data.extend(chunk_audio)

                    # code == 20000000 表示合成完成
                    elif code == 20000000:
                        print("[TTS] Synthesis completed")
                        break

                    # code > 0 表示错误
                    elif code > 0:
                        print(f"[TTS] API Error: {resp_data}")
                        return {"code": 500, "message": resp_data}

                except json.JSONDecodeError as e:
                    print(f"[TTS] JSON decode error: {e}")
                    continue

            if not audio_data:
                return {"code": 500, "message": "No audio data received"}

            audio_base64 = base64.b64encode(audio_data).decode()
            print(f"[TTS] Success! Audio size: {len(audio_data)} bytes")
            return {"code": 200, "audio": audio_base64}

        finally:
            if response:
                response.close()
            session.close()

    except Exception as e:
        print(f"[TTS] Exception: {e}")
        return {"code": 500, "message": str(e)}


# ==========================================
# 启动
# ==========================================
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)