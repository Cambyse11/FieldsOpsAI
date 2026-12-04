"""Local development server.

    uv run python -m fieldops.serve [--port 8000] [--reload]

Runs uvicorn inside an event loop created by `fieldops.core.event_loop`, so the psycopg
async driver also works on Windows (uvicorn's own CLI would pick the Proactor loop there).
The Docker image keeps using the plain `uvicorn` command on Linux.
"""

import argparse

import uvicorn

from fieldops.core.event_loop import run


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the FieldOps AI API locally.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    config = uvicorn.Config(
        "fieldops.main:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        loop="none",  # the loop is ours, see module docstring
        server_header=False,
        timeout_keep_alive=65,  # longer than the Next.js proxy's idle connections
    )
    run(uvicorn.Server(config).serve())


if __name__ == "__main__":
    main()
