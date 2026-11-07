"""Application assembly and dependency injection boundary."""

import asyncio
import uvicorn

from app.config import Settings
from app.core.logging import configure_logging
from .bootstrap import AppContainer, bootstrap
from app.api.api import create_api


async def main() -> None:
    settings = Settings()
    configure_logging(settings.log_level)

    container: AppContainer = await bootstrap(settings)
    app = create_api(container)

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=settings.host,
            port=settings.port,
            log_level=settings.log_level.lower(),
            access_log=settings.uvicorn_access_log,
            proxy_headers=settings.uvicorn_proxy_headers,
            forwarded_allow_ips=settings.uvicorn_forwarded_allow_ips,
            timeout_keep_alive=settings.uvicorn_timeout_keep_alive,
            timeout_graceful_shutdown=settings.uvicorn_timeout_graceful_shutdown,
            limit_concurrency=settings.uvicorn_limit_concurrency,
            limit_max_requests=settings.uvicorn_limit_max_requests,
            server_header=settings.uvicorn_server_header,
            date_header=settings.uvicorn_date_header,
        )
    )
    await server.serve()


if __name__ == "__main__":
    asyncio.run(main())
