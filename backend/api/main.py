"""接口服务。只监听本机：uv run uvicorn backend.api.main:app --host 127.0.0.1 --port 8000"""

from fastapi import FastAPI

from backend.api.errors import ApiError, api_error_handler
from backend.api.routers import data

app = FastAPI(title="股票回测模拟器", version="0.1.0")
app.add_exception_handler(ApiError, api_error_handler)
app.include_router(data.router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}
