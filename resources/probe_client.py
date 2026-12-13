"""Executed only inside an isolated Job. Log status codes, never access tokens."""

import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


METADATA = "http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token"
MARKER = b"platform-factory-storage-probe-v1"


def storage(bucket, token, create=False):
    if create:
        # A retry may observe an existing marker. Never overwrite anything.
        path = f"upload/storage/v1/b/{bucket}/o?uploadType=media&name=proof&ifGenerationMatch=0"
    else:
        path = f"storage/v1/b/{bucket}/o/proof?alt=media"
    request = Request(
        "https://storage.googleapis.com/" + path,
        data=MARKER if create else None,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"},
    )
    try:
        with urlopen(request, timeout=10) as response:
            return response.status, response.read(512)
    except HTTPError as error:
        return error.code, None


def check(bucket, role, phase):
    with urlopen(Request(METADATA, headers={"Metadata-Flavor": "Google"}), timeout=5) as response:
        token = json.load(response)["access_token"]
    if role == "writer" and phase == "before":
        code, _ = storage(bucket, token, create=True)
        print("conditional create", code)
        if code not in (200, 201, 412):
            return False

    code, content = storage(bucket, token)
    print(role, phase, "read", code)
    if role == "foreign" or (role == "reader" and phase == "after"):
        return code == 403
    if code != 200 or content != MARKER:
        return False
    if role == "reader":
        # Access control must refuse creation even with the no-overwrite precondition.
        code, _ = storage(bucket, token, create=True)
        print("reader conditional create", code)
        return code == 403
    return True


def main(bucket, role, phase):
    for _ in range(60):
        try:
            if check(bucket, role, phase):
                print("PASS", role, phase)
                return
        except (URLError, TimeoutError, OSError) as error:
            print("waiting for connectivity", type(error).__name__)
        time.sleep(10)
    raise SystemExit("Expected permissions not observed")


if __name__ == "__main__":
    main(*sys.argv[1:])
