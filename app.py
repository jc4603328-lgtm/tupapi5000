import json
from wsgiref.simple_server import make_server


def application(environ, start_response):
    path = environ.get("PATH_INFO", "")
    method = environ.get("REQUEST_METHOD", "GET")
    if path != "/health":
        status, payload = "404 Not Found", {"error": "not found"}
    elif method != "GET":
        status, payload = "405 Method Not Allowed", {"error": "method not allowed"}
    else:
        status, payload = "200 OK", {"status": "ok"}

    body = json.dumps(payload).encode("utf-8")
    headers = [("Content-Type", "application/json"), ("Content-Length", str(len(body)))]
    if status.startswith("405"):
        headers.append(("Allow", "GET"))
    start_response(status, headers)
    return [body]


if __name__ == "__main__":
    with make_server("127.0.0.1", 8000, application) as server:
        print("Listening on http://127.0.0.1:8000")
        server.serve_forever()
