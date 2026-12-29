#!/usr/bin/env python3
"""Print the latest public release for a single device, including historical tags."""
import argparse
import gzip
import json
import ssl
import sys
import urllib.request

from firmware_outputs import select_models


def newest(records, model):
    if select_models(model) != [model]:
        raise ValueError("Select one device")
    candidates = (item for item in records if item["tag_name"].startswith(model + "_")
                  and item.get("published_at") and not item.get("draft") and not item.get("prerelease"))
    result = max(candidates, key=lambda item: (item["published_at"], item.get("id", 0)), default=None)
    if result is None:
        raise ValueError(f"No public release for {model}")
    return result


def public_releases():
    context = ssl.create_default_context()
    if sys.platform == 'darwin' and not context.get_ca_certs():
        context.load_verify_locations('/etc/ssl/cert.pem')
    page = 1
    while True:
        url = f"https://api.github.com/repos/BlackHu-art/openwrt_release/releases?per_page=100&page={page}"
        request = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
        with urllib.request.urlopen(request, timeout=60, context=context) as response:
            payload = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                payload = gzip.decompress(payload)
            records = json.loads(payload)
        yield from records
        if len(records) < 100:
            return
        page += 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=select_models("all"))
    args = parser.parse_args()
    print(newest(public_releases(), args.model)["html_url"])
