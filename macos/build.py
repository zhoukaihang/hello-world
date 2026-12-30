"""Package a universal Cadence.app and optional per-chip ZIPs from staged dependencies."""

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

MAC = Path(__file__).resolve().parent
ROOT = MAC.parent
sys.path.insert(0, str(ROOT))
from server import STATIC


def sign_and_zip(signer, bundle, archive, executables):
    subprocess.run([signer, "sign", bundle], check=True)
    with ZipFile(archive, "x", compression=ZIP_DEFLATED) as z:
        for path in sorted(bundle.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(bundle.parent))
    with ZipFile(archive) as z:
        assert z.testzip() is None
        for name in executables:
            assert z.getinfo(f"Cadence.app/Contents/{name}").external_attr >> 16 & 0o111
    print(archive, flush=True)


def build(inputs, output, *, per_chip=False):
    tools = inputs / "mactools"
    signer = tools / "rcodesign"
    python = inputs / "macpython"
    ffmpeg = inputs / "macffmpeg"

    bundle = output / "Cadence.app"
    contents = bundle / "Contents"
    resources = contents / "Resources"
    player = resources / "player"
    for directory in (
        player,
        contents / "MacOS",
        contents / "Frameworks",
        contents / "Helpers",
    ):
        directory.mkdir(parents=True)
    shutil.copytree(ffmpeg / "notices", resources / "FFmpeg")
    shutil.copytree(
        python / "runtime", resources / "runtime", ignore=shutil.ignore_patterns("bin")
    )
    (resources / "runtime/licenses/README.txt").write_text(
        "CPython 3.12.16 from Astral python-build-standalone, release 20261110.\n"
        "https://github.com/astral-sh/python-build-standalone/releases/tag/20261110\n"
        "Cadence embeds libpython3.12.dylib, a subset of the standard\n"
        "library with architecture-aware sysconfig, and certifi’s Mozilla CA bundle.\n"
        "The included licenses cover the original build, including unused components.\n"
    )
    shutil.copytree(
        tools / "pyobjc",
        resources / "bridge",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "include"),
    )
    shutil.copyfile(inputs / "macicon/icon.icns", resources / "Cadence.icns")

    files = (
        STATIC
        | {
            "adblock/manifest.json",
            "adfilter.py",
            "audio_extract.py",
            "catalog.py",
            "cc0_music.py",
            "cc0_tracks.tsv",
            "vocal_classics.tsv",
            "open_music.tsv",
            "chart_titles.tsv",
            "popular.py",
            "playlist_csv.py",
            "music_store.py",
            "downloads.py",
            "library_db.py",
            "player_sources.py",
            "server.py",
            "song_search.py",
            "media.py",
            "remote.py",
        }
        | {
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / "vendor").glob("*.txt")
        }
    )
    for item in sorted(files):
        (player / item).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / item, player / item)
    for filename in ("mac_main.py", "mac_window.py"):
        shutil.copyfile(MAC / filename, player / filename)
    metadata = {
        "CFBundleExecutable": "Cadence",
        "CFBundleName": "Cadence",
        "CFBundleDisplayName": "Cadence",
        "CFBundleIdentifier": "app.cadence.localplayer",
        "CFBundlePackageType": "APPL",
        "CFBundleIconFile": "Cadence.icns",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleVersion": "3",
        "CFBundleShortVersionString": "1.2.0",
        "CFBundleDevelopmentRegion": "en",
        "LSMinimumSystemVersion": "13.0",
        "NSHighResolutionCapable": True,
        "NSPrincipalClass": "NSApplication",
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
        "NSDownloadsFolderUsageDescription": "Save audio files you choose to export.",
    }
    (contents / "Info.plist").write_bytes(plistlib.dumps(metadata))
    for item in (bundle, *bundle.rglob("*")):
        item.chmod(0o755 if item.suffix == ".so" or item.is_dir() else 0o644)

    # Sign native extension modules in Resources before sealing their file hashes.
    for module in (resources / "bridge").rglob("*.so"):
        subprocess.run([signer, "sign", module], check=True)

    # Compile once for each chip. Reuse the signed PyObjC extensions in all variants.
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        archs = ("x86_64", "aarch64")
        for arch in archs:
            subprocess.run(
                [
                    tools / "ziglang/zig",
                    "cc",
                    "-target",
                    f"{arch}-macos.13.0",
                    "-Os",
                    "-Wall",
                    "-Wextra",
                    "-Wl,-headerpad,0x400",
                    MAC / "launcher.c",
                    "-o",
                    stage / arch,
                ],
                check=True,
                env={
                    **os.environ,
                    "ZIG_LOCAL_CACHE_DIR": str(stage / "zig-local"),
                    "ZIG_GLOBAL_CACHE_DIR": str(stage / "zig-global"),
                },
            )
        native = {
            "MacOS/Cadence": [stage / arch for arch in archs],
            "Frameworks/libpython3.12.dylib": [
                python
                / "python"
                / f"cpython-3.12.16-macos-{arch}-none"
                / "lib/libpython3.12.dylib"
                for arch in archs
            ],
            "Helpers/ffmpeg": [ffmpeg / "x86_64/ffmpeg", ffmpeg / "arm64/ffmpeg"],
        }
        if per_chip:
            for index, label in enumerate(("Intel", "Apple-Silicon")):
                thin = stage / label / bundle.name
                shutil.copytree(bundle, thin)
                for name, sources in native.items():
                    target = thin / "Contents" / name
                    shutil.copyfile(sources[index], target)
                    target.chmod(0o755)
                sign_and_zip(signer, thin, output / f"Cadence-{label}.zip", native)

        for name, sources in native.items():
            target = contents / name
            subprocess.run(
                [signer, "macho-universal-create", "-o", target, *sources], check=True
            )
            target.chmod(0o755)
        sign_and_zip(signer, bundle, output / "Cadence.app.zip", native)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs",
        type=Path,
        help="Staging area with mactools, macpython, macffmpeg and macicon",
    )
    parser.add_argument("output", type=Path, help="New build directory")
    parser.add_argument(
        "--per-chip",
        action="store_true",
        help="Also create Apple Silicon and Intel ZIPs",
    )
    args = parser.parse_args()
    build(args.inputs.resolve(), args.output.resolve(), per_chip=args.per_chip)
