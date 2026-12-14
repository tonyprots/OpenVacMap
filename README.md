<div align="center">

**English** · [Русский](README.ru.md) · [简体中文](README.zh-CN.md)

<img src="docs/icon.png" width="84" height="84" alt="">

# OpenVacMap

**Control your Roborock from your Mac.**

Pick rooms, draw zones and follow the route in 2D or 3D.<br>Check the heatmap to see where the robot went this week.

[`v1.9.1`](https://github.com/tonyprots/OpenVacMap/releases/tag/v1.9.1) · [`macOS 26+`](#build-on-a-mac) · [`Apple silicon`](#build-on-a-mac) · [`MIT`](LICENSE)

**[Demo & source](#downloads)** · **[Install on Mac](#build-on-a-mac)** · **[Models](#compatibility)**

<a href="docs/map-en.png"><img src="docs/map-en.png" width="880" alt="A simulated S8 cleaning the kitchen and living room in a fictional home"></a>

<sub>Demo · Fictional floor plan and cleaning history</sub>

<sub><a href="#try-the-demo">Try the demo</a> · <a href="#connect-your-vacuum">Connect your vacuum</a> · <a href="#everyday-use">Everyday use</a> · <a href="#access-and-privacy">Access and privacy</a> · <a href="#inside-the-project">Inside the project</a></sub>

</div>

## Downloads

In **Releases → v1.9.1 → Assets**, choose the ZIP for what you want to do.

| File | What to open |
|---|---|
| [`openvacmap-1.9.1-demo.zip`](https://github.com/tonyprots/OpenVacMap/releases/download/v1.9.1/openvacmap-1.9.1-demo.zip) | Unzip the folder and open `index.html` in a desktop browser. No account or installation needed. |
| [`openvacmap-1.9.1-source.zip`](https://github.com/tonyprots/OpenVacMap/releases/download/v1.9.1/openvacmap-1.9.1-source.zip) | Unzip the folder and [build the Mac app](#build-on-a-mac) to connect your vacuum. This release ships source code. There is no prebuilt app or DMG. |
| [`sha256.txt`](https://github.com/tonyprots/OpenVacMap/releases/download/v1.9.1/sha256.txt) | Compare the hash of the ZIP with the matching line in this file. For example, run `shasum -a 256 openvacmap-1.9.1-source.zip` in the download folder. |

**Just browsing the repository?** Choose **Code → Download ZIP** for the current branch. Extract it and open `ui/index.html` locally. Keep the files together. The release checksums apply only to the two named ZIPs above.

## Try the demo

Choose **Open demo**. A simulated S8 is already cleaning a fictional home. Switch to 3D, pause the robot and open **History**. Select a day, open a cleaning run and choose **Heatmap** to see how recently the robot visited each area.

| **Calendar** | **Heatmap** | **Monthly report** |
|:---:|:---:|:---:|
| [![Daily cleaning area and runs in December](docs/history-en.png)](docs/history-en.png) | [![Last recorded pass in each part of the home](docs/heat-en.png)](docs/heat-en.png) | [![December totals and area by day](docs/report-en.png)](docs/report-en.png) |

The demo runs offline. It cannot sign in or send commands to a real robot. Zone editing and PNG export need a connected Mac app.

## Compatibility

Your vacuum needs to be paired with the **Roborock app**. Devices paired only with Xiaomi Home cannot connect. Check the [model catalog](ui/models.js) by model identifier. Similar names can refer to different protocols.

| Vacuum | What to expect |
|---|---|
| V1 models such as S7, S8, Q7 and Q7 Max | Home Wi-Fi control, maintenance and up to 60 history entries. Maps, rooms, zones and archived routes depend on device data and firmware. |
| Q7 TF+ (`sc05`, B01) | Cloud controls, locate and maintenance. No map, room selection or presets. |
| Q10 (`ss07`, B01) | Cloud controls, resume, progress and up to 10 history entries. No map, room selection or presets. |
| Other models | You may see basic controls, status only or an unsupported device message. |

The tests use simulated responses. A catalog entry alone cannot establish compatibility with your hardware, region or firmware.

## Build on a Mac

Use an **Apple silicon Mac running macOS 26 or later**. The first build needs internet access to download dependencies.

<details>
<summary><strong>First time using Terminal? Set up the tools</strong></summary>

1. Open Terminal with Spotlight. If you have no Apple developer tools, run `xcode-select --install` and finish the installer.
2. Run `xcrun --sdk macosx --show-sdk-version`. You need SDK 26 or newer and Swift. Update the Command Line Tools or Xcode if needed.
3. Install [Homebrew](https://brew.sh/) if needed. Follow its shell setup instructions, then run `brew install python@3.14`.

</details>

1. In Terminal, type `cd`, add a space, drag the extracted source folder into the window and press Return.
2. Review [setup.sh](setup.sh) and [build.sh](build.sh), then run this command in Terminal.

   ```sh
   bash ./setup.sh
   ```

3. When **Build complete** appears, copy the folder path printed earlier next to **Build directory**. In Finder press **⇧⌘G**, paste the path and press Return. Drag `OpenVacMap.app` to Applications and open it.

The script creates a fresh `.venv`, checks the [pinned package hashes](requirements.lock) and builds locally with an ad hoc signature. Apple has not notarized this build. Keep Gatekeeper enabled.

<details>
<summary><strong>If the build stops or you need to rebuild</strong></summary>

- **Wrong architecture** — use a native Terminal session on Apple silicon. Check that `uname -m` prints `arm64`.
- **Missing Python or libraries** — use the Homebrew version of Python 3.14. The build reads license files from its dependencies.
- **Existing `.venv`** — after a successful setup, rebuild with `bash ./build.sh`. If setup was interrupted, unpack the source into a fresh folder and start there.
- **Hash mismatch** — stop and check the archive and package source. Keep hash verification enabled.

</details>

## Connect your vacuum

1. Choose **Sign in with Roborock**, enter your account email and click **Get Code**. Enter the six-digit code in the Mac dialog. **Save sign-in on this Mac** is optional.
2. Click **Sign In**. If macOS prompts you, review what you’re allowing before using Touch ID or your Mac password. With a saved sign-in you can later choose **Sign in and control at home** or **View only**.
3. If the full device list contains just one vacuum and it’s supported, its controls open automatically. Otherwise choose a device. Compare battery and status with the Roborock app before starting a clean. Check the floor if a map is available.

Change the interface language on the sign-in screen or under **Access**. The app supports 12 languages.

## Everyday use

- **Which room is which?** When the robot is idle or charging, add furniture and floor finishes to a compatible map. These labels last for the session and stay on your Mac.
- **Crumbs under the table and sand by the door?** Choose **Zone** and draw up to four rectangles. Adjust their edges and save the group for this session. For recurring room combinations, save a preset with suction and mopping levels. Start the clean separately when you’re ready.
- **Time for a clean before you leave?** While the robot is idle or charging, select an area. If the history hasn’t loaded yet, choose **Estimate from history**. The estimate needs a floor grid and at least three suitable completed runs. It can update as the robot reports progress.
- **Did the robot reach the bedroom?** In **History**, open a route. The heatmap uses up to 12 compatible routes. Gray means there is no recorded pass in that sample. Other colors show how many days ago a run covered that spot. The map can’t measure cleanliness.
- **How much did it clean this month?** Load earlier runs, then open **Monthly report**. Only loaded runs count. Export a PNG with daily areas and totals. It omits the map and room names but still reveals activity dates.
- **Away from the map?** Enable **Mac notifications** in **Access** for errors and returns to the dock. A charging stop can happen mid-clean. Alerts depend on active status updates.
- **Replaced a brush?** Reset its counter in **Maintenance**. Do this only after servicing the part.

## Access and privacy

| Mode in Access | Where commands go |
|---|---|
| **View only** | Commands are disabled. |
| **Home Wi-Fi** | Supported V1 commands go directly to the vacuum. Losing Wi-Fi does not enable cloud commands. |
| **At home and away** | Also permits cloud commands for the current V1 session. |
| **Via Roborock** | Enables cloud control for the two B01 models above. |

Sign-in, maps and some status requests use Roborock servers even with **Home Wi-Fi**. Direct IP mode cannot fetch cloud maps. The app uses the unofficial [python-roborock](https://github.com/Python-roborock/python-roborock) library. Check the service terms for your account.

Maps, raw history and zone groups stay in memory. Preset names, local settings and fingerprints of rooms and routes can remain on the Mac. Secure Enclave protects the key for an optional saved sign-in. Locking the Mac, putting it to sleep or leaving the app idle for 15 minutes ends the session. Status updates can pause when a window is hidden or a dialog is open.

## Inside the project

[Swift app](native/) · [Python driver](driver/) · [Map and interface](ui/) · [Translations](locales/) · [Tests](tests/)

[Contributing](CONTRIBUTING.md) · [Security and private reporting](SECURITY.md) · [Release notes](RELEASES.md)

OpenVacMap is an independent project. Roborock does not develop, sponsor or endorse it. Original code is available under the [MIT License](LICENSE). The adapted Apache-2.0 map decoder and other dependencies retain their [own terms](THIRD_PARTY_NOTICES.md).
