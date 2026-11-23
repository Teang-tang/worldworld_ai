# -*- coding: utf-8 -*-
"""调试脚本：检查 narrator status.md 的编码与结构。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from repository.config import character_path

path = character_path("narrator", "status.md")
with open(path, "rb") as f:
    data = f.read()

print("file size:", len(data))
lines = data.split(b"\n")
print("total lines:", len(lines))
for i, line in enumerate(lines, 1):
    try:
        text = line.decode("utf-8")
        print(f"{i:3}: {text}")
    except UnicodeDecodeError:
        print(f"{i:3}: <非 UTF-8 字节> {line[:40]!r}")
