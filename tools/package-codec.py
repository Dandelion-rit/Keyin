"""Package a tested Windows x64 codec or just regenerate its third-party notices.

Requires Python 3.11+, Cargo, and the crate archives from cargo fetch --locked.
For a binary release, use the same Rust toolchain that built the executable.
"""

import argparse
from collections import defaultdict
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
import struct
import subprocess
import tarfile
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "rust-codec" / "Cargo.toml"
NOTICE_NAME = "THIRD-PARTY-NOTICES.txt"
COMMENT = re.compile(r"/\*.*?\*/|(?:^[ \t]*//[^\n]*(?:\n|$))+", re.MULTILINE | re.DOTALL)
NOTICE_WORDS = re.compile(
    r"copyright|©|all rights reserved|permission to use|permission is hereby|"
    r"redistribution and use|SPDX-License-Identifier|licensed under|"
    r"adapted from|port of|implementation is taken from|code in this module is derived from",
    re.I,
)
LEGAL_FILENAME = re.compile(r"(?:LICEN[CS]E|UNLICENSE|COPYING|COPYRIGHT|NOTICE|AUTHORS)(?:[._-].*)?", re.I)
SOURCE_SUFFIXES = {".rs", ".c", ".cc", ".cpp", ".h", ".hpp", ".s", ".inc"}

# These notices belong to code or data inside the crates, separate from the crate's root license.
# Fail visibly on changed sources or if an extraction change loses a known attribution.
REVIEWED_HEADERS = {
    "bigdecimal": {"src/lib.rs": ("Adam Sunderland", "Andrew Kubera", "Ruben De Smet")},
    "serde_json": {"src/lexical/mod.rs": ("Alexander Huszagh",)},
    "num-bigint": {"src/lib.rs": ("The Rust Project Developers",)},
    "num-integer": {"src/lib.rs": ("The Rust Project Developers",)},
    "num-traits": {"src/lib.rs": ("The Rust Project Developers",)},
    "libm": {
        "src/math/cbrt.rs": ("Alexei Sibidanov",),
        "src/math/exp2.rs": ("David Schultz", "THIS SOFTWARE IS PROVIDED"),
        "src/math/acos.rs": ("Sun Microsystems",),
        "src/math/support/hex_float.rs": ("ericseppanen/hexfloat2",),
        "src/math/arch/x86/detect.rs": ("rust-lang/stdarch",),
    },
    "zmij": {"src/lib.rs": ("Victor Zverovich",)},
}

# License text missing from the corresponding crate archive. Keep pinned, offline copies
# of the exact upstream license versions for the shipped, derived implementations.
UPSTREAM_LICENSES = {
    "libm": ("stdarch-MIT.txt", "rust-lang/stdarch/blob/690b3a6334d482874163bd6fcef408e0518febe9/LICENSE-MIT",
             "29662666b44dff84977b46e05642cdef910bc3a93a17b5fd86e632bafa59cf21"),
    "zmij": ("zmij-MIT.txt", "vitaut/zmij/blob/b32688a1849d1b8f092c1740c61a6b05ea4679ae/LICENSE",
             "a69b36adb8d116376bcd580772fa45f08fffecc17833cb9822532f4e4f5ec372"),
}


def source_notices(tar, files, package):
    by_notice = defaultdict(list)
    expected = REVIEWED_HEADERS.get(package, {})
    missing = set(expected) - files.keys()
    if missing:
        raise ValueError(f"Recheck embedded notices in {package}, missing source files: {sorted(missing)}")
    for path, member in sorted(files.items()):
        if PurePosixPath(path).suffix.lower() not in SOURCE_SUFFIXES:
            continue
        source = tar.extractfile(member).read().decode("utf-8")
        comments = [comment.strip() for comment in COMMENT.findall(source) if NOTICE_WORDS.search(comment)]
        for needle in expected.get(path, ()):
            if not any(needle in comment for comment in comments):
                raise ValueError(f"Missing embedded attribution {needle!r} in {package}/{path}")
        for comment in set(comments):
            by_notice[comment].append(path)
    result = []
    for notice, paths in sorted(by_notice.items()):
        result.extend([", ".join(paths), notice])
    if package in UPSTREAM_LICENSES:
        name, source_url, digest = UPSTREAM_LICENSES[package]
        data = (ROOT / "tools" / "upstream-licenses" / name).read_text(encoding="utf-8")
        if hashlib.sha256(data.encode("utf-8")).hexdigest() != digest:
            raise ValueError(f"Upstream license differs from the reviewed text: {name}")
        result.extend(["https://github.com/" + source_url, data])
    if package == "libm":
        result.append("hexfloat2 0.1.3 — Eric Seppanen, MIT (text in libm LICENSE.txt).\n"
                      "https://github.com/ericseppanen/hexfloat2/blob/a5c27932f0ff/Cargo.toml")
    return result


def read_notices(dependencies):
    lock = tomllib.loads(MANIFEST.with_name("Cargo.lock").read_text(encoding="utf-8"))
    checksums = {(p["name"], p["version"]): p["checksum"] for p in lock["package"] if "source" in p}
    parts = ["Keyin codec third-party notices",
             "Includes the full Cargo.lock, covering runtime, build and optional packages."]
    for pkg in sorted(dependencies, key=lambda p: (p["name"], p["version"])):
        key = (pkg["name"], pkg["version"])
        crate = "-".join(key)
        directory = Path(pkg["manifest_path"]).parent
        archive = directory.parents[2] / "cache" / directory.parent.name / f"{crate}.crate"
        if not archive.is_file() or hashlib.sha256(archive.read_bytes()).hexdigest() != checksums.pop(key):
            raise ValueError(f"Missing or unverified crate archive: {crate}. Run cargo fetch --locked.")
        expr = pkg["license"]
        mit = {"MIT", "MIT OR Apache-2.0", "Apache-2.0 OR MIT", "MIT/Apache-2.0", "Unlicense OR MIT"}
        if expr in mit:
            selection = "MIT"
            required = ["LICENSE.txt" if pkg["name"] == "libm" else "LICENSE-MIT"]
        elif expr == "(MIT OR Apache-2.0) AND Unicode-3.0":
            selection = "MIT AND Unicode-3.0"
            required = ["LICENSE-MIT", "LICENSE-UNICODE"]
        elif expr == "Apache-2.0" and pkg["name"] == "unicode-general-category":
            selection = "Apache-2.0"
            required = ["LICENSE"]
        else:
            raise ValueError(f"Review new license expression before packaging {crate}: {expr}")
        parts.append(f"\n=== {crate} ===\nDeclared: {expr}\nSelected: {selection}")
        with tarfile.open(archive) as tar:
            files = {m.name[len(crate) + 1:]: m for m in tar.getmembers()
                     if m.isfile() and m.name.startswith(crate + "/")}
            legal = {path for path in files if LEGAL_FILENAME.fullmatch(PurePosixPath(path).name)
                     or "licenses" in (part.lower() for part in PurePosixPath(path).parts[:-1])}
            for filename in required + sorted(legal.difference(required)):
                parts.extend([filename, tar.extractfile(files[filename]).read().decode("utf-8")])
            parts.extend(source_notices(tar, files, pkg["name"]))
            if pkg["name"] == "unicode-general-category":
                tables = tar.extractfile(f"{crate}/src/tables.rs").read()
                if b"Unicode version: 16.0.0." not in tables:
                    raise ValueError(f"Update the Unicode data attribution for {crate}")
                parts.append("Unicode Character Database 16.0.0 — © 2024 Unicode®, Inc.\n"
                             "https://www.unicode.org/Public/16.0.0/ucd/ReadMe.txt\n"
                             "Unicode License v3: https://www.unicode.org/license.txt\n"
                             "The full permission notice is reproduced under unicode-ident.")
    if checksums:
        raise ValueError(f"Metadata omitted locked packages: {sorted(checksums)}")
    if any("under unicode-ident." in part for part in parts) and not any("UNICODE LICENSE V3" in part for part in parts):
        raise ValueError("A full Unicode License v3 permission notice is required for the UCD tables")
    return ("\n\n".join(parts).rstrip() + "\n").encode("utf-8")


def windows_x64(binary):
    if binary[:2] != b"MZ" or len(binary) < 64:
        return False
    offset = struct.unpack_from("<I", binary, 60)[0]
    return binary[offset:offset + 6] == b"PE\0\0\x64\x86"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--notices-only", action="store_true")
    mode.add_argument("--binary", type=Path, help="Tested release keyin-codec.exe for Windows x64.")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    metadata = json.loads(subprocess.check_output(
        ["cargo", "metadata", "--locked", "--offline", "--format-version", "1", "--manifest-path", str(MANIFEST)]
    ))
    root_id = metadata["resolve"]["root"]
    packages = metadata["packages"]
    pkg = next(p for p in packages if p["id"] == root_id)
    notices = read_notices(p for p in packages if p["id"] != root_id)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / NOTICE_NAME).write_bytes(notices)
    if args.notices_only:
        return
    binary = args.binary.read_bytes()
    if not windows_x64(binary):
        parser.error("--binary must be a Windows x86-64 PE executable")
    sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
    readme = MANIFEST.with_name("README.md")
    entries = {
        "keyin-codec.exe": binary,
        "codec.py": (ROOT / "plugin/keyin/skills/keyin/scripts/codec.py").read_bytes(),
        "README.md": (readme if readme.is_file() else ROOT / "README.md").read_bytes(),
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
        "LICENSE-plugin": (ROOT / "plugin/keyin/LICENSE").read_bytes(),
        NOTICE_NAME: notices,
        "RUST-LIBRARY-COPYRIGHT.html": (sysroot / "share/doc/rust/COPYRIGHT-library.html").read_bytes(),
    }
    out = args.output_dir / f"keyin-codec-{pkg['version']}-windows-x86_64.zip"
    with zipfile.ZipFile(out, "w") as zip_file:
        for name, data in sorted(entries.items()):
            # Fixed metadata makes the same inputs reproduce the exact ZIP.
            item = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            zip_file.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_suffix(".zip.sha256").write_bytes(f"{digest}  {out.name}\n".encode("ascii"))
    print(out.name, digest)


if __name__ == "__main__":
    main()
