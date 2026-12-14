# Third-party notices

## Source distribution

The archive map decoder in `driver/archive.py` adapts [`create_map_response_decoder` from python-roborock 7.40.1](https://github.com/Python-roborock/python-roborock/blob/5c23f245b8492df0a6bf762696acbd0dd7f3077f/roborock/protocols/v1_protocol.py#L314-L375). The adaptation limits compressed data, decompressed data and buffered message fragments. It handles each archived map independently of the live map. The upstream code is licensed under the [Apache License, Version 2.0](licenses/Apache-2.0.txt). Keep this attribution, the license and the change notice with the adapted code.

The source distribution lists Python dependencies in `requirements.lock`. Installers obtain those packages separately. The table identifies the pinned releases and the licenses supplied with them. Each link opens the corresponding release on PyPI. The license for the project's own code does not replace third-party terms.

## Catalogs and references

The model and command identifiers in `ui/models.js` and `ui/catalog.js` come from python-roborock 7.40.1. OpenVacMap adds capability rules, command validation, interface labels and local grouping. The inventory generator lives in `tests/api_inventory.py`.

[BlankClean](https://github.com/tbhworld/BlankClean/tree/v1.5.2) inspired the calendar and monthly report. OpenVacMap draws its own maps and report. Roborock is a trademark of its respective owner. This independent project has no affiliation with or endorsement from Roborock.

## Python packages

“Runtime” means that code or data from the package was found in the macOS arm64 build of version 1.8.0. “Build” identifies tools used to assemble that build. The roles can change with the Python version, architecture or packaging options.

| Package | Version | Role | License |
|---|---|---|---|
| [aiohappyeyeballs](https://pypi.org/project/aiohappyeyeballs/2.7.1/) | 2.7.1 | Runtime | PSF-2.0 |
| [aiohttp](https://pypi.org/project/aiohttp/3.14.5/) | 3.14.5 | Runtime | Apache-2.0 and MIT for llhttp |
| [aiomqtt](https://pypi.org/project/aiomqtt/2.5.1/) | 2.5.1 | Runtime | BSD-3-Clause |
| [aiosignal](https://pypi.org/project/aiosignal/1.4.0/) | 1.4.0 | Runtime | Apache-2.0 |
| [altgraph](https://pypi.org/project/altgraph/0.17.5/) | 0.17.5 | Build | MIT |
| [attrs](https://pypi.org/project/attrs/26.1.0/) | 26.1.0 | Runtime | MIT |
| [certifi](https://pypi.org/project/certifi/2026.11.20/) | 2026.11.20 | Runtime | MPL-2.0 |
| [construct](https://pypi.org/project/construct/2.10.70/) | 2.10.70 | Runtime | MIT |
| [frozenlist](https://pypi.org/project/frozenlist/1.8.0/) | 1.8.0 | Runtime | Apache-2.0 |
| [idna](https://pypi.org/project/idna/3.22/) | 3.22 | Runtime | BSD-3-Clause |
| [macholib](https://pypi.org/project/macholib/1.16.4/) | 1.16.4 | Build | MIT |
| [multidict](https://pypi.org/project/multidict/7.2.1/) | 7.2.1 | Runtime | Apache-2.0 |
| [packaging](https://pypi.org/project/packaging/26.4/) | 26.4 | Build | Apache-2.0 or BSD-2-Clause |
| [paho-mqtt](https://pypi.org/project/paho-mqtt/2.2.0/) | 2.2.0 | Runtime | EPL-2.0 or EDL-1.0 (BSD-3-Clause) |
| [pillow](https://pypi.org/project/pillow/13.0.0/) | 13.0.0 | Runtime | MIT-CMU plus the bundled library licenses |
| [propcache](https://pypi.org/project/propcache/0.5.4/) | 0.5.4 | Runtime | Apache-2.0 with NOTICE |
| [protobuf](https://pypi.org/project/protobuf/7.37.0/) | 7.37.0 | Runtime | BSD-3-Clause |
| [pycryptodome](https://pypi.org/project/pycryptodome/4.8.0/) | 4.8.0 | Runtime | BSD-2-Clause, Unlicense and MIT¹ |
| [pycryptodomex](https://pypi.org/project/pycryptodomex/3.24.2/) | 3.24.2 | Runtime | BSD-2-Clause and public domain (Unlicense) |
| [pyinstaller-hooks-contrib](https://pypi.org/project/pyinstaller-hooks-contrib/2026.11/) | 2026.11 | Build | GPL-2.0-or-later for build hooks, Apache-2.0 for runtime hooks |
| [pyinstaller](https://pypi.org/project/pyinstaller/6.22.3/) | 6.22.3 | Build + loader | GPL-2.0-or-later with the bootloader exception, Apache-2.0 for runtime hooks |
| [pyrate-limiter](https://pypi.org/project/pyrate-limiter/4.6.0/) | 4.6.0 | Runtime | MIT |
| [python-roborock](https://pypi.org/project/python-roborock/7.40.1/) | 7.40.1 | Runtime | Apache-2.0 |
| [setuptools](https://pypi.org/project/setuptools/84.2.1/) | 84.2.1 | Build | MIT plus its vendored packages’ terms |
| [vacuum-map-parser-base](https://pypi.org/project/vacuum-map-parser-base/0.1.5/) | 0.1.5 | Runtime | Apache-2.0 |
| [vacuum-map-parser-roborock](https://pypi.org/project/vacuum-map-parser-roborock/0.1.5/) | 0.1.5 | Runtime | Apache-2.0 |
| [yarl](https://pypi.org/project/yarl/1.25.1/) | 1.25.1 | Runtime | Apache-2.0 with NOTICE |

¹ PyCryptodome declares these licenses for different parts of its distribution. The bundled mldsa-native and mlkem-native projects each provide a choice of Apache-2.0, ISC or MIT for their library code. Keep their notices if redistributing the native modules.

## Redistributing a built application

A compiled application carries additional material. `native/notices.py` collects license and notice files from the installed packages, CPython and native dependencies. Retain the resulting `THIRD-PARTY-NOTICES.txt` with the application and verify it against the actual files shipped. This document alone does not include every license required for a built application.

- Include all applicable copyright, permission and warranty notices, including the MIT notice for llhttp and the NOTICE files from propcache and yarl. Preserve notices in modified third-party code and identify changes to Apache-licensed files.
- Keep the [certifi source release](https://pypi.org/project/certifi/2026.11.20/#files) available to recipients under [MPL 2.0](https://www.mozilla.org/MPL/2.0/). The distribution includes its CA bundle in PEM form. If you change covered files, make the corresponding source of those files available under the same license. The separate application files retain their own license.
- Paho MQTT offers the Eclipse Distribution License 1.0 and the Eclipse Public License 2.0 as alternatives. The EDL option permits redistribution under BSD-style terms. Preserve the upstream copyright notices and disclaimer.
- The [PyInstaller license](https://github.com/pyinstaller/pyinstaller/blob/v6.22.3/COPYING.txt) permits distributing the compiled bootloader and related files in a combined executable under its bootloader exception. Modifying the loader or distributing it separately requires a fresh review. The runtime hooks use Apache-2.0.
- Retain the notices for the Python interpreter, any Homebrew startup code and all bundled native libraries. Pillow ships additional image codecs and font libraries. Check their licenses independently of Pillow's own MIT-CMU license.

### Acknowledgements for builds containing FreeType and libjpeg

This software is based in part on the work of the [FreeType Team](https://freetype.org/). The FreeType License applies to the FreeType component in this distribution.

This software is based in part on the work of the Independent JPEG Group.
