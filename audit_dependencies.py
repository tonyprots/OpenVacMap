"""Check public wheel hashes against PyPI without reading personal data."""
import concurrent.futures
import json
from pathlib import Path
import urllib.request
import re


def audit(item):
    name, digest = item.split(" --hash=sha256:")
    package, version = name.split("==")
    if not all(re.fullmatch(r"[a-zA-Z0-9._-]+", part) for part in (package, version)):
        raise ValueError(name)
    with urllib.request.urlopen(f"https://pypi.org/pypi/{package}/{version}/json", timeout=15) as response:
        metadata = json.load(response)
    released = [obj for obj in metadata['urls'] if obj["digests"]["sha256"] == digest
                and not obj["yanked"] and obj["packagetype"] == "bdist_wheel"]
    alerts = [v["id"] for v in metadata["vulnerabilities"] if not v.get("withdrawn")]
    return {"package":name, "hash":bool(released), "alerts":alerts}


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        result = list(pool.map(audit, Path("requirements.lock").read_text().splitlines()))
    Path("drafts/audit.json").write_text(json.dumps(result, indent=2))
    flagged = [r for r in result if not r["hash"] or r["alerts"]]
    print(len(result), "packages checked. Review these entries", flagged)
    raise SystemExit(bool(flagged))
