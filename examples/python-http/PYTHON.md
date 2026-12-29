# Hello World in Python

Use Python 3.10 or later. This example uses the standard library and needs no cloud account, cluster, SDK or package installation.

```sh
python3 server.py --check
```

The check starts a temporary server on an available loopback port, tests the three requests below and shuts down. The output is JSON. To keep the server running for manual checks, use `python3 server.py`. Open [localhost](http://127.0.0.1:8080/) and stop the server with Ctrl-C.

| Request | Expected response |
|---|---|
| `GET /` | 200 and `Hello, World!` |
| `GET /healthz` | 200 and `Healthy` |
| `GET /missing` | 404 |

With Bash, Docker, tar and curl installed, `bash check.sh` builds a local image, runs it as a non-root user with a read-only filesystem and tests it through loopback. Docker may need to download the Python base image. The script stops the container on exit.

This is a local exercise. The server is for demonstration only. The HTTP profile requires port 8080 and a successful readiness check on `/healthz`. The greeting and the missing route are specific to this example. The demo releases nothing in any environment. It publishes no image and grants no access.
