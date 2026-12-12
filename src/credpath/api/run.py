
import uvicorn

from credpath.api.settings import load_settings_from_env


def main() -> None:
    settings = load_settings_from_env()

    uvicorn.run(
        "credpath.api.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
