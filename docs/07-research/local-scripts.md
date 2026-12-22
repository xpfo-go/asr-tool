# 单声道会议与 Qwen 独立实验

日常转写见[命令行指南](../05-usage/cli.md)。以下脚本用于对比模型和分窗。在仓库根目录运行，先准备共享模型及 Python 环境。录音文件名换成你的开发样本。MOSS 实验需要把 `MOSS_MODEL` 设为对应模型在共享缓存中的快照目录。

```bash
export PATH="$(tools/dev path):$PATH"
asr-tool models download transcription
view=$(asr-tool models path | python3 -c 'import json,sys; print(json.load(sys.stdin)["view"])')
source "$view/qwen/venv/bin/activate"
mkdir -p build/user-data
```

## 短会议联合识别

Apple Silicon 上可以单独试用 [MOSS-Transcribe-Diarize 0.9B](https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize/tree/10304d926740cf5a5cee05a268086e3265197910)。它同时识别正文、时间和匿名发言人，能保留部分插话，也可能多写或错归。仅建议用于五分钟以内的短会议。混说和视频请先用原有入口。[同录音对照及局限](../07-research/experiments/22-meetings.md#joint-mono-meeting-drafts-2026-12-20)

需要 FFmpeg 和 ffprobe。预先下载链接版本根目录中的 JSON、TXT、Jinja 和 safetensors 文件，约 1.83 GB，无需下载或执行模型仓库的 Python 代码。准备好后在项目根目录运行下列命令。

```bash
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$view/qwen/venv/bin/python" -E -s -B src/adapters/recognition/qwen/moss_meeting.py datasets/meeting.m4a \
  -m "$MOSS_MODEL" -o build/user-data/meeting-moss.json
```

只接受从零开始的一条单声道或立体声音轨。打开桌面“打开会议稿…”，选择生成的 JSON 和原录音即可核听。重叠标记表示段内有其他编号同时发言，时间为估计值。原始模型输出保存在 `raw_output`。模型生成达到上限、时间无效或输出文件已存在时会报错，已有稿件保持不变。这是独立脚本，未接入共享任务或实时听写。

## 重叠发言提示

已准备上述 OpenMOSS 模型时，可以让中文会议任务只复听有连续发言线索的重叠段。用新的运行目录配置，保留原有环境。以下命令只影响当前终端及由它启动的程序。

```bash
export ASR_QWEN_HOME="$PWD/build/cache/qwen-hints"
bash tools/setup/setup-qwen.sh --overlap-hints "$MOSS_MODEL" \
  "$view/qwen/venv" "$view/qwen/model" "$view/qwen/aligner"
asr-tool task run datasets/meeting.m4a --qwen-meeting -l zh --progress
asr-tool task result TASK_ID > build/user-data/meeting-review.json
```

用新版桌面打开生成的 JSON 和原录音。若同一位说话人的发言被插话打断，且局部复听也支持前后连成一句，回听界面会显示“重叠发言 · 可能为说话人 2”等提示。按住 Option 点击时间戳听上下文。候选编号可能出错，不能据此确认谁作了决定。原稿、正式编号、字幕和导出的纯文本保持不变。每处最多复听 12 秒，增加处理时间。取消设置 `ASR_QWEN_HOME` 可回到默认目录。[同录音对照](../07-research/experiments/24-final.md#speaker-hints-for-mono-interruptions-2026-12-20)

## 独立分窗与对齐

使用上面准备的 MLX 环境运行 Qwen 独立脚本。

```bash
python src/adapters/recognition/qwen/qwen_mlx.py datasets/recording.wav -m "$view/qwen/model" -f txt -o build/user-data/draft.txt
```

另可在同一入口试用本地 [1.7B 8-bit 模型](https://modelscope.cn/models/mlx-community/Qwen3-ASR-1.7B-8bit)。中英交替时建议先试 `--language Chinese`，并回听英文和专名。1.7B 在自动检测下曾将整段混说译成英文。语言提示不能保证逐字保留，纯英语录音不要照用中文提示。

```bash
python src/adapters/recognition/qwen/qwen_mlx.py datasets/recording.wav -m "$view/qwen/model" --language Chinese -f json -o build/user-data/mixed.json
```

八路同步麦克风的中文会议可参阅[八通道独立试稿](../04-testing/benchmark/02-meetings.md#八通道独立试稿)。这项实验仍有误插和漏识，保留实验入口，不接入默认转写。

英文长会请用桌面“英文为主原稿（不分说话人）…”或 `asr-tool task run recording.m4a --qwen -l auto`。中文提示可能把整段英文翻成中文。

如果怀疑中英文被互译，可以用本地 1.7B 单模型生成带对照的 JSON，再从桌面“打开会议稿…”打开。自动识别为英文且没有汉字的窗口会以中文提示重听，长时间纯英文会增加等待。两次结果存在明显语言分歧时，点击“核对原音”试听。候选本身也可能是翻译。单模型复核保留原始 `text`，对照文字单列在 `paragraphs[].language_alternative`，`checks` 记录复核区间、候选或失败原因。

```bash
python src/adapters/recognition/qwen/mixed_qwen.py datasets/recording.wav --primary "$view/qwen/model" -o build/user-data/compare.json
```

用 `asr-tool models download live-qwen` 准备第二个 8-bit 模型后，也可显式指定 `--backup` 沿用双模型复核。1.7B 自动识别后，仅当某个窗口缺少中文或拉丁字母时，才用 0.6B 重听这个窗口。小模型须同时给出至少 12 个汉字和 3 段拉丁字母才会替换。长时间只说一种语言时可能误换，部分翻译也可能漏检。JSON 的 `checks` 保留两份候选、时间范围及替换原因，`text` 是合并后的原稿。

```bash
python src/adapters/recognition/qwen/mixed_qwen.py datasets/recording.wav \
  --primary "$view/qwen/model" --backup "$view/qwen-live/model" -o build/user-data/reviewed.json
```

默认按 60 秒窗口离线识别。单模型入口加 `--window-seconds 20` 可使用较短窗口。若长窗经常出现 `retry`，可试用 `--max-tokens 640`。达到上限后会丢弃该次输出，缩短音频重试。语速很快或术语密集时可能改变断句和识别结果，默认上限不变。

`-f json` 默认包含原文和粗略的窗口范围。单模型入口可另加 `--align-model`，给已识别的中文字和英文词估算回听位置。使用本地 [Qwen3-ForcedAligner 0.6B 8-bit](https://modelscope.cn/models/mlx-community/Qwen3-ForcedAligner-0.6B-8bit) 独立目录，文件要求见[对齐复现步骤](../04-testing/benchmark/04-attribution.md#离线强制对齐与插话顺序)。

```bash
python src/adapters/recognition/qwen/qwen_mlx.py datasets/recording.wav -m "$view/qwen/model" --language Chinese \
  --align-model "$view/qwen/aligner" -o build/user-data/indexed.json
```

原文和识别窗口保持不变。`playback.windows` 按从 0 开始的 `window` 对应原窗口。`tokens` 中的 `start`、`end` 均为相对于原文件开头的秒数，分辨率 80 毫秒。两者可能相等，适合作为跳转提示，不能据此裁掉原音。`window_only` 表示该窗口只能按原范围回听，`empty` 表示没有可对齐的文字。对齐模型不可用时仍保存原稿，`playback.status` 为 `unavailable`。

独立脚本拒绝覆盖已有文件，仅接受已验证的 4-bit 或 8-bit 权重。共享文件任务使用 8-bit。需要说话人或实时输入时继续使用原生工具。[分场景对照](../04-testing/03-acceptance-records.md)
