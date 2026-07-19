-- ==========================================
-- SEED DATA - Módulo de Expensas (v2)
-- Esquema compatible con BaseDatosDBEdificios.sql
-- ==========================================
-- Antes de ejecutar, verificar datos existentes:
--    SELECT "Id", "Nombre" FROM "edificios" WHERE "EstadoAuditoria" = TRUE;
--    SELECT "Id", "EdificioId", "Tipo", "TieneMedidor", "ParticipaExpensas" FROM "unidades" WHERE "EstadoAuditoria" = TRUE;
--    SELECT "Id", "NombreCompleto" FROM "propietarios" WHERE "EstadoAuditoria" = TRUE;
-- ==========================================

-- ==========================================
-- 1. CONFIGURACIÓN DE CONCEPTOS DE EXPENSA
-- ==========================================
-- Usa subconsultas para obtener el EdificioId dinámicamente
-- Si no hay edificios, inserta uno primero
INSERT INTO "edificios" ("Nombre", "Direccion", "UsuarioAuditoria")
SELECT 'Edificio Central', 'Av. Principal #123', 'admin'
WHERE NOT EXISTS (SELECT 1 FROM "edificios" WHERE "EstadoAuditoria" = TRUE LIMIT 1);

DO $$
DECLARE
    v_edificio_id INTEGER;
BEGIN
    SELECT "Id" INTO v_edificio_id FROM "edificios" WHERE "EstadoAuditoria" = TRUE ORDER BY "Id" LIMIT 1;

    INSERT INTO "expensas_config" ("EdificioId", "Nombre", "MetodoCalculo", "MontoTotalFijo", "PeriodoFrecuencia", "Activo", "TipoServicio", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    VALUES
    (v_edificio_id, 'Sueldo Portero',            'personas',   3000, 'mensual', TRUE, NULL, TRUE, 'admin', NOW()),
    (v_edificio_id, 'Limpieza Áreas Comunes',    'superficie', 1500, 'mensual', TRUE, NULL, TRUE, 'admin', NOW()),
    (v_edificio_id, 'Gastos Administrativos',    'prorrateo',  800,  'mensual', TRUE, NULL, TRUE, 'admin', NOW()),
    (v_edificio_id, 'Agua y Mantenimiento',      'consumo',    2000, 'mensual', TRUE, 'agua', TRUE, 'admin', NOW()),
    (v_edificio_id, 'Fondo de Reserva',           'prorrateo',  500,  'mensual', TRUE, NULL, TRUE, 'admin', NOW());

    -- ==========================================
    -- 2. CREAR UNIDADES DE PRUEBA (si no existen)
    -- ==========================================
    -- Primero necesitamos un propietario
    INSERT INTO "propietarios" ("NombreCompleto", "CiNit", "Contacto", "UsuarioAuditoria")
    SELECT 'Juan Pérez', '1234567', '777-1234567', 'admin'
    WHERE NOT EXISTS (SELECT 1 FROM "propietarios" WHERE "EstadoAuditoria" = TRUE LIMIT 1);

    -- Crear 4 unidades de prueba si no hay ninguna
    IF (SELECT COUNT(*) FROM "unidades" WHERE "EstadoAuditoria" = TRUE) = 0 THEN
        INSERT INTO "unidades" ("EdificioId", "PropietarioId", "Tipo", "M2", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas", "ParticipaExpensas", "Estado", "UsuarioAuditoria")
        SELECT v_edificio_id, "Id", 'departamento', 80,  TRUE, FALSE, FALSE, TRUE, 'ocupada', 'admin' FROM "propietarios" WHERE "EstadoAuditoria" = TRUE LIMIT 1;
        INSERT INTO "unidades" ("EdificioId", "PropietarioId", "Tipo", "M2", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas", "ParticipaExpensas", "Estado", "UsuarioAuditoria")
        SELECT v_edificio_id, "Id", 'departamento', 60,  TRUE, FALSE, FALSE, TRUE, 'ocupada', 'admin' FROM "propietarios" WHERE "EstadoAuditoria" = TRUE LIMIT 1;
        INSERT INTO "unidades" ("EdificioId", "PropietarioId", "Tipo", "M2", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas", "ParticipaExpensas", "Estado", "UsuarioAuditoria")
        SELECT v_edificio_id, "Id", 'departamento', 100, TRUE, FALSE, FALSE, TRUE, 'disponible', 'admin' FROM "propietarios" WHERE "EstadoAuditoria" = TRUE LIMIT 1;
        INSERT INTO "unidades" ("EdificioId", "PropietarioId", "Tipo", "M2", "TieneMedidorAgua", "TieneMedidorLuz", "TieneMedidorGas", "ParticipaExpensas", "Estado", "UsuarioAuditoria")
        SELECT v_edificio_id, "Id", 'local',        40,  FALSE, FALSE, FALSE, TRUE, 'ocupada', 'admin' FROM "propietarios" WHERE "EstadoAuditoria" = TRUE LIMIT 1;
    END IF;

    -- ==========================================
    -- 3. LECTURAS DE MEDIDORES
    -- ==========================================
    -- Solo para unidades con TieneMedidor=TRUE y método consumo (expensas_config Id 4)
    INSERT INTO "lecturas_medidores" ("UnidadId", "ExpensaConfigId", "Periodo", "LecturaActual", "TipoServicio", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    SELECT u."Id", ec."Id", '2026-05',
        CASE u."Id" % 3
            WHEN 0 THEN 150.5
            WHEN 1 THEN 85.3
            WHEN 2 THEN 200.0
        END,
        'agua', TRUE, 'admin', NOW()
    FROM "unidades" u
    CROSS JOIN "expensas_config" ec
    WHERE (u."TieneMedidorAgua" = TRUE OR u."TieneMedidorLuz" = TRUE OR u."TieneMedidorGas" = TRUE) AND u."EdificioId" = v_edificio_id
      AND ec."MetodoCalculo" = 'consumo' AND ec."EdificioId" = v_edificio_id
      AND ec."EstadoAuditoria" = TRUE
    ON CONFLICT DO NOTHING;

    -- ==========================================
    -- 4. PERÍODOS CALCULADOS
    -- ==========================================
    INSERT INTO "expensas_periodo" ("ExpensaConfigId", "Periodo", "MontoTotalAplicado", "MetodoUsado", "Estado", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    SELECT ec."Id", '2026-05', ec."MontoTotalFijo", ec."MetodoCalculo", 'pendiente', TRUE, 'admin', NOW()
    FROM "expensas_config" ec
    WHERE ec."EdificioId" = v_edificio_id AND ec."EstadoAuditoria" = TRUE AND ec."MontoTotalFijo" IS NOT NULL;

    -- ==========================================
    -- 5. DETALLE POR UNIDAD
    -- ==========================================
    -- Método personas (concepto 1)
    INSERT INTO "expensas_detalle_unidad" ("ExpensaPeriodoId", "UnidadId", "MontoCargado", "EstadoPago", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    SELECT ep."Id", u."Id",
        ROUND((ep."MontoTotalAplicado" / (SELECT COUNT(*) FROM "unidades" WHERE "EdificioId" = v_edificio_id AND "ParticipaExpensas" = TRUE AND "EstadoAuditoria" = TRUE))::numeric, 2),
        'pendiente', TRUE, 'admin', NOW()
    FROM "expensas_periodo" ep
    CROSS JOIN "unidades" u
    WHERE ep."ExpensaConfigId" = (SELECT "Id" FROM "expensas_config" WHERE "EdificioId" = v_edificio_id AND "MetodoCalculo" = 'personas' AND "EstadoAuditoria" = TRUE LIMIT 1)
      AND u."EdificioId" = v_edificio_id AND u."ParticipaExpensas" = TRUE AND u."EstadoAuditoria" = TRUE;

    -- Método superficie (concepto 2)
    INSERT INTO "expensas_detalle_unidad" ("ExpensaPeriodoId", "UnidadId", "MontoCargado", "EstadoPago", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    SELECT ep."Id", u."Id",
        ROUND((ep."MontoTotalAplicado" / (SELECT SUM("M2") FROM "unidades" WHERE "EdificioId" = v_edificio_id AND "ParticipaExpensas" = TRUE AND "EstadoAuditoria" = TRUE AND "M2" IS NOT NULL) * COALESCE(u."M2", 0))::numeric, 2),
        'pendiente', TRUE, 'admin', NOW()
    FROM "expensas_periodo" ep
    CROSS JOIN "unidades" u
    WHERE ep."ExpensaConfigId" = (SELECT "Id" FROM "expensas_config" WHERE "EdificioId" = v_edificio_id AND "MetodoCalculo" = 'superficie' AND "EstadoAuditoria" = TRUE LIMIT 1)
      AND u."EdificioId" = v_edificio_id AND u."ParticipaExpensas" = TRUE AND u."EstadoAuditoria" = TRUE AND u."M2" IS NOT NULL;

    -- Método prorrateo (concepto 3)
    INSERT INTO "expensas_detalle_unidad" ("ExpensaPeriodoId", "UnidadId", "MontoCargado", "EstadoPago", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    SELECT ep."Id", u."Id",
        ROUND((ep."MontoTotalAplicado" / (SELECT COUNT(*) FROM "unidades" WHERE "EdificioId" = v_edificio_id AND "ParticipaExpensas" = TRUE AND "EstadoAuditoria" = TRUE))::numeric, 2),
        'pendiente', TRUE, 'admin', NOW()
    FROM "expensas_periodo" ep
    CROSS JOIN "unidades" u
    WHERE ep."ExpensaConfigId" = (SELECT "Id" FROM "expensas_config" WHERE "EdificioId" = v_edificio_id AND "MetodoCalculo" = 'prorrateo' AND "EstadoAuditoria" = TRUE ORDER BY "Id" LIMIT 1 OFFSET 0)
      AND u."EdificioId" = v_edificio_id AND u."ParticipaExpensas" = TRUE AND u."EstadoAuditoria" = TRUE;

    -- ==========================================
    -- 6. CARGOS EXTRAORDINARIOS
    -- ==========================================
    INSERT INTO "cargos_extraordinarios" ("EdificioId", "Concepto", "Monto", "Descripcion", "PeriodoAplicacion", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    VALUES
    (v_edificio_id, 'Multa por Ruido',                150,  'Queja de vecinos por música alta después de las 22hs',            '2026-05', TRUE, 'admin', NOW()),
    (v_edificio_id, 'Daño en Portero Eléctrico',       250,  ' reparación del sistema de acceso',                               '2026-06', TRUE, 'admin', NOW()),
    (v_edificio_id, 'Fondo Extraordinario Ascensor',  5000, 'Derivación para mantenimiento del ascensor',                     '2026-06', TRUE, 'admin', NOW());

    -- ==========================================
    -- 7. ASIGNACIÓN DE CARGOS A UNIDADES
    -- ==========================================
    -- Cargo 1 (Multa) a unidades 1 y 2 (primeras 2 unidades)
    INSERT INTO "cargos_extra_unidad" ("CargoId", "UnidadId", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    SELECT ce."Id", u."Id", TRUE, 'admin', NOW()
    FROM "cargos_extraordinarios" ce
    CROSS JOIN (SELECT "Id" FROM "unidades" WHERE "EdificioId" = v_edificio_id AND "EstadoAuditoria" = TRUE ORDER BY "Id" LIMIT 2) u
    WHERE ce."Concepto" = 'Multa por Ruido';

    -- Cargo 2 (Daño portero) a unidad 3
    INSERT INTO "cargos_extra_unidad" ("CargoId", "UnidadId", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    SELECT ce."Id", u."Id", TRUE, 'admin', NOW()
    FROM "cargos_extraordinarios" ce
    CROSS JOIN (SELECT "Id" FROM "unidades" WHERE "EdificioId" = v_edificio_id AND "EstadoAuditoria" = TRUE ORDER BY "Id" OFFSET 2 LIMIT 1) u
    WHERE ce."Concepto" = 'Daño en Portero Eléctrico';

    -- Cargo 3 (Ascensor) a todas las unidades participantes
    INSERT INTO "cargos_extra_unidad" ("CargoId", "UnidadId", "EstadoAuditoria", "UsuarioAuditoria", "FechaAuditoria")
    SELECT ce."Id", u."Id", TRUE, 'admin', NOW()
    FROM "cargos_extraordinarios" ce
    CROSS JOIN "unidades" u
    WHERE ce."Concepto" = 'Fondo Extraordinario Ascensor'
      AND u."EdificioId" = v_edificio_id AND u."ParticipaExpensas" = TRUE AND u."EstadoAuditoria" = TRUE;

END $$;

-- ==========================================
-- VERIFICACIÓN
-- ==========================================
SELECT 'expensas_config' as tabla, COUNT(*) as registros FROM "expensas_config" WHERE "EstadoAuditoria" = TRUE
UNION ALL SELECT 'expensas_periodo', COUNT(*) FROM "expensas_periodo" WHERE "EstadoAuditoria" = TRUE
UNION ALL SELECT 'expensas_detalle_unidad', COUNT(*) FROM "expensas_detalle_unidad" WHERE "EstadoAuditoria" = TRUE
UNION ALL SELECT 'lecturas_medidores', COUNT(*) FROM "lecturas_medidores" WHERE "EstadoAuditoria" = TRUE
UNION ALL SELECT 'cargos_extraordinarios', COUNT(*) FROM "cargos_extraordinarios" WHERE "EstadoAuditoria" = TRUE
UNION ALL SELECT 'cargos_extra_unidad', COUNT(*) FROM "cargos_extra_unidad" WHERE "EstadoAuditoria" = TRUE;
