import time

from fastapi import Request

from app.core.logger import logger


async def logging_middleware(request: Request, call_next):
    start_time = time.perf_counter()

    logger.info(
        f"{request.method} {request.url.path} started"
    )

    response = await call_next(request)

    duration = (time.perf_counter() - start_time) * 1000

    logger.info(
        f"{request.method} {request.url.path} "
        f"completed {response.status_code} "
        f"in {duration:.2f} ms"
    )

    return response