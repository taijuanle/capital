"""提供构建好的页面（frontend/dist），一键启动时不需要再开前端开发服务器。

页面路由（/rules、/compare 等）由前端处理，这里对不是文件的路径一律返回 index.html。
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from backend.api.errors import ApiError

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def frontend_router(dist: Path = DIST) -> APIRouter | None:
    """dist 里没有 index.html（还没构建）时返回 None。"""
    dist = dist.resolve()
    index = dist / "index.html"
    if not index.is_file():
        return None
    router = APIRouter(include_in_schema=False)

    @router.get("/{path:path}")
    def page(path: str):
        if path == "api" or path.startswith("api/"):
            raise ApiError(404, "NOT_FOUND", f"没有接口 /{path}")
        f = (dist / path).resolve()
        if path and f.is_file() and f.is_relative_to(dist):
            return FileResponse(f)
        # index.html 每次构建都会变，不能让浏览器缓存旧的
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return router
