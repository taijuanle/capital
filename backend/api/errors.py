from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, extra: dict | None = None):
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra or {}


def _body(status: int, code: str, message: str, extra: dict | None = None) -> JSONResponse:
    error = {"code": code, "message": message} | (extra or {})
    return JSONResponse(status_code=status, content={"error": error})


async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return _body(exc.status, exc.code, exc.message, exc.extra)


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    parts = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(x) for x in err["loc"] if x != "body")
        parts.append(f"{loc}：{err['msg']}")
    return _body(400, "BAD_REQUEST", "请求有误：" + "；".join(parts))
