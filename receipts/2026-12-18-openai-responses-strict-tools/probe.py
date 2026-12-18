#!/usr/bin/env python3
"""Live probe comparing omitted `strict` vs `"strict": false` on Responses API.

Usage:
    AZURE_OPENAI_ENDPOINT="https://<resource>.openai.azure.com" \
    AZURE_OPENAI_API_KEY="..." \
    MODEL="gpt-6.3-astra" \
    python3 probe.py
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path


def main() -> None:
    endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "").rstrip("/")
    api_key = os.environ.get("AZURE_OPENAI_API_KEY", "")
    model = os.environ.get("MODEL", "gpt-6.3-astra")
    if not endpoint or not api_key:
        sys.exit("Set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY")

    real_url = endpoint if endpoint.endswith("/openai/v1/responses") else f"{endpoint}/openai/v1/responses"
    redacted_url = "https://<resource>.openai.azure.com/openai/v1/responses"
    out_dir = Path(__file__).resolve().parent

    for label, strict_val in (("omitted", None), ("strict-false", False)):
        tool = {
            "type": "function",
            "name": "list_items",
            "description": "List items. Omit cursor on the first page.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "default": 50},
                    "cursor": {
                        "type": "string",
                        "description": "Pagination cursor. Omit to get the first page.",
                    },
                },
                "required": [],
            },
        }
        if strict_val is not None:
            tool["strict"] = strict_val

        payload = {
            "model": model,
            "input": [
                {
                    "role": "user",
                    "content": [{"type": "input_text", "text": "List all available items."}],
                }
            ],
            "stream": False,
            "tools": [tool],
        }
        raw_req = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        req = urllib.request.Request(
            real_url,
            data=raw_req,
            headers={"content-type": "application/json", "api-key": api_key},
            method="POST",
        )
        ts = time.strftime("%Y-%m-%dT%H-%M-%SZ", time.gmtime())
        with urllib.request.urlopen(req, timeout=60) as resp:
            status = resp.status
            raw_resp = resp.read()
        resp_text = raw_resp.decode("utf-8")
        parsed = json.loads(resp_text)
        receipt = {
            "timestamp": ts,
            "label": label,
            "provider": "azure",
            "model": model,
            "url": redacted_url,
            "method": "POST",
            "authentication": "api-key (redacted)",
            "request": payload,
            "request_sha256": hashlib.sha256(raw_req).hexdigest(),
            "status": status,
            "response_sha256": hashlib.sha256(raw_resp).hexdigest(),
            "echoed_tool": parsed.get("tools", [None])[0],
            "output": parsed.get("output"),
            "response_body": resp_text,
            "request_hash_format": "compact-json-utf8",
            "response_bytes": len(raw_resp),
        }
        path = out_dir / f"probe-{label}-{ts}.json"
        path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
