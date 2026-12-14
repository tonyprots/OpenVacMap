"""Validate and package dictionaries. Russian source strings serve as stable keys."""
import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ("en", "zh-Hans", "es", "fr", "de", "pt-BR", "hi", "ar", "ja", "id", "bn")
TABLES = ("driver", "app", "native")


def load(code, name):
    def unique(pairs):
        obj = dict(pairs)
        if len(pairs) != len(obj):
            raise ValueError(f"{code}/{name} — duplicate key")
        return obj
    return json.loads((ROOT / "locales" / code / (name + ".json")).read_text(), object_pairs_hook=unique)


def compile_data(partial):
    base = {name: load("en", name) for name in TABLES}
    russian = re.compile("[А-Яа-яЁё]")
    # Forms and some short titles come from the signed catalog.
    command_catalog = json.loads((ROOT / "ui/catalog.js").read_text().split(" = ", 1)[1])
    keys = set(base["driver"]) | set(base["app"])
    for spec in command_catalog.values():
        labels = re.findall(r'"([^"]*[А-Яа-яЁё][^"]*)"', json.dumps(spec, ensure_ascii=False))
        labels.append(spec["title"].removesuffix(" · изменить"))
        missing = {s for s in labels if russian.search(s) and s not in keys}
        if missing:
            raise ValueError(("Missing form translation", missing))
    for file in (ROOT / "ui").glob("*.js"):
        if file.name == "strings.js":
            continue
        required = {m[1] for m in re.finditer(r"""\bloc\(\s*['"]([^'"\n]+)['"]\s*\)""", file.read_text())}
        missing = {s for s in required if russian.search(s) and s not in keys}
        if missing:
            raise ValueError((file.name, "Missing translation", missing))
    strings, commands = {}, {}
    for code in LANGUAGES:
        target, overrides = {}, {}
        for name in TABLES:
            entries = load(code, name)
            source = base[name]
            if entries.keys() != source.keys() and not partial:
                raise ValueError((code, name, "Mismatched keys", list(entries.keys() ^ source.keys())[:5]))
            for k, english in source.items():
                v = entries.get(k, english)
                tokens = lambda s: sorted(re.findall(r"\{\d+\}", s))
                if not isinstance(v, str) or not v.strip() or tokens(v) != tokens(k) or any(c in v for c in "<>\0"):
                    if not partial:
                        raise ValueError((code, name, "Corrupt string", k[:50], v[:90]))
                    v = english
                if not partial and (russian.search(v) or '"' in v or v.count("\n") != k.count("\n")
                        or re.findall(r"RR-[A-Z0-9-]+", k) != re.findall(r"RR-[A-Z0-9-]+", v)):
                    raise ValueError((code, name, "Check punctuation and codes in the translation", k, v))
                if name != "native":
                    if name == "app" and k in target and target[k] != v:
                        overrides[k] = target[k]
                    target[k] = v
        strings[code] = target
        commands[code] = overrides
    def dump(data):
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"const translations = {dump(strings)}\nconst commandTranslations = {dump(commands)}\n"


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("--check", action="store_true")
    options.add_argument("--preview", action="store_true")
    args = options.parse_args()
    result = compile_data(args.preview and not args.check)
    path = ROOT / "ui/strings.js"
    if args.check:
        if result != path.read_text():
            raise ValueError("Run tests/locales.py to update the dictionaries")
    else:
        path.write_text(result)
    print("Languages", len(LANGUAGES)+1, "Strings per language", sum(len(load("en", n)) for n in TABLES))
