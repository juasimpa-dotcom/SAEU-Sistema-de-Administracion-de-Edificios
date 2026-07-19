import sys, json, urllib.request, urllib.parse

BASE = "http://localhost:8000"

def req(method, path, data=None, token=None, form=False):
    url = BASE + path
    headers = {}
    body = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if form:
        body = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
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
print("== LOGIN OK ==")

# Check servicios config
print("\n== SERVICIOS CONFIG ==")
sc = req("GET", "/api/servicios/config", token=token)
print(json.dumps(sc, indent=2, default=str)[:2000])

# Check servicios endpoints list
print("\n== SERVICIOS BUILDINGS ==")
sb = req("GET", "/api/servicios/edificios/1/config", token=token)
print(json.dumps(sb, indent=2, default=str)[:2000])

# Check existing pagos
print("\n== PAGOS EXISTENTES ==")
pag = req("GET", "/api/pagos", token=token)
if isinstance(pag, list):
    print(f"Total pagos: {len(pag)}")
    for p in pag[:3]:
        print(json.dumps(p, indent=2, default=str))
else:
    print(pag)

# Check existing expensas
print("\n== EXPENSAS ==")
exp = req("GET", "/api/expensas", token=token)
if isinstance(exp, list):
    print(f"Total expensas: {len(exp)}")
    for e in exp[:3]:
        print(json.dumps(e, indent=2, default=str))
else:
    print(exp)

# Check all units for building 1
print("\n== UNIDADES EDIFICIO 1 ==")
un = req("GET", "/api/edificios/1/unidades", token=token)
if isinstance(un, list):
    for u in un:
        print(f"  #{u['Id']}: {u['NombreUnidad']} | TieneMedidor={u['TieneMedidor']} | Habitantes={u['NumHabitantes']} | InquilinoId={u.get('InquilinoId')}")
