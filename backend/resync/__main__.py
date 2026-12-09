"""python -m resync [--port 8000] [--host 127.0.0.1]"""

import argparse

import uvicorn

from .envfile import load_env_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Resync MVP server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    loaded = load_env_file()
    if loaded:
        print(f"Loaded from backend/.env: {', '.join(loaded)}")
    from .ai.client import ai_available, model_name

    print(f"AI features: {'ON (' + model_name() + ')' if ai_available() else 'off (no ANTHROPIC_API_KEY)'}")
    uvicorn.run("resync.api:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
