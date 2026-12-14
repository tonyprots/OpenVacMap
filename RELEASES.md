# OpenVacMap 1.9.1

**Mac app from source · Offline browser demo · English, Русский, 简体中文**

| Asset | Contents |
|---|---|
| `openvacmap-1.9.1-demo.zip` | Offline demo with a simulated S8 and a fictional home |
| `openvacmap-1.9.1-source.zip` | Mac app source, local build scripts, translations, tests and documentation |
| `sha256.txt` | SHA-256 checksums for the two ZIP files above |

## English

**Try it first.** Extract the demo ZIP, open `index.html` in a desktop browser and choose **Open demo**. Follow the route in 3D, open the calendar and compare past runs on the heatmap. No account is needed.

**Connect a vacuum.** Use the source ZIP on an Apple silicon Mac with macOS 26+, Swift, the macOS 26 SDK or newer and Homebrew Python 3.14. Follow the setup steps in `README.md`, then run `bash ./setup.sh` from the extracted folder. The build is signed locally. There is no notarized binary in this release. Your vacuum must be paired with the Roborock app. Check the compatibility table before building.

**In 1.9.1** the desktop history view keeps the calendar visible while you scroll through runs. Clicking outside an in-app dialog dismisses it. The release includes a one-command build after prerequisites and a separate demo download.

## Русский

**Попробовать без аккаунта.** Распакуйте архив демо, откройте `index.html` в браузере на компьютере и выберите **Language → Русский**. Нажмите **Открыть демо**. Проследите за роботом на 3D-карте, откройте календарь и сравните маршруты на тепловой карте.

**Подключить пылесос.** Для сборки нужны Mac с чипом Apple, macOS 26 или новее, Swift, macOS SDK от версии 26 и Python 3.14 из Homebrew. Распакуйте исходники, подготовьте Mac по инструкции в `README.ru.md` и выполните `bash ./setup.sh` в папке проекта. Подпись локальная. Готовой сборки с нотариальной проверкой Apple в релизе нет. Пылесос должен быть добавлен в приложение Roborock. Перед сборкой проверьте таблицу совместимости.

**В версии 1.9.1** календарь в настольном окне остаётся на месте, пока вы листаете список уборок. Диалоги приложения закрываются щелчком по фону. После установки инструментов собрать приложение можно одной командой. Демо доступно отдельным архивом.

## 简体中文

**免登录体验。** 解压演示包，用电脑浏览器打开 `index.html`，选择 **Language → 简体中文**，再点击 **打开演示**。在 3D 地图上跟踪机器人，查看清扫日历，并通过热力图对比历史轨迹。

**连接机器人。** 需要配备 Apple 芯片的 Mac、macOS 26 或更高版本、Swift、26 或更高版本的 macOS SDK，以及通过 Homebrew 安装的 Python 3.14。解压源代码，按 `README.zh-CN.md` 准备好工具，然后在项目目录中运行 `bash ./setup.sh`。构建采用本地签名，本版不提供经过 Apple 公证的预编译应用。请先在 Roborock 应用中添加设备，并在构建前查看兼容机型表。

**1.9.1 版更新。** 在桌面窗口中滚动清扫记录时，日历保持可见。点击应用内对话框外的空白处即可关闭对话框。安装好所需工具后，只需一条命令即可构建应用。离线演示包可单独下载。
