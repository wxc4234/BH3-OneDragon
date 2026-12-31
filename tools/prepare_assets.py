# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Restore only hash-pinned recognition assets, never execute downloaded code."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import urllib.request
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bh3.selftest import OCR_DIGESTS

OCR_URL = "https://github.com/OneDragon-Anything/OneDragon-Env/releases/download/ppocrv6/ppocrv6.zip"
MAA_URL = "https://codeload.github.com/miaojiuqing/Maa_bbb/zip/"
MAX_BYTES = 256 * 1024 * 1024
FILE_LIMIT = 32 * 1024 * 1024


def checked_path(name: str):
    path = PurePosixPath(name)
    if not path.parts or path.is_absolute() or ".." in path.parts or ":" in name or "\\" in name:
        raise ValueError("无效资源路径")
    return path


@contextmanager
def source(path, url):
    if path and path.is_dir():

        def read_local(name):
            file = path / checked_path(name)
            if not file.resolve().is_relative_to(path.resolve()) or file.stat().st_size > FILE_LIMIT:
                raise ValueError("本地资源路径或大小异常")
            return file.read_bytes()

        yield read_local
        return

    with tempfile.TemporaryDirectory() as tmp:
        if not path:
            print("正在下载", url, flush=True)
            path = Path(tmp) / "assets.zip"
            with urllib.request.urlopen(url, timeout=65) as response, path.open("xb") as out:
                if not response.geturl().startswith("https://"):
                    raise ValueError("资源下载需要 HTTPS")
                while chunk := response.read(1024 * 1024):
                    if out.tell() + len(chunk) > MAX_BYTES:
                        raise ValueError("资源压缩包超过 256 MiB")
                    out.write(chunk)
        with ZipFile(path) as z:

            def read_zip(name):
                checked_path(name)
                candidates = [
                    i for i in z.infolist() if i.filename == name or i.filename.endswith("/" + name)
                ]
                if len(candidates) != 1 or candidates[0].file_size > FILE_LIMIT:
                    raise ValueError("资源缺失、重名或文件过大 " + name)
                return z.read(candidates[0])

            yield read_zip


def restore(folder, entries, archive, url):
    pending = []
    for key, meta in entries.items():
        target = folder / checked_path(key)
        if not target.resolve().is_relative_to(folder.resolve()):
            raise ValueError("目标不在资源目录内")
        if target.is_file():
            if sha256(target.read_bytes()).hexdigest() != meta["sha256"]:
                raise ValueError(f"保留校验值不符的原文件，请先备份并移走 {target}")
        else:
            pending.append((target, meta))
    if pending:
        with source(archive, url) as read:
            ready = []
            for target, meta in pending:
                data = read(meta["origin"])
                if sha256(data).hexdigest() != meta["sha256"]:
                    raise ValueError("上游资源校验失败 " + meta["origin"])
                ready.append((target, data))
            for target, data in ready:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as out:
                    out.write(data)
    print(f"{folder.name} · 已校验 {len(entries)} 项，新增 {len(pending)} 项")


def prepare(res, maa=None, ocr=None):
    manifest = json.loads((res / "templates.json").read_text("utf-8"))
    rev = manifest["revision"]
    if not re.fullmatch(r"[a-f0-9]{40}", rev):
        raise ValueError("模板版本号无效")
    icons = {name + ".png": meta for name, meta in manifest["files"].items()}
    models = {name: {"origin": name, "sha256": digest} for name, digest in OCR_DIGESTS.items()}
    restore(res / "templates", icons, maa, MAA_URL + rev)
    restore(res / "ocr", models, ocr, OCR_URL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="首次运行前准备识别资源，已校验文件不会重复下载。")
    parser.add_argument("--maa", type=Path, help="Maa_bbb 源码目录或对应版本的 ZIP")
    parser.add_argument("--ocr", type=Path, help="PP-OCRv6 模型目录或 ppocrv6.zip")
    args = parser.parse_args()
    prepare(ROOT / "resources", args.maa, args.ocr)
