from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.exceptions.custom_exceptions import (
    NoModelsFoundError,
    OllamaConnectionError,
)


def register_exception_handlers(app: FastAPI):
    @app.exception_handler(OllamaConnectionError)
    async def ollama_connection_exception_handler(
        request: Request,
        exc: OllamaConnectionError,
    ):
        return JSONResponse(
            status_code=503,
            content={
                "detail": exc.message,
            },
        )

    @app.exception_handler(NoModelsFoundError)
    async def no_models_exception_handler(
        request: Request,
        exc: NoModelsFoundError,
    ):
        return JSONResponse(
            status_code=404,
            content={
                "detail": exc.message,
            },
        )