# 数字人语音服务 · digital-human-voice

> 给景区数字人导游装上"耳朵"和"嘴"：听得懂游客说话，说得出自然的人声，还能一键换音色。

![python](https://img.shields.io/badge/Python-3.10-3776AB)
![fastapi](https://img.shields.io/badge/FastAPI-0.137-009688)
![asr](https://img.shields.io/badge/ASR-FunASR%20paraformer--zh-blueviolet)
![tts](https://img.shields.io/badge/TTS-火山引擎%20豆包-FF6A00)

---

## 项目简介

数字人导游如果只会打字，那它只是个聊天框。真正的"人"是需要开口的——这套服务负责数字人的**语音输入与输出**，是整个系统的听觉与发声器官：

```text
游客说话 ──▶ ASR 识别成文字 ──▶ 问答服务（RAG）──▶ 回答文本 ──▶ TTS 合成语音 ──▶ 小程序播放
             (本服务 /asr)                                    (本服务 /tts)
```

除了"能听能说"，它还管着数字人的**声音设定**：用哪副嗓子、语速多快、音调多高、开场白说什么、要不要带情绪——这些由前端配置页调用接口设置，服务端统一保存。

配套模块：`Digital-Human-Tour-Guide`（RAG 智能问答）、小程序端（数字人渲染与对话界面）。

---

## 核心能力

### 🎤 语音识别（ASR）

微信小程序录音得到的是 **webm/opus**，FunASR 只吃标准音频，中间必须转码：

| 步骤 | 实现 |
| --- | --- |
| 接收 | `POST /asr`，`multipart/form-data` 上传音频 |
| 转码 | ffmpeg 转 16 kHz、单声道 wav（FunASR 要求） |
| 识别 | FunASR `paraformer-zh`（`model_revision=v2.0.4`），本地推理，不联网、不计费 |
| 清洗 | 去掉识别结果中的空格，中文更自然 |
| 回收 | 临时文件用完即删，避免 `temp/` 堆积 |

模型在服务启动时加载一次（日志会打印加载耗时），常驻内存重复使用；加载失败不会让服务崩溃，而是把 `model` 置空、由 `/health` 暴露状态。

### 🔊 语音合成（TTS）

对接**火山引擎豆包语音合成 2.0**，走流式接口而非一次性返回：

| 环节 | 说明 |
| --- | --- |
| 接口 | `https://openspeech.bytedance.com/api/v3/tts/unidirectional` |
| 鉴权 | 请求头 `X-Api-Key`，资源 ID `seed-tts-2.0` |
| 流式 | `stream=True` 逐行读取，每行是一个 JSON 分片 |
| 解码 | 分片中 `data` 字段为 base64 音频片段，逐块解码拼接 |
| 结束 | 分片 `code == 20000000` 表示合成完毕 |
| 输出 | mp3 / 24000 Hz，整段 base64 后返回给调用方 |

之所以用流式读取：长回答一次性等合成完会有明显停顿，分块拼接既降低内存峰值，也便于后续改成"边合成边下发"。

### 🎭 音色库

五种女声，按角色气质命名，前端可直接展示中文名：

| key | 名称 | Speaker ID |
| --- | --- | --- |
| `xiaohe` | 甜美 | `zh_female_xiaohe_uranus_bigtts` |
| `vv` | 温柔 | `zh_female_vv_uranus_bigtts`（**默认**） |
| `tianmei` | 可爱 | `zh_female_tianmeixiaoyuan_uranus_bigtts` |
| `meilinvyou` | 御姐 | `zh_female_meilinvyou_uranus_bigtts` |
| `gufengshaoyu` | 少御 | `zh_female_gufengshaoyu_uranus_bigtts` |

配音气质与景区调性相关：灵山胜境、拈花湾这类禅意场景更适合「温柔」或「少御」，而非甜系童声。

### ⚙️ 数字人配置

`/digital-human/config` 一组接口，把"这个数字人怎么说话"变成可持久配置：

```json
{
  "voice": {
    "speaker_key": "vv",
    "speaker_name": "温柔",
    "speed": 1.0,
    "pitch": 1.0
  },
  "interaction": {
    "welcome_message": "您好！我是AI数字人导游，请问您想了解什么？",
    "emotion_enabled": true
  },
  "updated_at": "2026-06-25T18:45:00"
}
```

支持读取、保存、一键重置默认值。配置目前存在内存中，服务重启回到默认。

### 📊 可观测性

- `/health`：模型是否加载成功、API Key 是否配置、实时统计；
- `/stats`：ASR / TTS 调用次数与失败次数；
- 日志：控制台 DEBUG + 文件 `voice_service.log`（INFO 级），每次请求带 8 位 request_id，方便从日志里追踪单次调用。

---

## 技术栈

| 层面 | 选型 |
| --- | --- |
| Web 框架 | FastAPI + Uvicorn |
| 语音识别 | FunASR（paraformer-zh，本地 CPU 推理） |
| 语音合成 | 火山引擎豆包 TTS 2.0（`seed-tts-2.0`） |
| 音频转码 | ffmpeg（webm → 16k 单声道 wav） |
| 配置管理 | python-dotenv |
| 运行环境 | Python 3.10，端口 8000 |

---

## 目录结构

```text
digital-human-voice/
├── app.py               # 全部服务逻辑（接口、ASR、TTS、配置、统计）
├── requirements.txt     # 依赖清单
├── .env                 # 密钥配置（不应提交，见下方说明）
├── temp/                # 音频临时目录，运行期自动创建
└── voice_service.log    # 运行日志
```

---

## 快速开始

### 1. 环境要求

- Python 3.10
- ffmpeg（用于音频转码）
- 火山引擎语音合成服务的 API Key

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

依赖较重（含 FunASR、torch、modelscope），首次安装建议留足时间与磁盘。

### 3. 配置

在项目根目录创建 `.env`：

```ini
VOLC_API_KEY=你的火山引擎密钥
VOLC_SPEAKER=zh_female_tianmeixiaoyuan_uranus_bigtts
```

同时修改 `app.py` 中 `webm_to_wav()` 的 ffmpeg 路径——当前是本机绝对路径，部署到别的机器必须改：

```python
ffmpeg_path = r"E:\A5\ffmpeg-8.1.1-essentials_build\bin\ffmpeg.exe"
```

更稳妥的做法是改为 `shutil.which("ffmpeg")`，或在环境变量里配置。

### 4. 启动

```bash
python app.py
```

首次启动会自动下载 FunASR 模型（`paraformer-zh`），完成后访问 `http://localhost:8000/docs` 查看交互式接口文档。

---

## API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/asr` | 上传音频（webm/wav），返回识别文本 |
| POST | `/tts` | 文本合成语音，返回 base64 音频 |
| POST | `/tts/test` | 调试用合成接口，可传语速、音调 |
| GET | `/speakers` | 音色列表与默认音色 |
| GET | `/digital-human/config` | 读取数字人语音/互动配置 |
| POST | `/digital-human/config` | 保存配置 |
| POST | `/digital-human/config/reset` | 重置为默认配置 |
| GET | `/health` | 健康检查（模型、密钥、统计） |
| GET | `/stats` | 调用统计 |

### 调用示例

合成语音：

```bash
curl -X POST http://localhost:8000/tts \
  -H "Content-Type: application/json" \
  -d '{"text":"欢迎来到灵山胜境，我是您的AI导游小慧。","speaker_key":"vv"}'
```

响应：

```json
{
  "code": 200,
  "audio": "SUQzBAAAAAAAI1RTU0UAAAAP...",
  "speaker": "vv",
  "speaker_name": "温柔"
}
```

前端拿到 `audio` 后转成 `data:audio/mp3;base64,...` 即可播放；小程序端建议写入临时文件再用 `InnerAudioContext` 播放，避免长 base64 直接进内存。

语音识别：

```bash
curl -X POST http://localhost:8000/asr -F "file=@record.webm"
# → {"code":200,"text":"灵山大佛有多高"}
```

---

## 已知限制

- **`.env` 不应进入版本库**：`VOLC_API_KEY` 属于付费凭证，泄露即可被盗刷；
- `venv/`、`__pycache__/`、`.idea/` 曾被提交进仓库，建议通过 `.gitignore` 排除后从索引移除；
- ffmpeg 路径硬编码为 Windows 绝对路径，跨平台部署需改；
- `/tts/test` 的 `speed`、`pitch` 参数当前**未真正生效**——火山引擎该接口不支持语速/音调，代码中仅作占位，如需真实变速变调得在前端或后端做音频处理；
- 数字人配置存于内存，多实例部署不共享，重启丢失；
- CORS 为 `allow_origins=["*"]`，上线前应收紧到小程序业务域名；
- 合成结果整体 base64 返回，回答较长时响应体偏大，理想形态是流式下发音频。

---

## Roadmap

- [ ] TTS 音频流式下发（边合成边播放），首声延迟压到 1 秒内
- [ ] 语速/音调真实生效（SSML 或音频后处理）
- [ ] 音色配置持久化到数据库，支持按景区绑定默认音色
- [ ] ASR 支持流式识别与端点检测，替代"录完再传"
- [ ] 情绪联动：根据 RAG 返回的情绪标签切换语气与音色
- [ ] 打包 Docker 镜像，模型与依赖预置，一键部署
- [ ] 清理仓库：移除 `venv/`、`__pycache__/`、`.env`，补充 `.gitignore`

---

## 关联项目

| 仓库 | 职责 |
| --- | --- |
| `Digital-Human-Tour-Guide` | 多景区 RAG 智能问答（FastAPI + FAISS + DeepSeek） |
| `digital-human-voice`（本仓库） | 语音识别、语音合成、音色配置 |
| 小程序端 | 3D 数字人渲染、对话界面、录音与播放 |

三者构成中国软件杯 A5 赛题「景区数字人导游」的完整链路。

---

## License

仓库暂未声明开源协议，如需复用请先联系作者。
