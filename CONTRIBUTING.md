# Contributing to OpenVacMap

Use English for code comments, pull requests and the primary README. Keep [Русский](README.ru.md) and [简体中文](README.zh-CN.md) in sync with [English](README.md). Use only synthetic fixtures in tests and screenshots. See [SECURITY.md](SECURITY.md) before reporting a problem.

## Local setup

Follow the [build instructions](README.md#build-on-a-mac) for the pinned Python environment. Run commands from the repository root. Building uses the local SDK and installed Python packages. The main app is in `native/OpenVacMap.swift`, device communication is in `driver/` and the bundled interface is in `ui/`.

## Checks without a device

```sh
mkdir -p drafts
.venv/bin/python -B -m unittest discover -s tests
node --test tests/*.cjs
.venv/bin/python -I -B tests/api_inventory.py --check
.venv/bin/python -I -B tests/native_locale.py
.venv/bin/python -I -B tests/locales.py --check
swiftc -warnings-as-errors -target arm64-apple-macosx26.0 native/LoginVault.swift tests/login-vault.swift -o drafts/vault-test
drafts/vault-test
```

Use a recent Node.js release with the built-in test runner. The Swift test uses a temporary test vault. After building, set `APP` to the full path printed by `./build.sh` and run the following in a graphical Mac session.

```sh
"$APP/Contents/MacOS/OpenVacMap" --self-check
swiftc -target arm64-apple-macosx26.0 tests/zone-webkit.swift -o drafts/zone-test
drafts/zone-test "$APP/Contents/Resources/ui/index.html"
```

The self-check expects a status request without authentication to fail. The WebKit test uses a simulated map. Neither test needs your Roborock account. If the screen is asleep and WebKit stops scheduling frames, append `--offscreen` to the last command. That mode simulates frame timing and page visibility while WebKit still calculates the actual geometry.

## Browser tests

Install Playwright in a separate environment so its dependencies stay out of the app. Browser installation requires network access. The tests use simulated devices.

```sh
python3.14 -m venv .venv-browser
.venv-browser/bin/python -m pip install playwright
.venv-browser/bin/python -m playwright install webkit chromium
mkdir -p drafts
for suite in preview flows interactive commands families languages journal history_dialogs alerts zones; do
  .venv-browser/bin/python -I -B "tests/$suite.py" webkit chromium || exit 1
done
```

## Changes

Git records a name and email address for both the author and the committer. Check them with `git var GIT_AUTHOR_IDENT` and `git var GIT_COMMITTER_IDENT`. To keep your personal email private, use your GitHub-provided `noreply` address.

Review the staged file list with `git diff --cached --stat` and text changes with `git diff --cached`. Inspect images and their metadata separately. Git continues to track previously committed files even if their names match `.gitignore`.

- Keep device capabilities tied to the protocol, reported features and current state. Test an unsupported device, a stale response and a session change. Do not silently retry commands through another transport.
- The localization tables use Russian source strings as lookup keys. The public app starts in English. Edit the language files under `locales/` and regenerate `ui/strings.js` with `.venv/bin/python -I -B tests/locales.py`. Keep format parameters and error codes intact.
- Regenerate `ui/models.js` and `ui/catalog.js` with `.venv/bin/python -I -B tests/api_inventory.py`. Review the generated diff and the inventory in `drafts/`. A command in the library does not automatically belong in the interface.
- Submit only material you can license under the [MIT License](LICENSE). Keep third-party terms and attribution intact. Describe your test coverage, including which results were simulated.
