# tupapi5000

Minimal Python WSGI API starter using only the standard library.

## Run locally

Requires Python 3.12 (or a compatible Python 3 version).

```sh
python app.py
```

Visit http://127.0.0.1:8000/health for a JSON health response.
The included server is intended for local development.

## Tests

```sh
python -m unittest discover -v
```

GitHub Actions runs the tests on pushes and pull requests.
