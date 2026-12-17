"""Runs in Linux. Send a bounded request over the project phone's vsock."""
import importlib.util
import json
import socket
import sys

spec=importlib.util.spec_from_file_location("vphone","tools/install-ipa.py")
api=importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


def exchange(body):
    socket.setdefaulttimeout(10)
    # A signed arm64 iPhoneOS diagnostic can exceed 64 KiB after base64.
    if len(body)>131072 or (len(body)>65536 and json.loads(body).get('method')!='files.write'):
        raise ValueError("Oversized request")
    if body:
        head=("POST /v1/rpc HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
              f"Content-Length: {len(body)}\r\n\r\n")
    else:
        head="GET /v1/health HTTP/1.1\r\nHost: localhost\r\n\r\n"
    status,data=api.request(3,head,body)
    result=json.loads(data)
    if body:
        return result
    elif result.get('status')=='ok':
        print('Guest services: responding')
    else:
        sys.exit(1)


try:
    if sys.argv[1:]==['reads']:
        # Ordered, fresh reads only. A malformed or interrupted stream stops
        # the group. Never replay requests or keep a worker across MCP calls.
        while True:
            line=sys.stdin.buffer.readline(65538)
            if not line:
                break
            if len(line)>65537 or not line.endswith(b'\n'):
                raise ValueError("Invalid read")
            if json.loads(line)['method'] not in (
                    'services.profile','services.status','apps.foreground','ui.tree'):
                raise ValueError("Expected read-only RPC")
            print(json.dumps(exchange(line[:-1])),flush=True)
    else:
        result=exchange(sys.stdin.buffer.read(131073))
        if result is not None:
            print(json.dumps(result))
except (OSError, ValueError):
    sys.exit("Guest connection or reply unavailable")
