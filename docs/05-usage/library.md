# 历史、查稿和批量转写

[CLI](cli.md) · [Agent](agents.md) · [English](start.md#saved-tasks-and-batches)

## 一份录音，多种输出

从 3.6.0 起，单个文件加 `--save` 就能留在本机任务库。默认只生成文件。需要几种格式就列几种，只识别一次。

```bash
asr-tool meeting.m4a -l auto --save --formats txt,srt,vtt,json
asr-tool talk.mp4 -l en --scene subtitles --no-history
asr-tool interview.wav --scene interview --save
```

`subtitles` 默认生成 SRT，跳过说话人分析。`interview` 用 Whisper 区分发言人。`meeting` 在 Apple Silicon 上使用 Qwen 会议模式，其他平台用 Whisper 区分发言人。核听结果需要 JSON。私密模式的临时任务在命令正常结束时删除，原录音和导出的文件保留。

## 查一句原话

```bash
asr-tool history
asr-tool search "Friday" --task last --json
asr-tool export last --srt > review.srt
asr-tool export last --txt --vtt --output-dir exports
asr-tool replay last --paragraph 0 -o quote.wav
asr-tool replay last --at 12:30
```

`last` 表示最近一次成功的任务。也可以粘贴完整 ID 或至少六位的唯一前缀。查稿和导出无需加载模型，可在原录音移走后使用。单格式导出默认写到标准输出，重定向前请确认文件名没有被使用。

搜索支持跨相邻段落匹配，返回任务、段落、起止毫秒和原话。回听时核对原录音指纹，可用秒数、分秒或时分秒定位，默认播放十秒。加 `-o` 可导出 WAV。Linux 播放使用 ffplay。

## 批量和持续处理

```bash
asr-tool batch meeting.m4a interview.mp3 --formats txt,srt
asr-tool batch 'recordings/*.mp4' --scene subtitles
asr-tool batch recordings --recursive --resume
asr-tool batch inbox --watch --interval 5
```

批量任务默认保存历史。同一录音路径、内容指纹、引擎、语言和任务设置匹配时复用已完成的稿件，补导缺少的格式。要用新模型重新识别，指定 `--force` 和新的 `--output-dir`。`--resume` 会重试失败或中断的匹配任务。用 `--no-history` 可关闭保存和复用。

每个任务库同一时间运行一项识别，单个文件失败后继续处理其他文件。默认在原录音旁输出，已有文件不会被覆盖。监听模式等文件连续两次轮询大小和修改时间都相同再处理。按 Ctrl-C 退出。对于复制时间长的录音，先写到监听目录外，完成后再移入。
