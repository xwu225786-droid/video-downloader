# 视频下载器

在本地保存分享链接中的视频、图文素材，提取字幕，并按需生成 AI 总结。基于 [VoxPull](https://github.com/memorate/VoxPull) 定制开发。


## 桌面快捷启动（用户和 AI 安装助手）

完成下方对应系统的依赖初始化后，在项目根目录运行一次快捷方式创建工具：

| 系统 | 双击运行 | 创建结果 |
| --- | --- | --- |
| Windows | `Windows创建桌面快捷方式.bat` | 当前用户桌面的 `视频下载器.lnk`，支持系统重定向到 OneDrive 的桌面 |
| macOS | `创建桌面快捷方式.command` | `~/Applications/视频下载器.app` 和桌面的应用链接 |

以后双击桌面“视频下载器”图标即可启动服务并打开软件页面；服务已经运行时，会直接打开页面并复用原有进程。Mac 上已选择 Docker 运行方式的现有项目会继续使用原方式。启动失败会显示错误，日志位于 `.local-tools/state/desktop-launcher.log`。

这是源码安装的桌面启动器。运行依赖仍需先初始化；快捷方式绑定当前项目位置，移动项目后请按新路径重新初始化并创建快捷方式。重复运行创建工具可更新本项目生成的图标；同名的其他文件或应用会保留，并提示处理名称冲突。

### 可直接发给 WorkBuddy 等 AI 的操作说明

> 请按照本仓库 README 为当前系统完成依赖初始化，保留已有配置和下载内容，然后为当前用户创建“视频下载器”桌面快捷方式。在项目根目录执行下方对应命令，并验证图标启动后能打开软件页面、重复启动会复用原有服务。若项目移动过，请先更新运行环境路径，再重新创建图标。

Windows PowerShell：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\VoxPull\scripts\create-desktop-shortcut.ps1
```

macOS 终端：

```bash
bash ./创建桌面快捷方式.command
```

AI 也可以在已初始化的 Python 环境中调用统一入口；把 `<项目绝对路径>` 换成当前项目根目录，创建工具会识别系统：

```bash
python -m voxpull.desktop_shortcut --project-root "<项目绝对路径>"
```

## 功能

- 支持抖音、小红书、Bilibili 等分享链接；实际可用性取决于平台访问权限、作品状态与下载器支持情况。
- 支持单条和批量处理、历史任务、素材标签、搜索和本地视频预览。
- 视频下载完成即可先预览，字幕识别和可选的 AI 总结在后续阶段继续处理。
- 语音识别支持硅基流动及其他 OpenAI 兼容语音转文字接口。支持编辑、复制和 TXT；时间轴、SRT 取决于模型是否返回时间戳。
- 可配置兼容 OpenAI 接口的 AI 总结服务；首次生成和重新生成均提供确认。
- 提供飞书机器人接入模块，默认关闭，需自行配置应用凭证与权限。

## 当前发布范围

这是当前应用的**源码版本**，提供 macOS 原生初始化流程及 Windows 11 x64（Intel / AMD）原生安装、启动入口。Windows 自动验证见 [GitHub Actions](https://github.com/xwu225786-droid/video-downloader/actions/workflows/windows.yml)。尚未提供单文件安装包；Windows ARM、32 位系统不在当前适配范围内。

仓库不包含下载视频、登录 Cookie、接口密钥、历史任务、运行环境和模型权重。首次使用需要安装运行依赖，并在设置中配置云端语音模型。

## 快速开始：macOS 原生运行

先安装 [Homebrew](https://brew.sh/) 并确保网络可用。通过 GitHub 下载 ZIP 并解压，或者克隆本仓库，然后进入其中的 `VoxPull` 目录：

```bash
cd VoxPull
brew install uv
bash scripts/bootstrap.sh
uv run vox start
```

初始化脚本会准备 Python 依赖、Chromium，并提示安装 FFmpeg。

启动后查看终端提供的地址，默认网页入口为 <http://127.0.0.1:18765/>。

停止服务：

```bash
uv run vox stop
```

需要登录或平台验证时，请在应用提供的浏览器窗口完成。AI 总结需在页面设置中填写你自己的接口地址、模型和 API Key；提取字幕前，请在“设置 → AI 配置 → 语音模型”保存云端接口配置。

## 快速开始：Windows 11 x64

从 GitHub 点击 **Code → Download ZIP**，解压到自己的可写目录（不要放在压缩包内直接运行），不需要安装 GitHub 软件或 Docker。

1. 双击根目录 **`Windows安装.bat`**，首次联网安装 Python 3.14、项目依赖、Chromium和 FFmpeg。所有运行组件放在项目目录，不需要管理员权限。
2. 安装完成后双击 **`Windows启动.bat`**，网页自动打开；关闭启动终端后，服务继续在后台运行。
3. 退出应用时双击 **`Windows停止.bat`**。关闭网页不会停止后台服务。

安装、启动失败时，窗口会保留错误信息；服务日志位于 `.local-tools/state/server.log`。安装程序可重复运行，下载包和模型均校验 SHA-256。网络下载失败可检查 GitHub 访问后重试；更多配置见 [Windows 使用说明](docs/Windows使用说明.md)。

Windows 可通过应用的登录窗口保存登录态。现有的“同步系统 Chrome 登录态”功能仍仅支持 macOS；Windows 不使用该入口。原 `.command` 和 Docker 维护脚本属于 macOS 开发环境，Windows 使用上面的 `.bat` 入口。

## 云端语音识别

打开 **设置 → AI 配置 → 语音模型**，选择“硅基流动”，填写自己的 API Key 并保存。默认接口地址为 `https://api.siliconflow.cn/v1`，模型为 `FunAudioLLM/SenseVoiceSmall`，也可填写 `TeleAI/TeleSpeechASR`。模型是否可用以服务商当前支持与账户权限为准。

其他服务选择“其他兼容语音识别接口”，填写接口地址、模型名称和 Key。当前支持通过 Bearer Key 鉴权、以 multipart `file` 和 `model` 调用 `/audio/transcriptions` 并返回 JSON `text` 的接口；专有协议和 WebSocket 接口不在此兼容范围。

语音模型与 LLM 处理模型在同一个设置窗口中直接配置、分别保存，无需额外打开弹窗。语音模型支持自动获取模型、手动输入、显示/隐藏 Key，以及“测试连接”。测试使用内置短语音验证实际转写接口，可能产生少量费用；测试不会保存配置。只有点击测试按钮才会发起转写测试。LLM 处理模型也支持独立测试连接，使用一条简短测试请求，不发送视频文案；同样不修改已保存配置。两组按钮均为上方白色“测试连接”、下方并排“清除配置”和“保存”。

保存后，初次视频处理与卡片“提取字幕”都会使用所选服务。音频按最多 5 分钟分段上传，长音频按原顺序合并结果；失败时提示错误，不会静默改用其他服务。FFmpeg 在本机提取音频，转写由云端服务完成。

云端识别会把音频发送到所配置的服务，并可能产生费用。Key 仅保存在本机的 `VoxPull/data/auth/transcription.json`，不会返回给页面或写入源码；清除后，重新保存接口配置即可继续提取字幕。

硅基流动返回纯文本；没有真实时间戳时，只提供 TXT 和后续 AI 总结，不生成虚构的逐句时间轴或空 SRT。接口规范见 [硅基流动官方文档](https://docs.siliconflow.cn/docs/api/audio-transcriptions-post)。

旧版离线转写流程见 [本地语音识别方案归档](docs/本地语音识别方案归档.md)。

## 使用流程

1. 粘贴分享链接，选择是否保留视频、提取字幕以及自动总结。
2. 点击开始处理，在任务卡片查看下载和后续处理状态。
3. 展开卡片后，可播放视频，在“字幕 / AI总结”之间切换。
4. 没有字幕时，默认折叠内容区；点击“字幕”后显示提取入口。
5. 没有总结时，在总结页生成；生成前会要求确认。

## Docker 与原开发环境入口

仓库保留 `Dockerfile`、`compose.yaml` 和 `scripts/` 中的维护工具，详见 [Docker 部署说明](docs/Docker部署.md)。

`启动应用.command` 和桌面图标共用启动入口；其他 Docker 维护脚本用于原开发环境。首次在新电脑使用时，先完成上面的原生初始化流程，再创建桌面快捷方式。

## 目录结构

```text
VoxPull/              主应用源码、测试、原生初始化脚本及依赖锁定文件
scripts/              原开发环境启动与维护工具
docker/               容器配置与依赖说明
docs/                 使用说明
captcha-recognizer/   第三方可选组件源码与许可，不含模型及本地测试数据
```

## 测试

在 `VoxPull` 目录中准备开发依赖后：

```bash
uv sync --extra dev
uv run pytest tests/unit/test_summarizer.py tests/unit/test_summary_service.py tests/integration/test_progressive_results.py tests/integration/test_card_transcript.py
```

部分浏览器、系统工具或原机器相关测试需要额外环境；本仓库没有打包开发机的运行环境和真实测试素材。

## 隐私与数据

下载素材、浏览器登录态和配置默认保存在本机。启用云端语音识别时，音频会发送至你配置的识别接口；手动或自动生成总结时，相关文案会发送至你配置的 AI 接口；启用飞书机器人后，结果可能回传至飞书。

请仅处理你有权访问和保存的内容。

## 上游项目与许可


## 联系方式

邮箱：[2365120775@qq.com](mailto:2365120775@qq.com)

## 免责声明

本项目仅供个人使用、学习与交流。请遵守相关法律法规及平台规则，尊重他人的知识产权和隐私，不得用于违法违规用途。

本项目保留上游 MIT 许可及版权声明：

- [VoxPull](https://github.com/memorate/VoxPull)：应用基础，见 [LICENSE](LICENSE) 与 [VoxPull/LICENSE](VoxPull/LICENSE)。
- [captcha-recognizer](https://github.com/chenwei-zhao/captcha-recognizer)：可选第三方组件，见 [其许可文件](captcha-recognizer/LICENSE)。
- FFmpeg、Chromium 等运行依赖按各自许可证分发，本仓库不捆绑这些运行时和模型权重。
