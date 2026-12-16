# ASR 听写（macOS）

原生菜单栏应用，当前本机构建需要 macOS 15 或更新版本，优先在 Apple Silicon 上使用。语音识别在本机完成，文字纠错可选。当前为本机试用版本，尚未纳入 release 安装脚本。

## 使用

打开 `ASR Dictation.app`，首次自动请求麦克风权限并打开所需的系统授权页面。系统授权完成后即可直接使用右 Option，设置中的授权入口会自动收起。
每次打开或再次点击应用都会显示控制窗口，并展示本地识别的准备状态。授权辅助功能后快捷键自动生效。

关闭设置窗口后，Dock 图标随之隐藏，应用继续在后台运行，默认在屏幕顶部菜单栏常驻声波图标。设置中的“在菜单栏中显示”可以立即显示或隐藏这个图标，重启后保留选择。显示图标时会将它放回菜单栏右侧的可见区域，兼容本机 Hidden Bar 的分隔布局。隐藏图标后仍可使用右 Option 听写，重新打开应用即可恢复控制窗口和显示选项。所有设置自动保存。完全退出请使用菜单中的“退出”或设置窗口打开时的 `Command-Q`。

菜单栏图标和 Dock 图标都隐藏时，快捷键监听与本地引擎仍在后台待命；关闭窗口不会停止服务或开始录音。后台快捷键需要辅助功能权限，听写需要麦克风权限；缺少权限时设置窗口会明确提示，不会只显示“已就绪”。权限更改后自动刷新监听。

- **按住右 Option 说话，松开结束**：松开即停止采音，自动完成末尾转写和纠错，无需点击结束。短按不会进入持续录音，普通 Option 组合键保留。
- 有可写输入框时，直接在输入框实时写入并修正本次听写的文字，不显示文字悬浮窗；采音时仅显示一个不抢焦点的小麦克风图标，松开按键后消失。兼容把焦点报告给外层容器的输入框。手动删除、编辑、移动光标或切换应用后，结束本次自动输入并取消待处理的纠错，保留你的修改，不弹窗、不回填、不自动复制；再次按住右 Option 即可开始新的听写。
- 没有可写输入框时，在小悬浮窗显示文字；结束后自动复制最终结果。
- 菜单栏的“转写录音…”处理音视频文件，在原录音旁保存 `.asr.json` 会议稿和 `.asr.txt` 纯文本，重名时自动另存。点击时间戳回听，点“显示稿件”在 Finder 中找到 JSON。重启应用后可从菜单栏点“打开会议稿…”，选择该 JSON。原录音换了位置时，点“选择原录音…”重新关联。

悬浮窗采用紧凑的语音输入样式：无文字时为横向小浮条，文字出现后按内容展开，长文滚动显示；支持系统浅色和深色。窗口不抢占输入焦点。

## 文字纠错

在设置中选择文字纠错方式，下一次转写生效。

- **关闭（默认）**。交付本地识别原稿。
- **本机 · Ollama**。启动 Ollama 并用 `ollama pull gemma3:4b` 准备模型，再点「测试纠错」。应用通过 `127.0.0.1:11434` 使用已有模型。首次载入可能超出听写的纠错请求时限，这时保留原稿。
- **联网 · Codex**。沿用 `$CODEX_HOME` 或 `~/.codex` 中的服务配置与 API Key，默认模型为 `gpt-5.6-luna`。设置会显示接收文字的服务地址。从此前试用构建升级后，可重新选择联网模式。

- **实时听写**：本地 ASR 先出字，每句或短段结束后结合本次听写的前文纠错。服务失败或等待超时，保留本地文字。
- **会议文件**：先完成整个本地转录，再按约 4,500 字一批轻度校对，修正明显错误、口水词和标点。不总结或改写会议，不修改说话人、时间和段落归属。改动过大、数字或否定词改变的候选保留原文。

纠错只读取本次转写文字、有限的听写上下文和术语。Codex API Key 只在内存中使用。纠错不可用时保留本地原稿。命令行转写全程在本机运行。

## 构建

需要 Xcode 命令行工具、Swift 5.9 或更新版本、CMake、Git 和 FFmpeg。首次构建会获取项目依赖及固定版本的 TOMLDecoder；本地签名适用于本机测试，未做 Developer ID 公证。
构建脚本会生成绿色声波应用图标，优先使用钥匙串中已有的 Apple Development 证书，后续构建保持相同的签名身份；没有开发证书时使用本机临时签名。可用 `ASR_CODESIGN_IDENTITY` 指定构建签名身份。从早期临时签名更新后，系统可能仍把辅助功能授权绑定在旧版指纹上，即使开关显示开启也会拒绝按键；需要在系统辅助功能列表中移除旧条目并添加当前安装的应用。正常更新沿用开发者签名身份。

在仓库根目录执行：

```bash
bash scripts/build-macos-app.sh
open "build-macos-app/ASR Dictation.app"
```

应用启动时自动准备本地模型，并复用 `~/.cache/whisper` 中已有的模型；缺少模型时自动下载，设置窗口显示准备状态。下载需要网络，正常本地识别不需要。可将构建出的应用放入个人 `Applications` 目录。

## 验证

```bash
swift test --package-path macos
cmake --build build-macos-app --parallel 4
ctest --test-dir build-macos-app --output-on-failure
```

以下开发入口不打开麦克风，不修改剪贴板；回放内容可能按已启用的 Codex 配置进行网络文字纠错，仅使用公开或合成测试资料：

```bash
"build-macos-app/ASR Dictation.app/Contents/MacOS/ASRDictation" --check-service
"build-macos-app/ASR Dictation.app/Contents/MacOS/ASRDictation" --replay /path/public.wav --replay-output /tmp/asr-replay.txt
"build-macos-app/ASR Dictation.app/Contents/MacOS/ASRDictation" --file-replay /path/public.wav
"build-macos-app/ASR Dictation.app/Contents/MacOS/ASRDictation" --ui-preview /tmp/asr-ui --preview-appearance light
```

快捷键诊断入口 `--check-shortcut /tmp/asr-shortcut.json` 单独监听 10 秒，仅记录右 Option 的按下、松开及开始／结束动作次数和授权状态，不启动识别引擎、麦克风或联网纠错。用于验证应用隐藏时的真实全局按键链路。快捷键使用事件本身的左右 Option 标记，避免快速按下／松开排队后读取全局键盘状态造成漏触发；普通 Option 组合键仍保留。

输入框回放可附加 `--replay-target-pid PID`，仅连接该进程当前聚焦的可写输入框。回放诊断包含输入框连接状态、脱离原因及悬浮窗是否出现，用于验证直接写入和原位纠错，不记录输入框原有文档。

附加 `--replay-shortcut` 后不自动开始，而是等待真实全局右 Option；音频按实际时长回放，松开即可中断，始终不打开麦克风。可关闭设置窗口并实际点击目标输入框，再验证后台按住、连续更新和松开结束。与 `--replay-output` 合用时，完成后输出诊断并退出；省略输出参数可在同一进程连续验证多次听写。诊断包含实际写入次数、快捷键开始／结束次数、进程 ID，以及手动编辑时的 `input_interrupted=1`。正常听写也会将不含文本的最近一次诊断保存在应用偏好的 `lastInteractionDiagnostics` 中。

`macos/Tests/Fixtures/GroupedInputFixture.swift` 复现焦点停留在输入框外层容器的应用。用 `swiftc` 编译后，传入状态 JSON 的保存路径启动；该 JSON 提供进程 PID 和合成文本状态。以此 PID 回放公开音频，应保留原有前后缀，`input_attached`、`input_updated`、`microphone_indicator_shown` 为 1，`panel_shown`、`panel_visible`、`microphone_indicator_visible` 为 0。

`macos/Tests/Fixtures/WebInputFixture.swift` 提供 WebKit 网页输入框，编译和回放方式相同，用于覆盖异步选区和网页编辑器的原位纠错。附加 `--empty` 从空白段落开始，覆盖首字写入后占位换行消失的情况；附加 `--paragraph` 验证已有段落的选区替换。三种情况都应保持 `input_attached=1`、`input_updated=1`、`panel_shown=0`。

输入框写入依赖应用提供可校验的 macOS Accessibility 文本范围。网页编辑器先等待选区确认，再定向发送带标记的文字输入事件；程序不会把自己的写入当作用户手动编辑，结束前会等待最后一次修正写入。空白网页段落的占位换行按空内容校验，已有文档中的换行保留。Codex 空框暴露的提示文字需要同时由 `placeholder` 子树确认，才能按空内容处理；不能仅依据提示标签判断，避免将用户输入的同名文字当作占位内容。网页输入框中各句以空格连接，不发送回车或 Tab 按键，避免触发消息发送或焦点跳转。原有文档不会整篇重写。成功写入输入框时不自动修改剪贴板；悬浮听写结束后自动复制。未提供可写范围的编辑器、密码框或无权限的应用自动使用悬浮窗，不发送盲目删除按键。

已用安装并签名的应用，在实际鼠标聚焦的 Codex 聊天输入框完成全局按键与实时音频回放验证：空框、含 emoji 的已有草稿、选区替换、19 秒连续更新与联网纠错、同一后台进程连续听写，均保持直接写入且不出现文字悬浮窗、不修改剪贴板。补测了采音期间删除、松开后纠错等待期间删除、全部完成后删除，以及删除后再次听写；均不弹窗、不回填，后续听写正常。原生容器焦点、WebKit 空段落与已有段落、隐藏菜单栏后的本地听写、光标移动及应用切换时的静默取消、无输入框悬浮路径也已回放验证。自动化覆盖快捷键、自身输入事件、过期响应、网络失败和会议段落校验；这些结果不代表麦克风实录或所有第三方编辑器均已验证。

TOML 解析使用 [TOMLDecoder 0.4.5](https://github.com/dduan/TOMLDecoder)，MIT 许可证随应用打包。其余引擎许可见仓库 `docs/THIRD_PARTY_NOTICES.txt`。
