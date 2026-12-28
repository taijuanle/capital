"""原始下载文件：按来源和下载日期存放，只增不改（宪章原则 I）。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from backend.data.paths import RAW_DIR


class RawFileExists(Exception):
    pass


class RawStore:
    def __init__(self, root: Path = RAW_DIR):
        self.root = Path(root)

    def path_for(self, source: str, downloaded_at: date, symbol: str, kind: str) -> Path:
        return self.root / source / downloaded_at.isoformat() / f"{symbol}_{kind}.csv"

    def save(
        self, df: pd.DataFrame, source: str, downloaded_at: date, symbol: str, kind: str
    ) -> Path:
        path = self.path_for(source, downloaded_at, symbol, kind)
        if path.exists():
            raise RawFileExists(f"原始文件已存在，不允许覆盖：{path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        df.to_csv(tmp, index=False, encoding="utf-8", lineterminator="\n")
        tmp.replace(path)
        return path

    def exists(self, source: str, downloaded_at: date, symbol: str, kind: str) -> bool:
        return self.path_for(source, downloaded_at, symbol, kind).exists()

    def read(self, source: str, downloaded_at: date, symbol: str, kind: str) -> pd.DataFrame:
        path = self.path_for(source, downloaded_at, symbol, kind)
        return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")

    def json_path(self, source: str, downloaded_at: date, symbol: str, kind: str) -> Path:
        return self.root / source / downloaded_at.isoformat() / f"{symbol}_{kind}.json"

    def save_bytes(
        self, data: bytes, source: str, downloaded_at: date, symbol: str, kind: str
    ) -> Path:
        """数据源返回的字节原样保存（SEC 的 JSON 等）。"""
        path = self.json_path(source, downloaded_at, symbol, kind)
        if path.exists():
            raise RawFileExists(f"原始文件已存在，不允许覆盖：{path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        return path

    def read_bytes(self, source: str, downloaded_at: date, symbol: str, kind: str) -> bytes:
        return self.json_path(source, downloaded_at, symbol, kind).read_bytes()

    def list_json(self, source: str, symbol: str, kind: str) -> list[tuple[date, Path]]:
        """按下载日期排序的 `{symbol}_{kind}.json`。"""
        base = self.root / source
        if not base.exists():
            return []
        out = []
        for day_dir in base.iterdir():
            path = day_dir / f"{symbol}_{kind}.json"
            if path.exists():
                out.append((date.fromisoformat(day_dir.name), path))
        return sorted(out)

    def list_files(self, source: str, symbol: str, kind: str) -> list[tuple[date, Path]]:
        """kind 的全部文件，含分段下载的 `{kind}@{起}-{止}`，按下载日期、文件名排序。"""
        base = self.root / source
        if not base.exists():
            return []
        out = []
        for day_dir in base.iterdir():
            d = date.fromisoformat(day_dir.name)
            out += [(d, f) for f in day_dir.glob(f"{symbol}_{kind}.csv")]
            out += [(d, f) for f in day_dir.glob(f"{symbol}_{kind}@*.csv")]
        return sorted(out)
