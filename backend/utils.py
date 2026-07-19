# utils.py - Funciones utilitarias del sistema
from pathlib import Path
from datetime import datetime
from jose import JWTError, jwt
import os

BASE_DIR = Path(__file__).resolve().parent

def get_frontend_path() -> Path:
    """Obtener ruta absoluta al frontend"""
    from config import settings
    return settings.FRONTEND_ABSOLUTE_PATH

def redondear_monto(x: float) -> float:
    """Redondea al múltiplo de 0.10 más cercano (elimina centavos sueltos)"""
    return round(float(x) * 10) / 10

def format_currency(amount: float, currency: str = "Bs") -> str:
    """Formatear monto como moneda"""
    return f"{currency} {amount:,.2f}"

def generate_period_label(year: int, month: int) -> str:
    """Generar etiqueta de periodo YYYY-MM"""
    return f"{year:04d}-{month:02d}"

def parse_period_label(period: str) -> tuple[int, int]:
    """Parsear etiqueta de periodo a (año, mes)"""
    parts = period.split("-")
    return int(parts[0]), int(parts[1])

def ensure_directory(path: Path) -> Path:
    """Crear directorio si no existe"""
    path.mkdir(parents=True, exist_ok=True)
    return path

# Rutas de almacenamiento
RECIBOS_DIR = (Path(__file__).parent / "storage" / "recibos").resolve()
REPORTES_DIR = (Path(__file__).parent / "storage" / "reportes").resolve()

def init_storage():
    """Inicializar directorios de almacenamiento"""
    ensure_directory(RECIBOS_DIR)
    ensure_directory(REPORTES_DIR)

MODULOS_VALIDOS = {"expensas", "alquiler", "pagos", "reportes", "whatsapp"}

def validar_config_modulos(config: dict) -> tuple[bool, str]:
    """Validar que ConfigModulos tenga estructura esperada"""
    if not isinstance(config, dict):
        return False, "ConfigModulos debe ser un objeto"
    for key, value in config.items():
        if key not in MODULOS_VALIDOS:
            return False, f"Módulo desconocido: {key}. Válidos: {', '.join(sorted(MODULOS_VALIDOS))}"
        if not isinstance(value, bool):
            return False, f"El valor de '{key}' debe ser booleano"
    return True, ""

def get_current_user_from_token(token: str) -> dict | None:
    """Decodificar token JWT sin dependencia FastAPI (para uso en helpers manuales)"""
    from config import settings
    from database import fetch_one
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM], options={"verify_exp": False})
        username = payload.get("sub")
        user_id = payload.get("user_id")
        rol = payload.get("rol")
        if not username or not user_id:
            return None
        return {"id": user_id, "username": username, "rol": rol}
    except JWTError:
        return None

def _serialize_for_audit(data: dict) -> str | None:
    """Serializar dict a JSON convirtiendo tipos no serializables (datetime, Decimal, etc)"""
    import json
    from datetime import datetime, date
    from decimal import Decimal
    if not data:
        return None
    def converter(o):
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        if isinstance(o, Decimal):
            return float(o)
        raise TypeError(f"Object of type {type(o)} is not JSON serializable")
    return json.dumps(data, default=converter)

def log_auditoria(tabla: str, accion: str, usuario_id: int, username: str, registro_id: int,
                  datos_previos: dict = None, datos_nuevos: dict = None, ip: str = None):
    """Insertar registro en tabla auditoria_sistema"""
    from database import execute
    execute(
        """INSERT INTO "auditoria_sistema"
           ("UsuarioId", "Accion", "TablaAfectada", "RegistroId", "DatosPrevios", "DatosNuevos", "IpOrigen", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, TRUE, %s, NOW())""",
        (usuario_id, accion, tabla, registro_id,
         _serialize_for_audit(datos_previos),
         _serialize_for_audit(datos_nuevos),
         ip, username)
    )


# ==========================================
# FUNCIONES DE CÁLCULO DE EXPENSAS
# ==========================================

def _insertar_detalles(expensa_periodo_id: int, detalles: list, username: str):
    from database import execute
    for d in detalles:
        execute(
            """INSERT INTO "expensas_detalle_unidad"
               ("ExpensaPeriodoId", "UnidadId", "MontoCargado", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, TRUE, %s, NOW())""",
            (expensa_periodo_id, d["unidad_id"], d["monto"], username)
        )


def calcular_expensa_por_personas(expensa_config_id: int, expensa_periodo_id: int, periodo: str,
                                    monto_total: float, edificio_id: int, username: str) -> list:
    monto_total = float(monto_total)
    from database import fetch_all, fetch_one
    unidades = fetch_all(
        """SELECT u."Id", COALESCE(u."NumHabitantes", 0) as "Habitantes"
           FROM "unidades" u
           WHERE u."EdificioId" = %s AND u."ParticipaExpensas" = TRUE AND u."EstadoAuditoria" = TRUE""",
        (edificio_id,)
    )
    total_habitantes = sum(u["Habitantes"] for u in unidades)
    if total_habitantes == 0:
        raise ValueError("No hay habitantes registrados para realizar el cálculo por personas")

    detalles = []
    for u in unidades:
        cargo = redondear_monto((monto_total / total_habitantes) * u["Habitantes"])
        detalles.append({"unidad_id": u["Id"], "monto": cargo})

    _insertar_detalles(expensa_periodo_id, detalles, username)
    return detalles


def calcular_expensa_por_superficie(expensa_config_id: int, expensa_periodo_id: int, periodo: str,
                                      monto_total: float, edificio_id: int, username: str) -> list:
    monto_total = float(monto_total)
    from database import fetch_all
    unidades = fetch_all(
        """SELECT "Id", "M2"
           FROM "unidades"
           WHERE "EdificioId" = %s AND "ParticipaExpensas" = TRUE AND "EstadoAuditoria" = TRUE
             AND "M2" IS NOT NULL AND "M2" > 0""",
        (edificio_id,)
    )
    total_m2 = sum(u["M2"] for u in unidades)
    if total_m2 == 0:
        raise ValueError("No hay superficie registrada para realizar el cálculo por superficie")

    detalles = []
    for u in unidades:
        cargo = redondear_monto((monto_total / total_m2) * u["M2"])
        detalles.append({"unidad_id": u["Id"], "monto": cargo})

    _insertar_detalles(expensa_periodo_id, detalles, username)
    return detalles


def calcular_expensa_por_prorrateo(expensa_config_id: int, expensa_periodo_id: int, periodo: str,
                                    monto_total: float, edificio_id: int, username: str) -> list:
    monto_total = float(monto_total)
    from database import fetch_all
    unidades = fetch_all(
        """SELECT "Id" FROM "unidades"
           WHERE "EdificioId" = %s AND "ParticipaExpensas" = TRUE AND "EstadoAuditoria" = TRUE""",
        (edificio_id,)
    )
    if not unidades:
        raise ValueError("No hay unidades participantes para prorrateo")

    count = len(unidades)
    cargo_base = redondear_monto(monto_total / count)
    detalles = []
    for i, u in enumerate(unidades):
        cargo = cargo_base
        if i == 0:
            resto = redondear_monto(monto_total - cargo_base * count)
            cargo = redondear_monto(cargo_base + resto)
        detalles.append({"unidad_id": u["Id"], "monto": cargo})

    _insertar_detalles(expensa_periodo_id, detalles, username)
    return detalles


def calcular_expensa_por_consumo(expensa_config_id: int, expensa_periodo_id: int, periodo: str,
                                  monto_total: float, edificio_id: int, username: str) -> list:
    monto_total = float(monto_total)
    from database import fetch_all, fetch_one
    config = fetch_one(
        'SELECT "TipoServicio" FROM "expensas_config" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (expensa_config_id,)
    )
    tipo_servicio = config["TipoServicio"] if config else None

    if tipo_servicio == "luz":
        medidor_col = '"TieneMedidorLuz"'
    elif tipo_servicio == "gas":
        medidor_col = '"TieneMedidorGas"'
    else:
        medidor_col = '"TieneMedidorAgua"'

    unidades = fetch_all(
        f"""SELECT "Id" FROM "unidades"
           WHERE "EdificioId" = %s AND "ParticipaExpensas" = TRUE AND "EstadoAuditoria" = TRUE
             AND {medidor_col} = TRUE""",
        (edificio_id,)
    )
    if not unidades:
        raise ValueError("No hay unidades con medidor para realizar el cálculo por consumo")

    unidad_ids = [u["Id"] for u in unidades]
    placeholders = ",".join(["%s"] * len(unidad_ids))
    lecturas = fetch_all(
        f"""SELECT lm."UnidadId", lm."LecturaActual"
            FROM "lecturas_medidores" lm
            WHERE lm."UnidadId" IN ({placeholders})
              AND lm."ExpensaConfigId" = %s AND lm."Periodo" = %s
              AND lm."EstadoAuditoria" = TRUE""",
        tuple(unidad_ids) + (expensa_config_id, periodo)
    )
    lecturas_map = {l["UnidadId"]: l["LecturaActual"] for l in lecturas}

    for uid in unidad_ids:
        if uid not in lecturas_map:
            raise ValueError(f"La unidad {uid} no tiene lectura registrada para el periodo {periodo}")

    total_consumo_medido = sum(lecturas_map.values())
    if total_consumo_medido == 0:
        raise ValueError("El consumo total medido es cero. Verifique las lecturas.")

    diferencial = monto_total - total_consumo_medido
    if diferencial < 0:
        diferencial = 0

    detalles = []
    for uid in unidad_ids:
        consumo_unidad = lecturas_map[uid]
        pct = consumo_unidad / total_consumo_medido
        cargo = redondear_monto(consumo_unidad + (diferencial * pct))
        detalles.append({"unidad_id": uid, "monto": cargo})

    _insertar_detalles(expensa_periodo_id, detalles, username)
    return detalles


def calcular_expensa_por_consumo_servicio(expensa_config_id: int, expensa_periodo_id: int, periodo: str,
                                           monto_total: float, edificio_id: int, username: str) -> list:
    monto_total = float(monto_total)
    from database import fetch_all, fetch_one

    config = fetch_one(
        'SELECT "TipoServicio" FROM "expensas_config" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (expensa_config_id,)
    )
    if not config or not config.get("TipoServicio"):
        raise ValueError("La configuración de expensa no tiene TipoServicio definido")

    tipo_servicio = config["TipoServicio"]

    # Buscar la lectura de servicio más reciente para este edificio y tipo
    lectura = fetch_one(
        """SELECT "Id", "Periodo", "ConsumoTotal"
           FROM "servicios_lecturas"
           WHERE "EdificioId" = %s AND "TipoServicio" = %s AND "Periodo" = %s AND "EstadoAuditoria" = TRUE""",
        (edificio_id, tipo_servicio, periodo)
    )
    if not lectura:
        raise ValueError(f"No hay lectura de {tipo_servicio} para el periodo {periodo}")

    # Obtener consumos individuales de servicios_lecturas_unidad
    unidades_lectura = fetch_all(
        """SELECT slu."UnidadId", slu."LecturaAnterior", slu."LecturaActual",
                  u."NumHabitantes", COALESCE(u."M2", 0) as "M2"
           FROM "servicios_lecturas_unidad" slu
           JOIN "unidades" u ON u."Id" = slu."UnidadId"
           WHERE slu."LecturaId" = %s AND slu."EstadoAuditoria" = TRUE""",
        (lectura["Id"],)
    )

    unidades_con_consumo = []
    for u in unidades_lectura:
        if u["LecturaAnterior"] is not None and u["LecturaActual"] is not None:
            consumo = float(u["LecturaActual"]) - float(u["LecturaAnterior"])
            if consumo > 0:
                unidades_con_consumo.append({
                    "unidad_id": u["UnidadId"],
                    "consumo": consumo
                })

    if not unidades_con_consumo:
        raise ValueError(f"No hay lecturas individuales de {tipo_servicio} para el periodo {periodo}")

    total_consumo = sum(u["consumo"] for u in unidades_con_consumo)
    if total_consumo <= 0:
        raise ValueError("El consumo total es cero")

    detalles = []
    for u in unidades_con_consumo:
        cargo = redondear_monto((u["consumo"] / total_consumo) * monto_total)
        detalles.append({"unidad_id": u["unidad_id"], "monto": cargo})

    _insertar_detalles(expensa_periodo_id, detalles, username)
    return detalles


# ==========================================
# GENERACIÓN DE PDF (RECIBOS)
# ==========================================

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

def generar_recibo_pdf(datos_recibo: dict) -> str:
    """Renderizar Jinja2 → Chrome headless → PDF"""
    from jinja2 import Environment, FileSystemLoader
    import subprocess
    import tempfile

    template_dir = BASE_DIR / "templates"
    env = Environment(loader=FileSystemLoader(str(template_dir)))
    template = env.get_template("recibo_template.html")
    html_content = template.render(**datos_recibo)

    edificio_id = datos_recibo["edificio_id"]
    correlativo = datos_recibo["correlativo_num"]
    edificio_dir = RECIBOS_DIR / f"EDIFICIO_{edificio_id}"
    ensure_directory(edificio_dir)
    pdf_path = edificio_dir / f"REC-{edificio_id}-{correlativo}.pdf"

    with tempfile.NamedTemporaryFile(suffix='.html', delete=False, mode='w', encoding='utf-8') as f:
        f.write(html_content)
        html_path = f.name

    try:
        subprocess.run(
            [CHROME_PATH, '--headless', '--disable-gpu', f'--print-to-pdf={pdf_path}', html_path],
            check=True, capture_output=True, timeout=30
        )
    finally:
        Path(html_path).unlink(missing_ok=True)

    return str(pdf_path)


# ==========================================
# CÁLCULO DE MOROSIDAD
# ==========================================

def calcular_morosidad(edificio_id: int, fecha_corte: str, unidad_ids: list[int] = None) -> list[dict]:
    """Unidades con EstadoPago='pendiente' y fecha vencimiento < fecha_corte - dias_gracia"""
    from database import fetch_all, fetch_one

    # Read building config
    edf = fetch_one(
        'SELECT "DiasGracia", "DiaVencimiento" FROM "edificios" WHERE "Id" = %s',
        (edificio_id,)
    )
    dias_gracia = (edf["DiasGracia"] or 5) if edf else 5
    dia_venc = (edf["DiaVencimiento"] or 10) if edf else 10

    unidad_filter = ""
    uids = unidad_ids or []
    if uids:
        placeholders = ",".join(["%s"] * len(uids))
        unidad_filter = f' AND u."Id" IN ({placeholders})'
    params = [edificio_id, fecha_corte] + uids + [edificio_id, fecha_corte] + uids + [edificio_id, fecha_corte] + uids

    # Build vencimiento SQL using DiaVencimiento from DB
    venc_sql = f"""LEAST(
            DATE(ep."Periodo" || '-01') + INTERVAL '{dia_venc - 1} days',
            DATE_TRUNC('MONTH', DATE(ep."Periodo" || '-01')) + INTERVAL '1 MONTH - 1 DAY'
        )::DATE"""

    venc_sql_ce = f"""LEAST(
            DATE(ce."PeriodoAplicacion" || '-01') + INTERVAL '{dia_venc - 1} days',
            DATE_TRUNC('MONTH', DATE(ce."PeriodoAplicacion" || '-01')) + INTERVAL '1 MONTH - 1 DAY'
        )::DATE"""

    venc_sql_sv = f"""LEAST(
            DATE(sl."Periodo" || '-01') + INTERVAL '{dia_venc - 1} days',
            DATE_TRUNC('MONTH', DATE(sl."Periodo" || '-01')) + INTERVAL '1 MONTH - 1 DAY'
        )::DATE"""

    try:
        rows = fetch_all(
            f"""                SELECT u."Id" as "UnidadId", u."Tipo" as "UnidadTipo", u."NombreUnidad" as "NombreUnidad",
                       COALESCE(p."NombreCompleto", 'Desconocido') as "Propietario",
                       e."Nombre" as "EdificioNombre",
                       edu."MontoCargado" as "Monto", ep."Periodo",
                       'expensa' as "TipoDeuda",
                       {venc_sql} as "FechaVencimiento"
                FROM "expensas_detalle_unidad" edu
                JOIN "unidades" u ON u."Id" = edu."UnidadId" AND u."EstadoAuditoria" = TRUE
                JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
                JOIN "edificios" e ON e."Id" = u."EdificioId"
                LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
                WHERE u."EdificioId" = %s
                  AND edu."EstadoPago" = 'pendiente'
                  AND edu."EstadoAuditoria" = TRUE
                  AND ep."EstadoAuditoria" = TRUE
                  AND {venc_sql} < %s::DATE - INTERVAL '{dias_gracia} days'
                  {unidad_filter}
                UNION ALL
                SELECT u."Id" as "UnidadId", u."Tipo" as "UnidadTipo", u."NombreUnidad" as "NombreUnidad",
                       COALESCE(p."NombreCompleto", 'Desconocido') as "Propietario",
                       e."Nombre" as "EdificioNombre",
                       ce."Monto" as "Monto", ce."PeriodoAplicacion" as "Periodo",
                       'cargo_extra' as "TipoDeuda",
                       {venc_sql_ce} as "FechaVencimiento"
                FROM "cargos_extra_unidad" ceu
                JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
                JOIN "unidades" u ON u."Id" = ceu."UnidadId" AND u."EstadoAuditoria" = TRUE
                JOIN "edificios" e ON e."Id" = u."EdificioId"
                LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
                WHERE u."EdificioId" = %s
                  AND ceu."EstadoPago" = 'pendiente'
                  AND ceu."EstadoAuditoria" = TRUE
                  AND ce."EstadoAuditoria" = TRUE
                  AND {venc_sql_ce} < %s::DATE - INTERVAL '{dias_gracia} days'
                  {unidad_filter}
                UNION ALL
                SELECT u."Id" as "UnidadId", u."Tipo" as "UnidadTipo", u."NombreUnidad" as "NombreUnidad",
                       COALESCE(p."NombreCompleto", 'Desconocido') as "Propietario",
                       e."Nombre" as "EdificioNombre",
                       sc."MontoCargado" as "Monto", sl."Periodo",
                       'servicio' as "TipoDeuda",
                       {venc_sql_sv} as "FechaVencimiento"
                FROM "servicios_cargos" sc
                JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
                JOIN "unidades" u ON u."Id" = sc."UnidadId" AND u."EstadoAuditoria" = TRUE
                JOIN "edificios" e ON e."Id" = u."EdificioId"
                LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
                WHERE u."EdificioId" = %s
                  AND sc."EstadoPago" = 'pendiente'
                  AND sc."EstadoAuditoria" = TRUE
                  AND {venc_sql_sv} < %s::DATE - INTERVAL '{dias_gracia} days'
                  {unidad_filter}
                ORDER BY "Propietario", "Periodo" """,
            tuple(params)
        )
        for r in rows:
            if "Monto" in r and r["Monto"] is not None:
                r["Monto"] = float(r["Monto"])
        return rows
    except Exception:
        return []


# ==========================================
# EXPORTACIÓN CSV
# ==========================================

def exportar_csv(data: list[dict], nombre_archivo: str) -> str:
    """Generar CSV en storage/reportes/ usando módulo csv nativo, retornar ruta"""
    import csv
    from decimal import Decimal
    try:
        ensure_directory(REPORTES_DIR)
        filepath = REPORTES_DIR / nombre_archivo
        with open(filepath, 'w', newline='', encoding='utf-8') as f:
            if data:
                writer = csv.DictWriter(f, fieldnames=list(data[0].keys()))
                writer.writeheader()
                for row in data:
                    clean = {k: (float(v) if isinstance(v, Decimal) else v) for k, v in row.items()}
                    writer.writerow(clean)
        return str(filepath)
    except Exception as e:
        raise RuntimeError(f"Error al exportar CSV: {e}")