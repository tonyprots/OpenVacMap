<div align="center">

[English](README.md) · [Русский](README.ru.md) · **简体中文**

<img src="docs/icon.png" width="84" height="84" alt="">

# OpenVacMap

**在 Mac 上控制你的 Roborock 扫地机器人。**

选择房间或区域，在 2D 或 3D 地图上跟踪清扫轨迹。<br>打开热力图，查看机器人这周去过哪些地方。

[`v1.9.1`](https://github.com/tonyprots/OpenVacMap/releases/tag/v1.9.1) · [`macOS 26+`](#在-mac-上安装) · [`Apple silicon`](#在-mac-上安装) · [`MIT`](LICENSE)

**[演示和源代码](#下载)** · **[在 Mac 上安装](#在-mac-上安装)** · **[兼容机型](#兼容机型)**

<a href="docs/map-zh-Hans.png"><img src="docs/map-zh-Hans.png" width="880" alt="模拟的 S8 在厨房和客厅清扫，3D 地图上显示了行进路线"></a>

<sub>演示 · 户型和清扫记录均为虚构</sub>

<sub><a href="#离线演示">离线演示</a> · <a href="#连接机器人">连接机器人</a> · <a href="#日常使用">日常使用</a> · <a href="#访问权限与隐私">访问权限与隐私</a> · <a href="#项目结构">项目结构</a></sub>

</div>

## 下载

在 GitHub 上打开 **Releases → v1.9.1 → Assets**，按需选择文件。

| 文件 | 使用方法 |
|---|---|
| [`openvacmap-1.9.1-demo.zip`](https://github.com/tonyprots/OpenVacMap/releases/download/v1.9.1/openvacmap-1.9.1-demo.zip) | 解压后，用电脑浏览器打开 `index.html`。无需安装或登录。 |
| [`openvacmap-1.9.1-source.zip`](https://github.com/tonyprots/OpenVacMap/releases/download/v1.9.1/openvacmap-1.9.1-source.zip) | 解压后[在 Mac 上构建应用](#在-mac-上安装)，即可连接自己的扫地机器人。本版提供源代码，未提供预编译的应用或 DMG 安装包。 |
| [`sha256.txt`](https://github.com/tonyprots/OpenVacMap/releases/download/v1.9.1/sha256.txt) | 将压缩包的校验值与文件中对应的一行进行比对。例如，在下载目录中运行 `shasum -a 256 openvacmap-1.9.1-source.zip`。 |

**想体验仓库中的当前版本？** 点击 **Code → Download ZIP**，解压后打开 `ui/index.html`。请保留原有的目录结构。发布页上的校验值仅适用于表中的两个压缩包。

## 离线演示

在启动页的 **Language** 菜单中选择 **简体中文**。点击 **打开演示**，就能看到一台模拟的 S8 正在虚拟住宅中清扫。切换到 3D 视图，暂停清扫，然后打开 **历史记录**。在日历中选择一天，打开一条清扫记录，再点 **热力图**，看看机器人最近一次经过各个区域是多久以前。

| **清扫日历** | **热力图** | **月度报告** |
|:---:|:---:|:---:|
| [![12 月的每日清扫面积和清扫记录](docs/history-zh-Hans.png)](docs/history-zh-Hans.png) | [![各区域上一次有机器人经过的时间](docs/heat-zh-Hans.png)](docs/heat-zh-Hans.png) | [![12 月清扫汇总和每日清扫面积](docs/report-zh-Hans.png)](docs/report-zh-Hans.png) |

演示无需联网，无法登录账号或向真实设备发送指令。划定清扫区域和导出 PNG 报告需要在 Mac 应用中连接机器人。

## 兼容机型

请先在 **Roborock（石头）应用** 中添加机器人。如果设备只绑定了米家（Xiaomi Home），OpenVacMap 将无法连接。名称相近的机型可能使用不同的协议，请按型号标识符查询[机型目录](ui/models.js)。

| 机型 | 支持的功能 |
|---|---|
| 使用 V1 协议的机型，如 S7、S8、Q7 和 Q7 Max | 家庭 Wi-Fi 控制、维护信息和最多 60 条清扫记录。地图、选房清扫、区域清扫和历史轨迹取决于固件及设备提供的数据。 |
| Q7 TF+（`sc05`，B01） | 云端控制、查找机器人和维护信息。不支持地图、选房清扫和预设。 |
| Q10（`ss07`，B01） | 云端控制、继续清扫、查看进度和最多 10 条清扫记录。不支持地图、选房清扫和预设。 |
| 其他机型 | 可能支持基本控制，或仅能查看状态。部分设备暂时无法连接。 |

测试使用模拟的设备响应。即使机型已列入目录，实际可用的功能仍会因硬件、地区和固件版本而异。

## 在 Mac 上安装

需要 **配备 Apple 芯片且运行 macOS 26 或更高版本的 Mac**。首次构建需要联网下载依赖项。

<details>
<summary><strong>第一次用终端？先准备好构建工具</strong></summary>

1. 用聚焦搜索打开“终端”。如果还没有安装 Apple 开发者工具，请运行 `xcode-select --install` 并按提示完成安装。
2. 运行 `xcrun --sdk macosx --show-sdk-version`。构建需要 Swift 和 26 或更高版本的 macOS SDK。必要时请更新 Command Line Tools 或 Xcode。
3. 如果尚未安装 [Homebrew](https://brew.sh/)，请先安装并按提示配置 shell，然后运行 `brew install python@3.14`。

</details>

1. 在终端中输入 `cd`，再输入一个空格。把解压后的源代码文件夹拖进终端窗口，按回车键。
2. 查看 [setup.sh](setup.sh) 和 [build.sh](build.sh) 的内容，然后运行以下命令。

   ```sh
   bash ./setup.sh
   ```

3. 看到 **Build complete** 后，向上找到 **Build directory**，复制其后的文件夹路径。在访达中按 **⇧⌘G**，粘贴路径并按回车键。把 `OpenVacMap.app` 拖到“应用程序”文件夹中并打开。

脚本会创建独立的 `.venv` 环境，核对[依赖包的哈希值](requirements.lock)，并在本机构建应用。应用采用本地临时签名，未经 Apple 公证。请保持 Gatekeeper 开启。

<details>
<summary><strong>构建中断或需要重新构建时怎么办？</strong></summary>

- **架构不符。** 请在配备 Apple 芯片的 Mac 上使用原生终端，关闭终端的 Rosetta 运行选项。`uname -m` 应输出 `arm64`。
- **缺少 Python 或库文件。** 请使用通过 Homebrew 安装的 Python 3.14。构建时需要读取依赖项的许可证文件。
- **已有 `.venv`。** 如果上一次构建成功，运行 `bash ./build.sh` 即可重新构建。如果安装中断，请将源代码解压到新文件夹后重试。
- **哈希值不符。** 请先停止安装，检查压缩包和依赖包的来源。不要关闭校验。

</details>

## 连接机器人

1. 如果界面为英文，请先在 **Language** 菜单中选择 **简体中文**。选择 **通过 Roborock 登录**，输入账号邮箱并点击 **获取验证码**。在 Mac 的系统对话框中输入邮件里的六位验证码。可按需勾选 **在此 Mac 上保存登录信息**。
2. 点击 **登录**。如果 macOS 提示使用触控 ID 或 Mac 密码，请先确认授权内容。保存登录信息后，下次可选择 **登录并在家中控制** 或 **仅查看**。
3. 如果设备列表已完整加载，账号中只有一台扫地机器人，且应用支持该机型，就会直接打开控制面板。否则，请选择设备。开始清扫前，先对照 Roborock 应用确认电量和状态。如有地图，请同时确认楼层。

界面支持 12 种语言，可在登录页或 **访问权限** 中切换。

## 日常使用

- **想在地图上区分各个房间？** 机器人空闲或充电时，可以在兼容的地图上摆放家具、选择地面材质。标注仅在本次会话中有效，不会发送给机器人。
- **餐桌下有碎屑，门口有沙子？** 在地图中选择 **区域**，最多可画四个矩形并调整边界。区域组合在本次会话中有效。常用的房间组合、吸力和水量可以存为预设。选好预设后，需另行启动清扫。
- **出门前来得及扫完吗？** 机器人空闲或充电时，选好清扫范围。如果尚未加载历史记录，请点 **根据历史记录估算时间**。估算需要地图网格数据和至少三条符合条件的清扫完成记录。机器人上报进度后，预计时间会随之更新。
- **机器人去过卧室吗？** 在 **历史记录** 中打开清扫轨迹。热力图最多参考 12 条兼容轨迹。灰色表示这些记录中没有机器人经过该处的轨迹。其他颜色表示距上次经过大约有多久，不能反映地面的洁净程度。
- **这个月扫了多少？** 先加载较早的记录，再打开 **月度报告**。统计只涵盖已加载的记录。导出的 PNG 包含清扫日期、每日面积和汇总数据，不含地图或房间名称。
- **不想一直盯着地图？** 在 **访问权限** 中打开 **Mac 通知**，接收故障和返回基站的提醒。机器人可能会在清扫途中回充。只有持续更新状态时才能收到提醒。
- **换了刷子？** 保养完成后再到 **维护** 中重置相应的计数器。

## 访问权限与隐私

| 控制模式 | 指令如何发送 |
|---|---|
| **仅查看** | 禁止发送控制指令。 |
| **家庭 Wi-Fi** | 直接向兼容的 V1 机器人发送指令。Wi-Fi 断开时不会自动切换到云端。 |
| **在家和外出时** | 允许在本次会话中通过云端控制 V1 机器人。 |
| **通过 Roborock** | 为上表中的两款 B01 机型开启云端控制。 |

即使选择 **家庭 Wi-Fi**，登录、获取地图和部分状态查询仍需访问 Roborock 服务器。通过 IP 地址直连时无法获取云端地图。应用使用非官方的 [python-roborock](https://github.com/Python-roborock/python-roborock) 库。请查阅适用于您账号的服务条款。

地图、原始清扫记录和区域组合保存在内存中。预设名称、本地设置及房间和轨迹的数字指纹可能保留在 Mac 上。如果选择保存登录信息，其加密密钥由安全隔区（Secure Enclave）保护。锁屏、Mac 进入睡眠或应用闲置 15 分钟后，会话会结束。隐藏窗口或打开对话框时，状态更新可能暂停。

## 项目结构

[Swift 应用](native/) · [Python 驱动](driver/) · [地图和界面](ui/) · [翻译](locales/) · [测试](tests/)

[参与贡献](CONTRIBUTING.md) · [私下报告安全问题](SECURITY.md) · [版本说明](RELEASES.md)

OpenVacMap 是独立项目，由社区开发，与 Roborock 无隶属关系，未获其赞助或背书。项目原创代码采用 [MIT 许可证](LICENSE)。根据 Apache-2.0 许可改编的地图解码器及其他第三方组件各自遵循[相应的许可条款](THIRD_PARTY_NOTICES.md)。
