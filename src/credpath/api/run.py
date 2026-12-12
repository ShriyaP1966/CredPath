import uvicorn

from credpath.api.settings import load_settings_from_env


def main() -> None:
    settings = load_settings_from_env()

    uvicorn.run(
        "credpath.api.main:create_app_from_env",
        host=settings.host,
        port=settings.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
