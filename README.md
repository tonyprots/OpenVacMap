**English** · [Русский](README.ru.md) · [简体中文](README.zh-CN.md)

# OpenVacMap

A Mac app for Roborock robot vacuums. Pick rooms or draw zones, see how long a clean might take, and check where the robot actually went.

Independent community project. Roborock does not develop, sponsor or endorse OpenVacMap. You need a vacuum paired with the **Roborock app** to connect. Devices paired only with Xiaomi Home are outside the scope of this project.

![OpenVacMap showing a simulated robot cleaning a furnished floor plan](docs/map-en.png)

*The demo uses a fictional home and robot. You can try it without an account.*

## Try the demo

Open [ui/index.html](ui/index.html) locally in a browser and choose **Open demo**. Pause the simulated robot, switch between 2D and 3D, or open **History**. The browser demo cannot sign in or send commands to a real device.

[Calendar](docs/history-en.png) · [Heatmap](docs/heat-en.png) · [Monthly report](docs/report-en.png)

## Build on a Mac

You need Apple silicon, macOS 26 or newer, the macOS 26 SDK with Swift, and Homebrew Python 3.14. The dependency hashes target this platform. Run these commands from the repository root.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip --isolated install --require-hashes --only-binary=:all: -r requirements.lock
./build.sh
```

The script prints the path to `drafts/build-…/OpenVacMap.app`. Open that app in Finder. The build uses a local ad hoc signature and has no Apple notarization. Review the source before building and keep Gatekeeper enabled.

## Connect a vacuum

1. Choose **Sign in with Roborock**. Enter your email address and one-time code in the native Mac dialogs. Saving your sign-in is optional.
2. The app skips device selection when the full device list contains exactly one vacuum and the app supports it. Otherwise choose a device. Compare the battery and status with the official app before sending a command.
3. Check **Access**. Choose **View only** to disable commands. For V1 models, **Home Wi-Fi** sends supported commands directly to the vacuum. **At home and away** also allows cloud commands for this session. For B01 Q7 and Q10 models, choose **Via Roborock** to enable cloud control. Sign-in, map downloads and some status requests still use Roborock servers.
4. To change the language, use the selector on the sign-in screen or under **Access**. The interface supports 12 languages.

## What you can do

| Task | Where to start |
|---|---|
| Clean under the table and by the door | Choose **Zone** on the map. Draw up to four rectangles, adjust each one and save the group for this session. The app checks the plan again before sending the command. |
| Estimate the duration | Use **Estimate from history**. The app needs a floor grid and at least three suitable completed runs. It can update the estimate from reported progress during cleaning. |
| Review coverage | Select a run in **History**. The heatmap compares up to 12 compatible routes. Gray means there is no recorded pass in this sample. A route cannot establish how clean the floor is. |
| See monthly totals | Load older records as needed. Export a PNG with daily areas and monthly totals. It excludes maps, room names and account details. Only loaded runs count. |
| Set preferences | Use presets, schedules and maintenance counters when supported. Reset a counter only after servicing the part. |
| Receive alerts | Turn on **Mac notifications** in **Access**. Alerts cover new errors and returns to the dock while status updates are active. A charging stop can occur mid-clean. |

## Compatibility

| Family | Available features |
|---|---|
| Known V1 devices, including S7 and S8 | Home Wi-Fi control, history, maintenance and device-specific settings. Room selection, zones and archived routes depend on the map data and firmware. Up to 60 history entries in pages of ten. |
| B01 Q7 (`sc05`) and Q10 (`ss07`) | Cloud control, with different capabilities per model. Q7 supports maintenance data and Q10 supports up to ten history entries. No map or room selection in these integrations. |
| Other models | Identification and controls depend on verified capabilities. Some devices remain view-only or unavailable. |

The tests use simulated responses. A model identifier in the catalog does not guarantee operation on every physical device, firmware version or region. Direct IP mode cannot retrieve cloud maps. The project relies on the unofficial [python-roborock](https://github.com/Python-roborock/python-roborock) library. Check the service terms that apply to your account.

## Privacy and security

The app keeps maps, raw history and zone groups in memory. A saved sign-in is encrypted using a key protected by this Mac’s Secure Enclave. Local settings can include preset names, room and route fingerprints, and notification preferences. Locking the Mac, sleeping or leaving the app idle for 15 minutes ends the session. A hidden window or an open dialog can delay status updates. There is no background monitoring after sign-out.

[Security and privacy](SECURITY.md) · [Build, tests and contributions](CONTRIBUTING.md)

## License

Original project code is available under the [MIT License](LICENSE). Third-party work, including the adapted Apache-2.0 map decoder, retains its own terms. See [Third-party notices](THIRD_PARTY_NOTICES.md). Product names identify compatible devices and services.
