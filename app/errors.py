from fastapi import Request, status
from fastapi.responses import JSONResponse

class SplitterError(Exception):
    def __init__(self, code: str, message: str, details: dict = None, status_code: int = status.HTTP_400_BAD_REQUEST):
        self.code = code
        self.message = message
        self.details = details or {}
        self.status_code = status_code

async def api_error_handler(request: Request, exc: SplitterError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message, "details": exc.details},
    )
