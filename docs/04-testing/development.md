# 从源码构建和验证

在仓库根目录执行。开发构建写入 `.cache/build/`，SwiftPM 在 `apps/macos/.build/` 保存依赖。产物和本机模型不纳入版本控制。

## 原生程序

```bash
cmake -S . -B .cache/build/native -DCMAKE_BUILD_TYPE=Release
cmake --build .cache/build/native --parallel 4
ctest --test-dir .cache/build/native --output-on-failure
bash tests/integration/check_install_binary_name.sh .cache/build/native
bash tests/integration/check_install_script_content.sh
```

首次构建会获取第三方依赖。macOS 可按[桌面构建说明](../05-usage/macOS.md#构建)指定本机来源。Linux、Windows 与 macOS 的脚本见[构建工具](../../tools/build/)。

## macOS 应用

```bash
swift test --package-path apps/macos -c release
ASR_RUN_TESTS=1 bash tools/build/build-macos-app.sh .cache/build/macos-app
```

[文件版构建步骤](../05-usage/macOS.md#构建本机文件版)需要单独准备 Qwen 和对齐模型。请指定新交付目录。构建时记录了模型的绝对路径，移动应用后将无法完成核验。

## 评测与跨入口测试

评测使用独立的 Python 3.12 环境和[依赖清单](../../evaluation/requirements.txt)。MCP 测试另外需要对应 Python 环境中的 `mcp==1.26.0`。不需要为了运行单元测试下载额外模型。

```bash
python3 -B tests/integration/check_layout.py
python3 -B -m unittest discover -s tests/evaluation
python3 -B tests/integration/test_extract_paragraph.py
uv run --with mcp==1.26.0 python -B tests/integration/mcp_stdio_test.py
```

按[评测方案](04-benchmark.md)运行脚本前，从根目录执行 `export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"`。仅运行单个工具时也可使用 `python3 -m evaluation.benchmarks.evaluate --help`。用新的标签保存本次结果，旧实验中出现的路径与指纹只代表原运行环境。
