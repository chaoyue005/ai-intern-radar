"""私有目录：所有外联数据只读写这里。目录必须在仓库之外，否则直接报错，防止个人数据进入公开仓库。"""
from __future__ import annotations

import os
from pathlib import Path

from ..common import ROOT

DEFAULT_PRIVATE = "~/AI-Intern-Radar/private"


def _dotenv() -> dict:
    """读仓库根目录的 .env（已被 .gitignore 排除），只取 KEY=VALUE 行。"""
    env = {}
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


class PrivateDirError(RuntimeError):
    pass


def private_dir() -> Path:
    raw = os.environ.get("OUTREACH_PRIVATE_DIR") or _dotenv().get("OUTREACH_PRIVATE_DIR") or DEFAULT_PRIVATE
    p = Path(raw).expanduser().resolve()
    root = ROOT.resolve()
    if p == root or root in p.parents:
        raise PrivateDirError(f"私有目录 {p} 在仓库里面，这会把个人数据暴露到公开仓库。请改到仓库之外。")
    for sub in ("drafts", "daily"):
        (p / sub).mkdir(parents=True, exist_ok=True)
    return p


def private_path(*parts: str) -> Path:
    """返回私有目录下的路径；任何试图跳出私有目录的路径都拒绝。"""
    base = private_dir()
    p = (base / Path(*parts)).resolve()
    if base not in p.parents and p != base:
        raise PrivateDirError(f"路径 {p} 不在私有目录 {base} 之内")
    return p


def profile() -> dict:
    """读私有档案 profile.md：背景原文 + key: value 字段（identity_en、identity_zh、name、link）。"""
    f = private_path("profile.md")
    text = f.read_text(encoding="utf-8") if f.exists() else ""
    fields = {}
    for line in text.splitlines():
        if ":" in line and not line.startswith("#"):
            k, v = line.split(":", 1)
            if k.strip().isidentifier():
                fields[k.strip()] = v.strip()
    return {"text": text, **fields}
