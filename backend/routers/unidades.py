import logging
import traceback
from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from database import fetch_one, fetch_all, execute, get_db_cursor
from auth import get_current_user, get_password_hash
from utils import log_auditoria
from schemas import UnidadCreate, UnidadUpdate, ToggleParticipaExpensas, CreacionCompletaRequest, SubUnidadData, PropietarioCreate, CreacionUsuarioWizard

logger = logging.getLogger(__name__)

router = APIRouter()

TIPOS_VALIDOS = ("baulera", "parqueo", "departamento", "local")
ESTADOS_VALIDOS = ("disponible", "ocupada", "en_mora", "mantenimiento")


def _get_unidad_or_404(unidad_id: int):
    unidad = fetch_one(
        '''SELECT "Id", "EdificioId", "PropietarioId", "InquilinoId", "NombreUnidad", "Tipo", "M2", "NumHabitantes",
                  "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas", "ParticipaExpensas", "Estado", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria"
           FROM "unidades" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE''',
        (unidad_id,)
    )
    if not unidad:
        raise HTTPException(status_code=404, detail="Unidad no encontrada")
    return unidad


def _get_propietario_or_404(propietario_id: int):
    prop = fetch_one(
        'SELECT "Id", "NombreCompleto" FROM "propietarios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (propietario_id,)
    )
    if not prop:
        raise HTTPException(status_code=400, detail=f"Propietario con Id {propietario_id} no encontrado o inactivo")
    return prop


def _check_edificio_exists(edificio_id: int):
    ed = fetch_one(
        'SELECT "Id" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    if not ed:
        raise HTTPException(status_code=400, detail=f"Edificio con Id {edificio_id} no encontrado")


def _check_edificio_acceso(edificio_id: int, user: dict):
    if user["rol"] == "master":
        return True
    user_record = fetch_one(
        'SELECT "EdificiosAcceso" FROM "usuarios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (user["id"],)
    )
    if user_record and user_record.get("EdificiosAcceso"):
        if edificio_id not in user_record["EdificiosAcceso"]:
            raise HTTPException(status_code=403, detail="No tiene acceso a este edificio")
    return True


def _tiene_expensas_activas(edificio_id: int) -> bool:
    config = fetch_one(
        'SELECT COUNT(*) as cnt FROM "expensas_config" WHERE "EdificioId" = %s AND "Activo" = TRUE AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    return config and config["cnt"] > 0


def _validar_medidores_contra_servicios(edificio_id: int, tiene_agua: bool, tiene_luz: bool, tiene_gas: bool):
    edificio = fetch_one(
        'SELECT "ServiciosConfig" FROM "edificios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (edificio_id,)
    )
    if not edificio:
        raise HTTPException(status_code=404, detail="Edificio no encontrado")
    servicios_config = edificio.get("ServiciosConfig") or {}
    if tiene_agua and not servicios_config.get("agua", {}).get("activo", True):
        raise HTTPException(status_code=400, detail="El servicio de agua no está activo en este edificio")
    if tiene_luz and not servicios_config.get("luz", {}).get("activo", True):
        raise HTTPException(status_code=400, detail="El servicio de luz no está activo en este edificio")
    if tiene_gas and not servicios_config.get("gas", {}).get("activo", True):
        raise HTTPException(status_code=400, detail="El servicio de gas no está activo en este edificio")


def _enriquecer(unidad: dict) -> dict:
    result = dict(unidad)
    if unidad.get("PropietarioId"):
        prop = fetch_one(
            'SELECT "NombreCompleto", "CiNit", "Contacto", "Email" FROM "propietarios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
            (unidad["PropietarioId"],)
        )
        result["Propietario"] = prop["NombreCompleto"] if prop else "Desconocido"
    else:
        result["Propietario"] = None

    if unidad.get("InquilinoId"):
        inq = fetch_one(
            'SELECT "NombreCompleto" FROM "inquilinos" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
            (unidad["InquilinoId"],)
        )
        result["Inquilino"] = inq["NombreCompleto"] if inq else None
    else:
        result["Inquilino"] = None
    return result


@router.get("/")
async def list_unidades(
    edificio_id: int = Query(None),
    propietario_id: int = Query(None),
    tipo: str = Query(None),
    estado: str = Query(None),
    user: dict = Depends(get_current_user)
):
    conditions = ['u."EstadoAuditoria" = TRUE']
    params = []

    if edificio_id:
        _check_edificio_exists(edificio_id)
        _check_edificio_acceso(edificio_id, user)
        conditions.append('u."EdificioId" = %s')
        params.append(edificio_id)

    if propietario_id:
        conditions.append('u."PropietarioId" = %s')
        params.append(propietario_id)

    if tipo:
        if tipo not in TIPOS_VALIDOS:
            raise HTTPException(status_code=400, detail=f"Tipo inválido. Válidos: {', '.join(TIPOS_VALIDOS)}")
        conditions.append('u."Tipo" = %s')
        params.append(tipo)

    if estado:
        if estado not in ESTADOS_VALIDOS:
            raise HTTPException(status_code=400, detail=f"Estado inválido. Válidos: {', '.join(ESTADOS_VALIDOS)}")
        conditions.append('u."Estado" = %s')
        params.append(estado)

    if not edificio_id:
        if user["rol"] == "master":
            pass
        elif user["rol"] == "administrador":
            user_rec = fetch_one(
                'SELECT "EdificiosAcceso" FROM "usuarios" WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
                (user["id"],)
            )
            accesos = user_rec.get("EdificiosAcceso") if user_rec else []
            if accesos:
                placeholders = ",".join(["%s"] * len(accesos))
                conditions.append(f'u."EdificioId" IN ({placeholders})')
                params.extend(accesos)

    # Filtro por rol propietario/inquilino (se aplica SIEMPRE, incluso con edificio_id)
    if user["rol"] == "propietario":
        prop = fetch_one(
            'SELECT "Id" FROM "propietarios" WHERE "UsuarioSistemaId" = %s AND "EstadoAuditoria" = TRUE',
            (user["id"],)
        )
        if not prop:
            prop = fetch_one(
                """SELECT "Id" FROM "propietarios"
                   WHERE REPLACE("NombreCompleto", ' ', '') ILIKE %s
                   AND "EstadoAuditoria" = TRUE""",
                (f"%{user['username']}%",)
            )
        if prop:
            conditions.append('u."PropietarioId" = %s')
            params.append(prop["Id"])
        else:
            return []
    elif user["rol"] == "inquilino":
        inq = fetch_one(
            'SELECT "Id" FROM "inquilinos" WHERE "UsuarioSistemaId" = %s AND "EstadoAuditoria" = TRUE',
            (user["id"],)
        )
        if not inq:
            inq = fetch_one(
                """SELECT "Id" FROM "inquilinos"
                   WHERE REPLACE("NombreCompleto", ' ', '') ILIKE %s
                   AND "EstadoAuditoria" = TRUE""",
                (f"%{user['username']}%",)
            )
        if inq:
            conditions.append('u."InquilinoId" = %s')
            params.append(inq["Id"])
        else:
            return []

    where = " AND ".join(conditions)
    query = f"""
         SELECT u."Id", u."EdificioId", u."PropietarioId", u."InquilinoId", u."NombreUnidad", u."Tipo", u."M2",
               u."NumHabitantes", u."TieneMedidorAgua", u."TieneMedidorLuz", u."TieneMedidorGas", u."ParticipaExpensas", u."Estado", u."FechaAuditoria",
               u."ComboId",
               p."NombreCompleto" AS "PropietarioNombre",
               i_d."NombreCompleto" AS "Inquilino",
               COALESCE(i_d."Contacto", p."Contacto", '') AS "Contacto"
        FROM "unidades" u
        LEFT JOIN "propietarios" p ON p."Id" = u."PropietarioId" AND p."EstadoAuditoria" = TRUE
        LEFT JOIN "inquilinos" i_d ON i_d."Id" = u."InquilinoId" AND i_d."EstadoAuditoria" = TRUE
        WHERE {where}
        ORDER BY u."Id"
    """
    return fetch_all(query, tuple(params) if params else None)


@router.get("/combos")
async def list_combos(edificio_id: int = Query(None), user: dict = Depends(get_current_user)):
    if not edificio_id:
        if user["rol"] == "propietario":
            prop = fetch_one('SELECT "Id" FROM "propietarios" WHERE "UsuarioSistemaId" = %s AND "EstadoAuditoria" = TRUE', (user["id"],))
            if prop:
                unis = fetch_all('SELECT DISTINCT "EdificioId" FROM "unidades" WHERE "PropietarioId" = %s AND "EstadoAuditoria" = TRUE', (prop["Id"],))
                edificio_id = unis[0]["EdificioId"] if unis else None
        if not edificio_id:
            return []
    _check_edificio_acceso(edificio_id, user) if user["rol"] != "master" else None

    combos = fetch_all(
        """SELECT DISTINCT u."ComboId",
                  (SELECT "NombreUnidad" FROM "unidades" WHERE "Id" = u."ComboId" AND "EstadoAuditoria" = TRUE) as "NombreCombo",
                  (SELECT "Tipo" FROM "unidades" WHERE "Id" = u."ComboId" AND "EstadoAuditoria" = TRUE) as "TipoCombo"
           FROM "unidades" u
           WHERE u."EdificioId" = %s AND u."ComboId" IS NOT NULL AND u."EstadoAuditoria" = TRUE
           ORDER BY u."ComboId" """,
        (edificio_id,)
    )
    result = []
    for c in combos:
        unidades = fetch_all(
            'SELECT "Id", "NombreUnidad", "Tipo" FROM "unidades" WHERE "ComboId" = %s AND "EstadoAuditoria" = TRUE ORDER BY "Id"',
            (c["ComboId"],)
        )
        result.append({
            "combo_id": c["ComboId"],
            "nombre": c["NombreCombo"] or f"Combo #{c['ComboId']}",
            "tipo": c["TipoCombo"],
            "unidades": [{"id": u["Id"], "nombre": u["NombreUnidad"] or f"#{u['Id']}", "tipo": u["Tipo"]} for u in unidades]
        })
    return result


@router.get("/{unidad_id}")
async def get_unidad(unidad_id: int, user: dict = Depends(get_current_user)):
    unidad = _get_unidad_or_404(unidad_id)
    _check_edificio_acceso(unidad["EdificioId"], user)
    return _enriquecer(unidad)


@router.get("/{unidad_id}/combo-deudas")
async def get_combo_deudas(unidad_id: int, user: dict = Depends(get_current_user)):
    unidad = _get_unidad_or_404(unidad_id)
    _check_edificio_acceso(unidad["EdificioId"], user)

    combo_id = unidad.get("ComboId")
    if not combo_id:
        return {"combo_id": None, "combo_units": [], "total_deuda": 0}

    cu_rows = fetch_all(
        'SELECT "Id", "Tipo", "NombreUnidad" FROM "unidades" WHERE "ComboId" = %s AND "Id" != %s AND "EstadoAuditoria" = TRUE',
        (combo_id, unidad_id)
    )

    items = []
    for cu in cu_rows:
        # Expensas pendientes
        exp_rows = fetch_all(
            """SELECT edu."Id", edu."MontoCargado", ep."Periodo", ec."Nombre"
               FROM "expensas_detalle_unidad" edu
               JOIN "expensas_periodo" ep ON ep."Id" = edu."ExpensaPeriodoId"
               JOIN "expensas_config" ec ON ec."Id" = ep."ExpensaConfigId"
               WHERE edu."UnidadId" = %s AND edu."EstadoPago" = 'pendiente' AND edu."EstadoAuditoria" = TRUE""",
            (cu["Id"],)
        )
        for r in exp_rows:
            items.append({
                "unidad_id": cu["Id"],
                "unidad_nombre": cu["NombreUnidad"] or f"{cu['Tipo']} #{cu['Id']}",
                "tipo": "expensa",
                "detalle_id": r["Id"],
                "monto": float(r["MontoCargado"]),
                "concepto": r["Nombre"],
                "periodo": r["Periodo"]
            })

        # Cargos extra pendientes
        ce_rows = fetch_all(
            """SELECT ceu."Id", ce."Concepto", ce."Monto", ce."PeriodoAplicacion"
               FROM "cargos_extra_unidad" ceu
               JOIN "cargos_extraordinarios" ce ON ce."Id" = ceu."CargoId"
               WHERE ceu."UnidadId" = %s AND ceu."EstadoPago" = 'pendiente' AND ceu."EstadoAuditoria" = TRUE""",
            (cu["Id"],)
        )
        for r in ce_rows:
            items.append({
                "unidad_id": cu["Id"],
                "unidad_nombre": cu["NombreUnidad"] or f"{cu['Tipo']} #{cu['Id']}",
                "tipo": "cargo_extra",
                "detalle_id": r["Id"],
                "monto": float(r["Monto"]),
                "concepto": r["Concepto"],
                "periodo": r["PeriodoAplicacion"]
            })

        # Servicios pendientes
        sc_rows = fetch_all(
            """SELECT sc."Id", sc."MontoCargado", sl."Periodo", sl."TipoServicio"
               FROM "servicios_cargos" sc
               JOIN "servicios_lecturas" sl ON sl."Id" = sc."LecturaId"
               WHERE sc."UnidadId" = %s AND sc."EstadoPago" = 'pendiente' AND sc."EstadoAuditoria" = TRUE""",
            (cu["Id"],)
        )
        for r in sc_rows:
            items.append({
                "unidad_id": cu["Id"],
                "unidad_nombre": cu["NombreUnidad"] or f"{cu['Tipo']} #{cu['Id']}",
                "tipo": "servicios_basicos",
                "detalle_id": r["Id"],
                "monto": float(r["MontoCargado"]),
                "concepto": f"Servicio {r['TipoServicio']} - {r['Periodo']}",
                "periodo": r["Periodo"]
            })

    total = sum(i["monto"] for i in items)
    return {"combo_id": combo_id, "combo_units": items, "total_deuda": total}


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_unidad(data: UnidadCreate, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    _check_edificio_exists(data.EdificioId)
    _check_edificio_acceso(data.EdificioId, user)
    _validar_medidores_contra_servicios(data.EdificioId, data.TieneMedidorAgua, data.TieneMedidorLuz, data.TieneMedidorGas)
    if data.PropietarioId is not None:
        _get_propietario_or_404(data.PropietarioId)

    new_id = execute(
        """INSERT INTO "unidades" ("EdificioId", "PropietarioId", "InquilinoId", "NombreUnidad", "Tipo", "M2", "NumHabitantes", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas", "ParticipaExpensas", "Estado", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
        (data.EdificioId, data.PropietarioId, data.InquilinoId, data.NombreUnidad, data.Tipo, data.M2, data.NumHabitantes, data.TieneMedidorAgua, data.TieneMedidorLuz, data.TieneMedidorGas, data.ParticipaExpensas, data.Estado, user["username"]),
        return_id=True
    )

    if not new_id:
        raise HTTPException(status_code=500, detail="Error al crear unidad")

    ip = request.client.host if request.client else None
    log_auditoria("unidades", "CREATE", user["id"], user["username"], new_id, datos_nuevos=data.dict(), ip=ip)

    result = _enriquecer(_get_unidad_or_404(new_id))
    if _tiene_expensas_activas(data.EdificioId) and data.ParticipaExpensas is True:
        result["advertencia"] = "El edificio tiene expensas activas. Verifique ParticipaExpensas."
    return result


@router.put("/{unidad_id}")
async def update_unidad(unidad_id: int, data: UnidadUpdate, request: Request, user: dict = Depends(get_current_user)):
    old = _get_unidad_or_404(unidad_id)

    if user["rol"] not in ("master", "administrador"):
        if user["rol"] == "propietario":
            prop = fetch_one(
                'SELECT "Id" FROM "propietarios" WHERE "UsuarioSistemaId" = %s AND "EstadoAuditoria" = TRUE',
                (user["id"],)
            )
            if not prop or prop["Id"] != old["PropietarioId"]:
                raise HTTPException(status_code=403, detail="Solo puede editar sus propias unidades")
        else:
            raise HTTPException(status_code=403, detail="Permiso denegado")

    _check_edificio_acceso(old["EdificioId"], user)
    _validar_medidores_contra_servicios(
        old["EdificioId"],
        data.TieneMedidorAgua if data.TieneMedidorAgua is not None else old["TieneMedidorAgua"],
        data.TieneMedidorLuz if data.TieneMedidorLuz is not None else old["TieneMedidorLuz"],
        data.TieneMedidorGas if data.TieneMedidorGas is not None else old["TieneMedidorGas"],
    )

    fields = []
    params = []

    if data.PropietarioId is not None:
        _get_propietario_or_404(data.PropietarioId)
        fields.append('"PropietarioId" = %s')
        params.append(data.PropietarioId)

    if data.propietario_nuevo:
        usuario_prop_id = None
        if data.usuario_propietario:
            u_p = data.usuario_propietario
            existing = fetch_one('SELECT "Id" FROM "usuarios" WHERE "Username" = %s AND "EstadoAuditoria" = TRUE', (u_p.username,))
            if existing:
                raise HTTPException(status_code=400, detail=f"El usuario '{u_p.username}' ya existe")
            rol_row = fetch_one('SELECT "Id" FROM "roles" WHERE "Nombre" = %s AND "EstadoAuditoria" = TRUE', ("propietario",))
            if not rol_row:
                raise HTTPException(status_code=500, detail="Rol 'propietario' no encontrado")
            pwd_hash = get_password_hash(u_p.password)
            usuario_prop_id = execute(
                """INSERT INTO "usuarios" ("RolId", "Username", "PasswordHash", "EdificiosAcceso",
                   "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                (rol_row["Id"], u_p.username, pwd_hash, [old["EdificioId"]], user["username"]),
                return_id=True
            )
        new_prop_id = execute(
            """INSERT INTO "propietarios" ("NombreCompleto", "CiNit", "Contacto", "Email",
               "UsuarioSistemaId", "EdificioId", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
            (data.propietario_nuevo.NombreCompleto, data.propietario_nuevo.CiNit or None,
             data.propietario_nuevo.Contacto or None, data.propietario_nuevo.Email or None,
             usuario_prop_id, old["EdificioId"], user["username"]),
            return_id=True
        )
        fields.append('"PropietarioId" = %s')
        params.append(new_prop_id)

    if data.InquilinoId is not None:
        if old.get("InquilinoId") is not None and old["InquilinoId"] != data.InquilinoId:
            raise HTTPException(status_code=409, detail="La unidad ya tiene un inquilino asignado. Desasigne el actual primero.")
        fields.append('"InquilinoId" = %s')
        params.append(data.InquilinoId)

    if data.NombreUnidad is not None:
        fields.append('"NombreUnidad" = %s')
        params.append(data.NombreUnidad)

    if data.Tipo is not None:
        fields.append('"Tipo" = %s')
        params.append(data.Tipo)

    if data.M2 is not None:
        fields.append('"M2" = %s')
        params.append(data.M2)

    if data.NumHabitantes is not None:
        fields.append('"NumHabitantes" = %s')
        params.append(data.NumHabitantes)

    if data.TieneMedidorAgua is not None:
        fields.append('"TieneMedidorAgua" = %s')
        params.append(data.TieneMedidorAgua)
    if data.TieneMedidorLuz is not None:
        fields.append('"TieneMedidorLuz" = %s')
        params.append(data.TieneMedidorLuz)
    if data.TieneMedidorGas is not None:
        fields.append('"TieneMedidorGas" = %s')
        params.append(data.TieneMedidorGas)

    if data.ParticipaExpensas is not None:
        fields.append('"ParticipaExpensas" = %s')
        params.append(data.ParticipaExpensas)

    if data.Estado is not None:
        fields.append('"Estado" = %s')
        params.append(data.Estado)

    if not fields:
        raise HTTPException(status_code=400, detail="No hay campos para actualizar")

    fields.append('"UsuarioAuditoria" = %s')
    params.append(user["username"])
    fields.append('"FechaAuditoria" = NOW()')

    query = f'UPDATE "unidades" SET {", ".join(fields)} WHERE "Id" = %s AND "EstadoAuditoria" = TRUE'
    params.append(unidad_id)
    execute(query, tuple(params))

    ip = request.client.host if request.client else None
    log_auditoria("unidades", "UPDATE", user["id"], user["username"], unidad_id,
                  datos_previos=old, datos_nuevos=data.dict(exclude_none=True), ip=ip)

    return _enriquecer(_get_unidad_or_404(unidad_id))


@router.delete("/{unidad_id}")
async def delete_unidad(unidad_id: int, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    old = _get_unidad_or_404(unidad_id)
    _check_edificio_acceso(old["EdificioId"], user)

    execute(
        'UPDATE "unidades" SET "EstadoAuditoria" = FALSE, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (user["username"], unidad_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("unidades", "DELETE", user["id"], user["username"], unidad_id, datos_previos=old, ip=ip)
    return {"message": "Unidad eliminada correctamente", "id": unidad_id}


@router.post("/crear-completo", status_code=status.HTTP_201_CREATED)
async def crear_unidad_completa(data: CreacionCompletaRequest, request: Request, user: dict = Depends(get_current_user)):
    try:
        return await _crear_unidad_completa(data, request, user)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Error en crear_unidad_completa: %s\n%s", e, traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error interno: {str(e)}")

async def _crear_unidad_completa(data: CreacionCompletaRequest, request: Request, user: dict):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    _check_edificio_exists(data.edificio_id)
    _check_edificio_acceso(data.edificio_id, user)
    _validar_medidores_contra_servicios(
        data.edificio_id,
        data.unidad.TieneMedidorAgua, data.unidad.TieneMedidorLuz, data.unidad.TieneMedidorGas,
    )
    if data.tiene_baulera and data.datos_baulera:
        bm = data.datos_baulera.unidad
        _validar_medidores_contra_servicios(data.edificio_id, bm.TieneMedidorAgua, bm.TieneMedidorLuz, bm.TieneMedidorGas)
    if data.tiene_parqueo and data.datos_parqueo:
        pm = data.datos_parqueo.unidad
        _validar_medidores_contra_servicios(data.edificio_id, pm.TieneMedidorAgua, pm.TieneMedidorLuz, pm.TieneMedidorGas)
    if data.tiene_local and data.datos_local:
        lm = data.datos_local.unidad
        _validar_medidores_contra_servicios(data.edificio_id, lm.TieneMedidorAgua, lm.TieneMedidorLuz, lm.TieneMedidorGas)
    ip = request.client.host if request.client else None
    rol_nombre = user["username"]

    def _crear_inquilino_para_unidad(cur, parent_data, sub: SubUnidadData, unidad_id: int, audit_user: str, tipo_sub: str, main_inquilino_id=None):
        """Create inquilino for a sub-unit (baulera/parqueo/local)."""
        if sub.mismo_inquilino_ppal and main_inquilino_id:
            cur.execute(
                'UPDATE "unidades" SET "Estado" = \'ocupada\', "InquilinoId" = %s WHERE "Id" = %s',
                (main_inquilino_id, unidad_id)
            )
            return
        if sub.inquilino_existente_id:
            cur.execute(
                'UPDATE "unidades" SET "Estado" = \'ocupada\', "InquilinoId" = %s WHERE "Id" = %s',
                (sub.inquilino_existente_id, unidad_id)
            )
            return
        if not sub.inquilino_nuevo:
            return
        usuario_inq_id = None
        if sub.usuario_inquilino:
            u_i = sub.usuario_inquilino
            cur.execute('SELECT "Id" FROM "usuarios" WHERE "Username" = %s', (u_i.username,))
            if cur.fetchone():
                raise HTTPException(status_code=400, detail=f"El usuario '{u_i.username}' ya existe")
            cur.execute('SELECT "Id" FROM "roles" WHERE "Nombre" = %s AND "EstadoAuditoria" = TRUE', ("inquilino",))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=500, detail="Rol 'inquilino' no encontrado")
            pwd = get_password_hash(u_i.password)
            cur.execute(
                """INSERT INTO "usuarios" ("RolId", "Username", "PasswordHash", "EdificiosAcceso",
                   "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                (r["Id"], u_i.username, pwd,
                 [parent_data.edificio_id], audit_user)
            )
            usuario_inq_id = cur.fetchone()["Id"]
        elif sub.usuario_inquilino_existente_id:
            usuario_inq_id = sub.usuario_inquilino_existente_id

        cur.execute(
            """INSERT INTO "inquilinos" ("NombreCompleto", "CiNit", "Contacto", "Email",
               "UsuarioSistemaId", "EdificioId", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
            (sub.inquilino_nuevo.NombreCompleto, sub.inquilino_nuevo.CiNit or None,
             sub.inquilino_nuevo.Contacto or None, sub.inquilino_nuevo.Email or None,
             usuario_inq_id, parent_data.edificio_id, audit_user)
        )
        inq_id = cur.fetchone()["Id"]
        cur.execute(
            'UPDATE "unidades" SET "Estado" = \'ocupada\', "InquilinoId" = %s WHERE "Id" = %s',
            (inq_id, unidad_id)
        )

    with get_db_cursor(commit=True) as cur:
        # --- Step 1: Create owner user if needed ---
        usuario_prop_id = None
        if data.usuario_propietario:
            username = data.usuario_propietario.username
            cur.execute('SELECT "Id" FROM "usuarios" WHERE "Username" = %s', (username,))
            if cur.fetchone():
                raise HTTPException(status_code=400, detail=f"El usuario '{username}' ya existe")
            cur.execute(
                'SELECT "Id" FROM "roles" WHERE "Nombre" = %s AND "EstadoAuditoria" = TRUE',
                ("propietario",)
            )
            rol_row = cur.fetchone()
            if not rol_row:
                raise HTTPException(status_code=500, detail="Rol 'propietario' no encontrado")
            rol_id = rol_row["Id"]
            pwd_hash = get_password_hash(data.usuario_propietario.password)
            cur.execute(
                """INSERT INTO "usuarios" ("RolId", "Username", "PasswordHash", "EdificiosAcceso",
                   "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                (rol_id, username, pwd_hash,
                 [data.edificio_id], rol_nombre)
            )
            usuario_prop_id = cur.fetchone()["Id"]

        # --- Step 2: Create or get owner ---
        propietario_id = data.propietario_existente_id
        if not propietario_id and data.propietario_nuevo:
            cur.execute(
                """INSERT INTO "propietarios" ("NombreCompleto", "CiNit", "Contacto", "Email",
                   "UsuarioSistemaId", "EdificioId", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                (data.propietario_nuevo.NombreCompleto, data.propietario_nuevo.CiNit or None,
                 data.propietario_nuevo.Contacto or None, data.propietario_nuevo.Email or None,
                 usuario_prop_id, data.edificio_id, rol_nombre)
            )
            propietario_id = cur.fetchone()["Id"]

        # --- Step 3: Create the main unit ---
        cur.execute(
            """INSERT INTO "unidades" ("EdificioId", "PropietarioId", "NombreUnidad", "Tipo", "M2",
               "NumHabitantes", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas", "ParticipaExpensas", "Estado", "EstadoAuditoria",
               "UsuarioAuditoria", "FechaAuditoria")
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
            (data.edificio_id, propietario_id, data.unidad.NombreUnidad, data.unidad.Tipo,
             data.unidad.M2, data.unidad.NumHabitantes,
             data.unidad.TieneMedidorAgua, data.unidad.TieneMedidorLuz, data.unidad.TieneMedidorGas,
             data.unidad.ParticipaExpensas, data.unidad.Estado, rol_nombre)
        )
        main_unidad_id = cur.fetchone()["Id"]
        combo_id = main_unidad_id if (data.tiene_baulera or data.tiene_parqueo or data.tiene_local) else None

        if combo_id:
            cur.execute(
                'UPDATE "unidades" SET "ComboId" = %s WHERE "Id" = %s',
                (combo_id, main_unidad_id)
            )

        # --- Step 4: Create tenant for main unit ---
        inquilino_id = None
        if data.tiene_inquilino:
            if data.inquilino_existente_id:
                inquilino_id = data.inquilino_existente_id
                cur.execute(
                    'UPDATE "unidades" SET "Estado" = \'ocupada\', "InquilinoId" = %s WHERE "Id" = %s',
                    (inquilino_id, main_unidad_id)
                )
            elif data.inquilino_nuevo:
                usuario_inq_id = None
                if data.usuario_inquilino:
                    username_i = data.usuario_inquilino.username
                    cur.execute('SELECT "Id" FROM "usuarios" WHERE "Username" = %s', (username_i,))
                    if cur.fetchone():
                        raise HTTPException(status_code=400, detail=f"El usuario '{username_i}' ya existe")
                    cur.execute(
                        'SELECT "Id" FROM "roles" WHERE "Nombre" = %s AND "EstadoAuditoria" = TRUE',
                        ("inquilino",)
                    )
                    rol_inq = cur.fetchone()
                    if not rol_inq:
                        raise HTTPException(status_code=500, detail="Rol 'inquilino' no encontrado")
                    pwd_i = get_password_hash(data.usuario_inquilino.password)
                    cur.execute(
                        """INSERT INTO "usuarios" ("RolId", "Username", "PasswordHash", "EdificiosAcceso",
                           "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                           VALUES (%s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                        (rol_inq["Id"], username_i, pwd_i,
                         [data.edificio_id], rol_nombre)
                    )
                    usuario_inq_id = cur.fetchone()["Id"]
                elif data.usuario_inquilino_existente_id:
                    usuario_inq_id = data.usuario_inquilino_existente_id

                cur.execute(
                    """INSERT INTO "inquilinos" ("NombreCompleto", "CiNit", "Contacto", "Email",
                       "UsuarioSistemaId", "EdificioId", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
                       VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                    (data.inquilino_nuevo.NombreCompleto, data.inquilino_nuevo.CiNit or None,
                     data.inquilino_nuevo.Contacto or None, data.inquilino_nuevo.Email or None,
                     usuario_inq_id, data.edificio_id, rol_nombre)
                )
                inquilino_id = cur.fetchone()["Id"]

                cur.execute(
                    'UPDATE "unidades" SET "Estado" = \'ocupada\', "InquilinoId" = %s WHERE "Id" = %s',
                    (inquilino_id, main_unidad_id)
                )

        # --- Step 5: Create combo units (baulera/parqueo/local) with optional inquilino ---
        if data.tiene_baulera and data.datos_baulera:
            b = data.datos_baulera
            bu = b.unidad
            cur.execute(
                """INSERT INTO "unidades" ("EdificioId", "PropietarioId", "NombreUnidad", "Tipo", "M2",
                   "NumHabitantes", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas",
                   "ParticipaExpensas", "Estado", "ComboId", "EstadoAuditoria",
                   "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                (data.edificio_id, propietario_id, bu.NombreUnidad, "baulera",
                 bu.M2, bu.NumHabitantes, bu.TieneMedidorAgua, bu.TieneMedidorLuz, bu.TieneMedidorGas,
                 bu.ParticipaExpensas, bu.Estado, combo_id, rol_nombre)
            )
            sub_id = cur.fetchone()["Id"]
            if b.tiene_inquilino and (b.inquilino_nuevo or b.inquilino_existente_id or b.mismo_inquilino_ppal):
                _crear_inquilino_para_unidad(cur, data, b, sub_id, rol_nombre, "baulera", main_inquilino_id=inquilino_id)

        if data.tiene_parqueo and data.datos_parqueo:
            p = data.datos_parqueo
            pu = p.unidad
            cur.execute(
                """INSERT INTO "unidades" ("EdificioId", "PropietarioId", "NombreUnidad", "Tipo", "M2",
                   "NumHabitantes", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas",
                   "ParticipaExpensas", "Estado", "ComboId", "EstadoAuditoria",
                   "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                (data.edificio_id, propietario_id, pu.NombreUnidad, "parqueo",
                 pu.M2, pu.NumHabitantes, pu.TieneMedidorAgua, pu.TieneMedidorLuz, pu.TieneMedidorGas,
                 pu.ParticipaExpensas, pu.Estado, combo_id, rol_nombre)
            )
            sub_id = cur.fetchone()["Id"]
            if p.tiene_inquilino and (p.inquilino_nuevo or p.inquilino_existente_id or p.mismo_inquilino_ppal):
                _crear_inquilino_para_unidad(cur, data, p, sub_id, rol_nombre, "parqueo", main_inquilino_id=inquilino_id)

        if data.tiene_local and data.datos_local:
            l = data.datos_local
            lu = l.unidad
            cur.execute(
                """INSERT INTO "unidades" ("EdificioId", "PropietarioId", "NombreUnidad", "Tipo", "M2",
                   "NumHabitantes", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas",
                   "ParticipaExpensas", "Estado", "ComboId", "EstadoAuditoria",
                   "UsuarioAuditoria", "FechaAuditoria")
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, NOW()) RETURNING "Id" """,
                (data.edificio_id, propietario_id, lu.NombreUnidad, "local",
                 lu.M2, lu.NumHabitantes, lu.TieneMedidorAgua, lu.TieneMedidorLuz, lu.TieneMedidorGas,
                 lu.ParticipaExpensas, lu.Estado, combo_id, rol_nombre)
            )
            sub_id = cur.fetchone()["Id"]
            if l.tiene_inquilino and (l.inquilino_nuevo or l.inquilino_existente_id or l.mismo_inquilino_ppal):
                _crear_inquilino_para_unidad(cur, data, l, sub_id, rol_nombre, "local", main_inquilino_id=inquilino_id)

    # Log audit trail (outside transaction for readability)
    log_auditoria("unidades", "CREATE_COMPLETO", user["id"], user["username"], main_unidad_id,
                  datos_nuevos=data.dict(), ip=ip)

    return {
        "message": "Unidad creada correctamente",
        "unidad_id": main_unidad_id,
        "propietario_id": propietario_id,
        "inquilino_id": inquilino_id
    }


@router.put("/{unidad_id}/participa-expensas")
async def toggle_participa_expensas(unidad_id: int, data: ToggleParticipaExpensas, request: Request, user: dict = Depends(get_current_user)):
    if user["rol"] not in ("master", "administrador"):
        raise HTTPException(status_code=403, detail="Permiso denegado")

    unidad = _get_unidad_or_404(unidad_id)
    _check_edificio_acceso(unidad["EdificioId"], user)

    execute(
        'UPDATE "unidades" SET "ParticipaExpensas" = %s, "UsuarioAuditoria" = %s, "FechaAuditoria" = NOW() WHERE "Id" = %s AND "EstadoAuditoria" = TRUE',
        (data.participa, user["username"], unidad_id)
    )

    ip = request.client.host if request.client else None
    log_auditoria("unidades", "UPDATE_PARTICIPA_EXPENSAS", user["id"], user["username"], unidad_id,
                  datos_previos={"ParticipaExpensas": unidad["ParticipaExpensas"]},
                  datos_nuevos={"ParticipaExpensas": data.participa}, ip=ip)

    return {"message": "ParticipaExpensas actualizado", "ParticipaExpensas": data.participa}
