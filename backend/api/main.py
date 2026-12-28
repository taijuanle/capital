"""接口服务。只监听本机：uv run uvicorn backend.api.main:app --host 127.0.0.1 --port 8000

frontend/dist 已构建时同时提供页面，浏览器打开 http://127.0.0.1:8000 即可。
"""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from backend import __version__
from backend.api.errors import ApiError, api_error_handler, validation_error_handler
from backend.api.frontend import frontend_router
from backend.api.routers import backtests, compare, data, replay, robustness, strategies

app = FastAPI(title="股票回测模拟器", version=__version__)
app.add_exception_handler(ApiError, api_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.include_router(data.router)
app.include_router(strategies.router)
app.include_router(backtests.router)
app.include_router(compare.router)
app.include_router(replay.router)
app.include_router(robustness.router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


# 必须最后注册：它接住所有其他路径
_pages = frontend_router()
if _pages is not None:
    app.include_router(_pages)
