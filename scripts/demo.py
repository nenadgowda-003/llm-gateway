#!/usr/bin/env python3
"""Gateway demo: create a budgeted key for one app, call each model group,
show which model actually answered (fallbacks), latency and spend.

    GATEWAY_URL=http://<host>:4000 LITELLM_MASTER_KEY=sk-... python3 scripts/demo.py
"""
import json, os, sys, time, urllib.error, urllib.request

URL = os.environ.get("GATEWAY_URL", "http://localhost:4000").rstrip("/")
MASTER = os.environ.get("LITELLM_MASTER_KEY") or sys.exit("set LITELLM_MASTER_KEY")


def call(path, key, body=None):
    req = urllib.request.Request(
        URL + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, dict(r.headers), json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.loads(e.read() or b"{}")


# 1. A virtual key for one app, limited to $1 and three model groups.
status, _, key = call("/key/generate", MASTER, {
    "key_alias": f"support-bot-{int(time.time())}",
    "max_budget": 1.0,
    "models": ["smart", "fast", "local"],
    "metadata": {"team": "support"},
})
if status != 200:
    sys.exit(f"key/generate failed: {status} {key}")
app_key = key["key"]
print(f"Created key for 'support-bot' with a $1.00 budget\n")

# 2. Ask each group the same question; report who answered.
print(f"{'asked for':<8} {'answered by':<28} {'retries':>7} {'fallbacks':>9} {'secs':>5} {'cost $':>9}  reply")
for group in ["smart", "fast", "local"]:
    t = time.time()
    status, headers, resp = call("/chat/completions", app_key, {
        "model": group,
        "messages": [{"role": "user", "content": "In one sentence: what does an LLM gateway do?"}],
        "max_tokens": 400,  # thinking models spend tokens reasoning before they answer
    })
    secs = time.time() - t
    if status != 200:
        print(f"{group:<8} {'ERROR ' + str(status):<28} {'':>7} {'':>9} {secs:5.1f} {'':>9}  {str(resp)[:80]}")
        continue
    h = {k.lower(): v for k, v in headers.items()}
    served = h.get("x-litellm-model-name", "?")  # the deployment that actually answered
    cost = float(h.get("x-litellm-response-cost") or 0)
    text = (resp["choices"][0]["message"]["content"] or "").strip().replace("\n", " ")
    print(f"{group:<8} {served:<28} {h.get('x-litellm-attempted-retries', '?'):>7} "
          f"{h.get('x-litellm-attempted-fallbacks', '?'):>9} {secs:5.1f} {cost:9.6f}  {text[:60]}")

# 3. Spend so far on this key (the proxy batch-writes spend every few seconds).
spend = 0
for _ in range(9):
    time.sleep(10)
    status, _, info = call(f"/key/info?key={app_key}", MASTER)
    spend = (info.get("info") or {}).get("spend", 0)
    if spend:
        break
print(f"\nSpend on this key: ${spend:.6f} of $1.00 budget")
