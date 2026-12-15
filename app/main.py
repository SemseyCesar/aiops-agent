"""Application assembly and dependency injection boundary."""

import argparse
import asyncio
import uvicorn

from app.config import Settings
from app.core.logging import configure_logging
from .bootstrap import AppContainer, bootstrap
from app.api.api import create_api


async def main(config_path: str = "config.yaml") -> None:
    settings = Settings.from_yaml(config_path)
    configure_logging(settings.logging.level)

    container: AppContainer = await bootstrap(settings)
    app = create_api(
        container.investigator,
        allowed_namespaces=settings.app.allowed_namespaces,
    )

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=settings.server.host,
            port=settings.server.port,
            log_config=None,
            log_level=settings.logging.level.lower(),
            access_log=settings.server.access_log,
            proxy_headers=settings.server.proxy_headers,
            forwarded_allow_ips=settings.server.forwarded_allow_ips,
            timeout_keep_alive=settings.server.timeout_keep_alive,
            timeout_graceful_shutdown=settings.server.timeout_graceful_shutdown,
            limit_concurrency=settings.server.limit_concurrency,
            limit_max_requests=settings.server.limit_max_requests,
            server_header=settings.server.server_header,
            date_header=settings.server.date_header,
        )
    )
    await server.serve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the AIOps agent")
    parser.add_argument("--config", default="config.yaml", help="Path to the YAML configuration")
    args = parser.parse_args()
    asyncio.run(main(args.config))
