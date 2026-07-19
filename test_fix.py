import sys, json, urllib.request, urllib.parse

BASE = "http://localhost:8000"
TIMEOUT = 10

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
    # Prevent redirects on POST
    if method == "POST":
        import http
        class NoRedirect(http.client.HTTPHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        try:
            with opener.open(r, timeout=TIMEOUT) as resp:
                return resp.getcode(), json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, {"error": e.read().decode()}
        except Exception as e:
            return 0, {"error": str(e)}
    
    try:
        with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
            return resp.getcode(), json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode()}
    except Exception as e:
        return 0, {"error": str(e)}

login_data = urllib.parse.urlencode({"username": "MASTER", "password": "admin123"}).encode()
r = urllib.request.Request(BASE + "/api/auth/login", data=login_data, method="POST")
with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
    login = json.loads(resp.read())
token = login["access_token"]
print("== LOGIN OK ==\n")

# Test pendientes with estado filter
print("=== PENDIENTES (edificio=1, estado=pendiente) ===")
code, data = req("GET", "/api/pagos/pendientes?edificio_id=1&estado=pendiente", token=token)
print(f"Status: {code}")
if code == 200:
    print(f"Count: {len(data)}")
    for d in data:
        print(f"  #{d.get('Id')}: Tipo={d.get('ConceptoTipo')} | Unid={d.get('UnidadId')} | Monto={d.get('Monto')} | Estado={d.get('EstadoPago')}")
else:
    print(json.dumps(data, indent=2, default=str)[:1000])
    import sys
    sys.path.insert(0, r'C:\Users\juasi\AdministracionEdificios\edificios\backend')
    from database import fetch_all
    # Debug the SQL directly
    print("\n--- Direct SQL debug ---")
    try:
        rows = fetch_all("""
            SELECT * FROM (
                SELECT sc."Id", sc."UnidadId", 'servicio' as "ConceptoTipo", sl."Periodo",
                       sc."MontoCargado"::float8 as "Monto", NULL::date as "FechaVencimiento",
                       sc."EstadoPago", NULL::int as "DiasVencido",
                       u."NombreUnidad", COALESCE(p."NombreCompleto", '') as "Propietario"
                FROM "servicios_cargos" sc
                JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
                JOIN "unidades" u ON u."Id" = sc."UnidadId"
                LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
                WHERE sc."EstadoAuditoria" = TRUE
            ) t
            WHERE t."EstadoPago" = %s
        """, ('pendiente',))
        print(f"Rows: {len(rows)}")
        for r in rows:
            print(f"  #{r['Id']}: Estado={r['EstadoPago']} Monto={r['Monto']}")
    except Exception as e:
        print(f"Error: {e}")

# Test payment with trailing slash
print("\n=== PAY Cargo #5 with trailing slash ===")
pay_data = {
    "unidad_id": 1,
    "concepto_tipo": "servicios_basicos",
    "concepto_detalle_id": 5,
    "monto_pagado": 1411.76,
    "metodo_pago": "transferencia",
    "fecha_pago": "2026-06-02"
}
code, data = req("POST", "/api/pagos/", data=pay_data, token=token)
print(f"Status: {code}")
if code == 201:
    print(json.dumps(data, indent=2, default=str))
else:
    print(json.dumps(data, indent=2, default=str)[:1500])

# Verify estado changed
print("\n=== VERIFY Cargo #5 after payment ===")
code, data = req("GET", "/api/servicios/lecturas/2/cargos", token=token)
if code == 200:
    for c in data:
        if c['Id'] in (5, 6, 7, 8):
            print(f"  #{c['Id']}: Unidad={c.get('NombreUnidad')} | Monto={c.get('MontoCargado')} | Estado={c.get('EstadoPago')} | PagoId={c.get('PagoId')}")
