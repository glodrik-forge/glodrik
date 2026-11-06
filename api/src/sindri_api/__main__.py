"""Run the API for development: python -m sindri_api [--port 8000]."""

import argparse

import uvicorn


def main() -> None:
    p = argparse.ArgumentParser(prog="sindri_api")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()
    uvicorn.run("sindri_api.app:create_app", factory=True, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
