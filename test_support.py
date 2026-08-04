import json
import threading
import urllib.request
import urllib.error


def start_test_server():
    from app import make_server

    server = make_server("127.0.0.1", 0, ":memory:")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def stop_test_server(server):
    server.shutdown()
    server.server_close()


def request_json(server, method, path, payload=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"http://127.0.0.1:{server.server_port}{path}",
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        response = urllib.request.urlopen(request, timeout=3)
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))
    with response:
        return response.status, json.loads(response.read().decode("utf-8"))


def request_raw(server, method, path):
    request = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}", method=method)
    with urllib.request.urlopen(request, timeout=3) as response:
        return response.status, response.headers.get("Content-Type", ""), response.read()
