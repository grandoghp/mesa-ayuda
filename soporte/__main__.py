import argparse
from pathlib import Path

from .web import server


def main():
    parser = argparse.ArgumentParser(description="Mesa de ayuda local")
    parser.add_argument("--db", type=Path, default=Path("soporte.sqlite3"))
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    with server(args.db, port=args.port) as app:
        print(f"Mesa de ayuda: http://127.0.0.1:{app.server_port}", flush=True)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
