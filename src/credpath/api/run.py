import os

import uvicorn

from credpath.api.settings import load_settings_from_env

# Standard 12-factor port variable, used by host platforms (Render, Heroku, ...). The
# application's own CREDPATH_API_PORT still works and takes precedence when set.
ENV_PORT = "PORT"


def main() -> None:
    settings = load_settings_from_env()

    port = settings.port
    platform_port = os.environ.get(ENV_PORT)
    if platform_port and platform_port.isdigit():
        port = int(platform_port)

    uvicorn.run(
        "credpath.api.main:create_app_from_env",
        host=settings.host,
        port=port,
        reload=False,
    )


if __name__ == "__main__":
    main()
