import sys, json, urllib.request, urllib.parse

BASE = "http://localhost:8000"

def req(method, path, data=None, token=None):
    url = BASE + path
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(data).encode() if data else None
    r = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return {"error": e.code, "detail": e.read().decode()}

# Login
login_data = urllib.parse.urlencode({"username": "MASTER", "password": "admin123"}).encode()
r = urllib.request.Request(BASE + "/api/auth/login", data=login_data, method="POST")
with urllib.request.urlopen(r) as resp:
    login = json.loads(resp.read())
token = login["access_token"]
print("Login OK, token:", token[:30] + "...")

# List buildings
buildings = req("GET", "/api/edificios", token=token)
print("\nBuildings:", json.dumps(buildings, indent=2, default=str)[:2000])

# List units
units = req("GET", "/api/unidades", token=token)
print("\nUnits:", json.dumps(units[:5], indent=2, default=str)[:2000] if isinstance(units, list) else units[:500])
