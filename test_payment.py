import os
import json
import time
import hmac
import hashlib
import urllib.request
import urllib.error

from dotenv import load_dotenv

load_dotenv()

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

if not WEBHOOK_SECRET:
    raise RuntimeError("WEBHOOK_SECRET missing")


# Replace this with your actual order ID
ORDER_ID = "1de2f7ee-22df-48ae-8798-ec1ebeb95f93"

event = {
    "id": "evt_test_001",
    "type": "payment.succeeded",
    "data": {
        "order_id": ORDER_ID,
        "amount": 400
    }
}

raw_body = json.dumps(
    event,
    separators=(",", ":")
).encode("utf-8")

timestamp = str(int(time.time()))

signed_payload = (
    timestamp.encode("utf-8")
    + b"."
    + raw_body
)

signature = hmac.new(
    WEBHOOK_SECRET.encode("utf-8"),
    signed_payload,
    hashlib.sha256
).hexdigest()

headers = {
    "Content-Type": "application/json",
    "X-Signature": f"t={timestamp},v1={signature}"
}

request = urllib.request.Request(
    "http://127.0.0.1:8000/api/payments/webhook",
    data=raw_body,
    headers=headers,
    method="POST"
)

try:
    with urllib.request.urlopen(request) as response:
        print("HTTP Status:", response.status)
        print("Response:", response.read().decode())

except urllib.error.HTTPError as error:
    print("HTTP Status:", error.code)
    print("Response:", error.read().decode())
