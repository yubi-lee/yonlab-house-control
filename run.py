import argparse

from app import make_server


def main():
    parser = argparse.ArgumentParser(description="YOnLab House Control MVP v0.2")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default="hospitality_demo.sqlite3")
    args = parser.parse_args()

    server = make_server(args.host, args.port, args.db)
    print(f"YOnLab House Control MVP v0.2 running at http://{args.host}:{server.server_port}")
    print("Press Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        server.store.close()


if __name__ == "__main__":
    main()
