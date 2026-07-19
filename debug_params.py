import sys
sys.path.insert(0, r'C:\Users\juasi\AdministracionEdificios\edificios\backend')
from database import fetch_all

# Try the exact SQL with inner + outer params
sql = """
SELECT * FROM (
    SELECT sc."Id", sc."UnidadId", 'servicio' as "ConceptoTipo", sl."Periodo",
           sc."MontoCargado" as "Monto", NULL::date as "FechaVencimiento",
           sc."EstadoPago", NULL::int as "DiasVencido",
           u."NombreUnidad", COALESCE(p."NombreCompleto", '') as "Propietario"
    FROM "servicios_cargos" sc
    JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
    JOIN "unidades" u ON u."Id" = sc."UnidadId"
    LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
    WHERE sc."EstadoAuditoria" = TRUE
      AND u."EdificioId" = %s
) t
WHERE t."EstadoPago" = %s
"""
try:
    rows = fetch_all(sql, (1, 'pendiente'))
    print(f"OK: {len(rows)} rows")
    for r in rows:
        print(f"  #{r['Id']}: Estado={r['EstadoPago']}")
except Exception as e:
    print(f"Error: {e}")
