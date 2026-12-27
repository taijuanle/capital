"""一键启动时由后端提供页面：文件原样返回，页面路由回到 index.html，接口路径不被页面吞掉。"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.errors import ApiError, api_error_handler
from backend.api.frontend import frontend_router


@pytest.fixture
def site(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>首页</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("不应被读到", encoding="utf-8")
    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    app.include_router(frontend_router(dist))
    return TestClient(app)


def test_files_and_page_routes(site):
    assert site.get("/assets/app.js").text == "console.log(1)"
    for path in ("/", "/rules", "/backtest?run=R1"):
        r = site.get(path)
        assert r.status_code == 200 and "首页" in r.text
    assert site.get("/").headers["cache-control"] == "no-cache"


def test_api_paths_not_swallowed(site):
    assert site.get("/api/health").json() == {"status": "ok"}
    r = site.get("/api/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"


def test_cannot_escape_dist(site):
    r = site.get("/..%2Fsecret.txt")
    assert "不应被读到" not in r.text


def test_no_build_no_router(tmp_path):
    assert frontend_router(tmp_path) is None
