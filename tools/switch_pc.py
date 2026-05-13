#!/usr/bin/env python3
"""Switch Samsung M7 to HDMI1 (PC)."""

import time
from pathlib import Path
from samsungtvws import SamsungTVWS

HOST = "192.168.1.110"
TOKEN_FILE = str(Path.home() / ".m7-remote.token")

tv = SamsungTVWS(host=HOST, port=8002, token_file=TOKEN_FILE, name="ekvm")

tv.send_key("KEY_SOURCE")
time.sleep(0.1)
tv.send_key("KEY_UP")
tv.send_key("KEY_ENTER")

tv.close()
print("done: HDMI1 (PC)")
