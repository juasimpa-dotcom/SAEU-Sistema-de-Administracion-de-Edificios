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

# Login
login_data = urllib.parse.urlencode({"username": "MASTER", "password": "admin123"}).encode()
r = urllib.request.Request(BASE + "/api/auth/login", data=login_data, method="POST")
try:
    with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
        login = json.loads(resp.read())
    token = login["access_token"]
    print("== LOGIN OK ==")

    # Check servicios config
    print("\n== SERVICIOS CONFIG ==")
    sc = req("GET", "/api/servicios/config", token=token)
    print(json.dumps(sc, indent=2, default=str)[:2000])

    # Check unidades for servicio
    print("\n== UNIDADES PARA SERVICIO (edificio 1) ==")
    un = req("GET", "/api/servicios/edificios/1/unidades", token=token)
    if isinstance(un, list):
        for u in un:
            print(f"  #{u.get('Id')}: {u.get('NombreUnidad')} | Medidor={u.get('TieneMedidor')} | Hab={u.get('NumHabitantes')}")
    else:
        print(un)
except Exception as e:
    print(f"Fatal: {e}")
