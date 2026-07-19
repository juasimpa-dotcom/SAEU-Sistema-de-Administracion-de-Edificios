import sys, json, urllib.request, urllib.parse

BASE = "http://localhost:8000"
TIMEOUT = 5

def req(method, path, data=None, token=None):
    url = BASE + path
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    else:
        body = None
    r = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
            return json.loads(resp.read())
    except Exception as e:
        return {"error": str(e)}

login_data = urllib.parse.urlencode({"username": "MASTER", "password": "admin123"}).encode()
r = urllib.request.Request(BASE + "/api/auth/login", data=login_data, method="POST")
with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
    login = json.loads(resp.read())
token = login["access_token"]
print("== LOGIN OK ==")

# Check servicios config for building 1
print("\n== SERVICIOS CONFIG /api/servicios/config/1 ==")
sc = req("GET", "/api/servicios/config/1", token=token)
print(json.dumps(sc, indent=2, default=str)[:2000])

# Get unidades for servicio on building 1
print("\n== UNIDADES  /api/servicios/edificios/1/unidades ==")
un = req("GET", "/api/servicios/edificios/1/unidades", token=token)
if isinstance(un, list):
    for u in un:
        print(f"  #{u.get('Id')}: {u.get('NombreUnidad')} | Medidor={u.get('TieneMedidor')} | Hab={u.get('NumHabitantes')} | InquilinoId={u.get('InquilinoId')}")
else:
    print(un)

# Check if there are any building readings
print("\n== LECTURAS EDIFICIO ==")
lr = req("GET", "/api/servicios/edificios/1/lecturas", token=token)
if isinstance(lr, list):
    print(f"Total: {len(lr)}")
    for l in lr:
        print(json.dumps(l, indent=2, default=str))
else:
    print(lr)
