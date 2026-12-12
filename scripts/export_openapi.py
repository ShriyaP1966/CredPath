import argparse
import json
from pathlib import Path

from credpath.api.main import create_app_from_env


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    output_path = args.output.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    openapi_data = create_app_from_env().openapi()

    output_path.write_text(
        json.dumps(
            openapi_data,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    print(f"OpenAPI specification generated: {output_path}")


if __name__ == "__main__":
    main()
