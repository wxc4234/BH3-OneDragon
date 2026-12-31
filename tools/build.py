# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Build outside the user's release folder. Copy only after offline checks have passed."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path, PurePosixPath
from tempfile import mkdtemp
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
NAME = "崩坏3一条龙"
DIST = ROOT / "dist"
BUILD = ROOT / "build"


def licenses(dest):
    folder = dest / "licenses"
    shutil.copytree(ROOT / "licenses", folder, dirs_exist_ok=True)
    packages = Path(sys.prefix) / "Lib" / "site-packages"
    for src, name in (
        (Path(sys.base_prefix) / "LICENSE.txt", "Python.txt"),
        (packages / "cv2" / "LICENSE.txt", "OpenCV.txt"),
        (packages / "cv2" / "LICENSE-3RD-PARTY.txt", "OpenCV-third-party.txt"),
        (packages / "onnxruntime" / "LICENSE", "onnxruntime.txt"),
        (packages / "onnxruntime" / "ThirdPartyNotices.txt", "onnxruntime-third-party.txt"),
    ):
        shutil.copyfile(src, folder / name)
    for pkg in ("numpy", "pyinstaller", "packaging", "protobuf", "flatbuffers"):
        dist = distribution(pkg)
        for file in dist.files or ():
            if (
                file.name.lower().startswith(("license", "copying"))
                and ".dist-info/" in str(file)
                and file.locate().is_file()
            ):
                target = folder / pkg / Path(*file.parts[1:])
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file.locate(), target)


def verify(stage):
    folder = stage / NAME
    exe = folder / (NAME + ".exe")

    def check(*args):
        subprocess.run([str(exe), *args], cwd=folder, check=True, timeout=115)

    check("--check")
    report = folder / "data" / "diagnostic.txt"
    print(report.read_text("utf8"), flush=True)
    check("--ui-test", str(stage / "panel.png"))
    for suffix in ["", "-1", "-2", "-3", "-4", "-5", "-6", "-confirm", "-compact"]:
        if (stage / ("panel" + suffix + ".png")).stat().st_size < 2500:
            raise RuntimeError("离线面板渲染不完整")
    return folder


def private_entry(filename):
    member = PurePosixPath(filename)
    return (
        member.is_absolute()
        or ".." in member.parts
        or member.parts[:2] == (NAME, "data")
        or member.name.casefold() in {"settings.json", "completed.json", "diagnostic.txt", "elysian.onnx"}
        or member.suffix.lower() in {".log", ".tmp"}
    )


def package(stage, *, local=False, archive=False):
    folder = verify(stage)
    licenses(folder)
    for name in ("LICENSE", "README.md", "使用说明.txt"):
        src = ROOT / name
        if src.is_file():
            shutil.copyfile(src, folder / name)
    if (ROOT / "docs").exists():
        shutil.copytree(ROOT / "docs", folder / "docs", dirs_exist_ok=True)
    files = [f for f in folder.rglob("*") if f.is_file() and f.relative_to(folder).parts[0] != "data"]
    dest = DIST / NAME
    if dest.exists() and (dest.is_symlink() or dest.is_junction() or dest.resolve().parent != DIST.resolve()):
        raise OSError("目标目录不是普通文件夹")
    if local:
        (dest / "data").mkdir(parents=True, exist_ok=True)
        for name in ("settings.json", "completed.json", "models/elysian.onnx"):
            src = ROOT / "data" / name
            target = dest / "data" / name
            if src.is_file() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as out:
                    out.write(src.read_bytes())
    for path in sorted(files, key=lambda p: p.suffix == ".exe"):
        target = dest / path.relative_to(folder)
        if dest.resolve() not in target.resolve().parents:
            raise OSError("目标文件不在发行目录")
        target.parent.mkdir(parents=True, exist_ok=True)
        if (
            not target.is_file()
            or target.stat().st_size != path.stat().st_size
            or target.read_bytes() != path.read_bytes()
        ):
            shutil.copy2(path, target)
    print("本地目录", dest, flush=True)
    if archive:
        path = DIST / (NAME + "-Windows-x64.zip")
        with ZipFile(path, "w", compression=ZIP_DEFLATED, compresslevel=5) as z:
            for src in sorted(files):
                z.write(src, src.relative_to(stage))
        with ZipFile(path) as z:
            if z.testzip() or any(private_entry(n) for n in z.namelist()):
                raise RuntimeError("压缩包验证失败")
        print("便携包", path, hashlib.sha256(path.read_bytes()).hexdigest(), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--local", action="store_true", help="仅首次部署时复制本地设置、进度和可选模型，不覆盖已有数据"
    )
    parser.add_argument("--zip", action="store_true", help="输出不含私人数据与可选模型的便携包")
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    stage = Path(mkdtemp(dir=BUILD, prefix="staging-"))
    print("暂存目录", stage, flush=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--onedir",
            "--windowed",
            "--noupx",
            "--name",
            NAME,
            "--specpath",
            str(BUILD),
            "--workpath",
            str(BUILD / "work"),
            "--distpath",
            str(stage),
            "--icon",
            str(ROOT / "resources" / "mark.ico"),
            "--add-data",
            f"{ROOT / 'resources'};resources",
            "--exclude-module",
            "pytest",
            "--exclude-module",
            "PIL",
            "--exclude-module",
            "tkinter",
            "--exclude-module",
            "PySide6.QtNetwork",
            "--exclude-module",
            "PySide6.QtQml",
            "--exclude-module",
            "PySide6.QtQuick",
            "--log-level",
            "WARN",
            str(ROOT / "app.py"),
        ],
        cwd=ROOT,
        check=True,
    )
    package(stage, local=args.local, archive=args.zip)


if __name__ == "__main__":
    main()
