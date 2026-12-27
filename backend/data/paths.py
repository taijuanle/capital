import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
CLEAN_DIR = DATA_DIR / "clean"
# 页面流程测试用临时数据库，不碰本机的运行记录和规则
DB_PATH = Path(os.environ.get("CAPITAL_DB") or DATA_DIR / "capital.duckdb")
