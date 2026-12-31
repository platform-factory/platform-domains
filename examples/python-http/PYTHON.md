# Hello World in Python

You need Python 3.10 or later. This example uses the standard library and needs no cloud account, cluster, software development kit (SDK), or package installation.

From this folder, check the example:

```bash
python3 server.py --check
```

The check starts a temporary server on an available loopback port, tests the requests in the following table, and shuts down. The output is JSON.

| Request | Expected response |
|---|---|
| `GET /` | `200` and `Hello, World!` |
| `GET /healthz` | `200` and `Healthy` |
| `GET /missing` | `404` |

To keep the server running for manual checks, use `python3 server.py`, and then open the [local server](http://127.0.0.1:8080/). To stop the server, press Control+C.

With Bash, Docker, tar, and curl installed, `bash check.sh` builds a local image, runs it as a non-root user with a read-only file system, and tests it through loopback. Docker might need to download the Python base image. The script stops the container on exit.

This is a local exercise, and the server is for demonstration only. The HTTP profile requires port `8080` and a successful readiness check on `/healthz`. The greeting and the missing route are specific to this example. The example publishes no image and grants no access.
