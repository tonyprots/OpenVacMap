"""Verify Swift strings and build InfoPlist.strings translations offline."""

import argparse
import json
from pathlib import Path
import plistlib
import re

PROJECT = Path(__file__).resolve().parents[1]
LANGUAGES = ("ru", "en", "zh-Hans", "es", "fr", "de", "pt-BR", "hi", "ar", "ja", "id", "bn")
PLIST_KEYS = ("CFBundleName", "CFBundleDisplayName", "NSLocalNetworkUsageDescription")
RUSSIAN = re.compile(r"[А-Яа-яЁё]")


def swift_keys():
    swift = (PROJECT / "native/OpenVacMap.swift").read_text(encoding="utf-8")
    keys = set(re.findall(r'\btr\("([^"]+)"', swift))
    for name in ("fanModes", "waterModes", "serviceParts"):
        dictionary = re.search(rf"private let {name} = \[(.*?)\]", swift, re.DOTALL)
        keys.update(re.findall(r': "([^"]+)"', dictionary[1]))
    return {key.replace(r"\n", "\n") for key in keys}


def translations(path, expected):
    def unique(pairs):
        table = dict(pairs)
        if len(pairs) != len(table):
            raise ValueError(f"Duplicate keys in {path}")
        return table

    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if set(data) != expected:
        raise ValueError(f"Mismatched keys in {path} {sorted(set(data) ^ expected)}")
    for source, translated in data.items():
        if not isinstance(translated, str) or not translated.strip() or RUSSIAN.search(translated):
            raise ValueError(f"Missing translation in {path} for {source!r}")
        if sorted(re.findall(r"\{\d+\}", source)) != sorted(re.findall(r"\{\d+\}", translated)):
            raise ValueError(f"Changed arguments in {path} for {source!r}")
        if "{" in re.sub(r"\{\d+\}", "", translated) or "}" in re.sub(r"\{\d+\}", "", translated):
            raise ValueError(f"Extra braces in {path} for {source!r}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resources", type=Path, help="Собрать InfoPlist.strings в Contents/Resources")
    args = parser.parse_args()
    plist = plistlib.loads((PROJECT / "native/Info.plist").read_bytes())
    expected = swift_keys() | {plist[key] for key in PLIST_KEYS}
    if plist.get("CFBundleDevelopmentRegion") != "en":
        raise ValueError("Expected macOS to fall back to English for unsupported languages")
    root = args.resources or PROJECT
    locales = {"ru": {text: text for text in expected}}
    for language in LANGUAGES[1:]:
        path = root / "locales" / language / "native.json"
        if language != "en" and not path.exists():
            continue
        locales[language] = translations(path, expected)
    if args.resources:
        for language, table in locales.items():
            dest = args.resources / f"{language}.lproj" / "InfoPlist.strings"
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = {key: table[plist[key]] for key in PLIST_KEYS}
            dest.write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_BINARY))
            if plistlib.loads(dest.read_bytes()) != data:
                raise ValueError(f"Failed to verify {dest}")
    print(f"Verified {len(expected)} native strings per language across {len(locales)} languages.")


if __name__ == "__main__":
    main()
