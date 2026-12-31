# SPDX-License-Identifier: LicenseRef-MITNC-1.0
"""Copy an optional, independently licensed ONNX model for local use only."""

import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bh3.doors import DIGEST, WEIGHTS


def install(source, dest):
    data = source.read_bytes()
    if sha256(data).hexdigest() != DIGEST:
        raise ValueError("模型版本与当前识别器不匹配")
    if dest.exists() and sha256(dest.read_bytes()).hexdigest() != DIGEST:
        raise FileExistsError("保留现有模型，未覆盖")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        with dest.open("xb") as stream:
            stream.write(data)
    print("传送门模型已就绪", dest)


if __name__ == "__main__":
    p = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else ROOT / ".work/Maa_bbb/assets/resource/base/model/detect/best.onnx"
    )
    install(p, Path(sys.argv[2]) if len(sys.argv) > 2 else WEIGHTS)
