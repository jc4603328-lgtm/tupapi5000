import json
import unittest

from app import application


class ApplicationTests(unittest.TestCase):
    def request(self, path, method="GET"):
        response = {}

        def start_response(status, headers):
            response["status"] = status
            response["headers"] = dict(headers)

        body = b"".join(application(
            {"PATH_INFO": path, "REQUEST_METHOD": method}, start_response
        ))
        return response, json.loads(body)

    def test_health(self):
        response, body = self.request("/health")
        self.assertEqual(response["status"], "200 OK")
        self.assertEqual(body, {"status": "ok"})
        self.assertEqual(response["headers"]["Content-Type"], "application/json")

    def test_unknown_path(self):
        response, _ = self.request("/missing")
        self.assertEqual(response["status"], "404 Not Found")

    def test_method_not_allowed(self):
        response, _ = self.request("/health", "POST")
        self.assertEqual(response["status"], "405 Method Not Allowed")
        self.assertEqual(response["headers"]["Allow"], "GET")


if __name__ == "__main__":
    unittest.main()
