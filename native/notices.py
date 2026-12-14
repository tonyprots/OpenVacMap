"""Print third-party notices for a local build of OpenVacMap."""

from importlib.metadata import distribution
from pathlib import Path
import sys
import sysconfig


def package_notices():
    for line in Path("requirements.lock").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, version = line.split()[0].split("==", 1)
        package = distribution(name)
        if package.version != version:
            raise ValueError(f"Install {name} {version} in the local environment")

        # Subdirectories include llhttp, Eclipse licenses and setuptools components.
        # Skip Python modules that happen to have the same names.
        texts = {}
        for file in sorted(package.files or []):
            if ".dist-info/" not in str(file):
                continue
            if "licenses" in file.parts or file.name.upper().startswith(
                ("LICENSE", "NOTICE", "COPYING", "COPYRIGHT", "LICENCE")
            ):
                texts[str(file)] = file.locate().read_text(encoding="utf-8")
        if not texts:
            raise ValueError(f"No notices found in the installed {name} package")
        yield f"{name} {version}", texts


def python_notices():
    library = Path(sysconfig.get_path("stdlib"))
    yield f"CPython {sys.version.split()[0]}", {
        "LICENSE.txt": (library / "LICENSE.txt").read_text(encoding="utf-8")
    }
    # Native dependencies of _ssl, _decimal, _lzma, _zstd and _sqlite3
    # in the Homebrew build of Python for Apple Silicon.
    opt = next((p for p in Path(sys.base_prefix).parents if p.name == "opt"), None)
    if opt is None or not (opt / "openssl@3").is_dir():
        raise ValueError("This build requires Homebrew Python and its libraries")
    for title, formula, notice in [
        ("OpenSSL", "openssl@3", "LICENSE.txt"),
        ("mpdecimal", "mpdecimal", "COPYRIGHT.txt"),
        ("liblzma (XZ Utils)", "xz", "COPYING.0BSD"),
        ("Zstandard", "zstd", "LICENSE"),
        ("SQLite", "sqlite", "include/sqlite3.h"),
    ]:
        root = (opt / formula).resolve(strict=True)
        text = (root / notice).read_text(encoding="utf-8")
        if formula == "sqlite":
            # SQLite places its copyright disclaimer at the start of the header.
            block, separator, _ = text.partition("\n********")
            if not separator or "disclaims copyright" not in block:
                raise ValueError("Check the notice in the SQLite header")
            text = block + "\n*/"
            notice += " (notice at the start of the file)"
        yield f"{title} {root.name}", {notice: text}


def main():
    components = [*package_notices(), *python_notices()]
    sections = [
        "OpenVacMap · Third-party notices",
        "This list covers the packages in requirements.lock, the Python interpreter and its "
        "native libraries. Some packages are used only during the build. "
        "The license texts and notices come from the locally installed components. "
        "The Pillow license includes the terms for its image processing libraries.",
        "Components\n" + "\n".join(f"• {title}" for title, _ in components),
    ]
    for title, files in components:
        sections.append("=" * 72 + "\n" + title)
        for label, text in files.items():
            if not text.strip():
                raise ValueError(f"Empty notice for {label}")
            sections.append(f"── {label} ──\n\n{text.rstrip()}")
    sys.stdout.buffer.write(("\n\n".join(sections) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
