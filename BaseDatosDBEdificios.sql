-- ==========================================
-- SCRIPT: Creación de Base de Datos SAEU
-- CONEXIÓN: postgresql://postgres:Edificios12345678!@localhost:5432/DBEdificios
-- FECHA: 01/06/2026
-- ==========================================

-- Crear base de datos si no existe (ejecutar en contexto postgres)
-- SELECT 'CREATE DATABASE "DBEdificios"' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'DBEdificios')\gexec

-- Conectar a la base de datos (Docker ya crea la DB via POSTGRES_DB)
-- create database dbedificios;

-- ==========================================
-- 1. CATÁLOGO Y SEGURIDAD
-- ==========================================

CREATE TABLE IF NOT EXISTS "roles" (
    "Id" SERIAL PRIMARY KEY,
    "Nombre" VARCHAR(50) UNIQUE NOT NULL,
    "Permisos" JSONB DEFAULT '{}',
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS "usuarios" (
    "Id" SERIAL PRIMARY KEY,
    "RolId" INTEGER REFERENCES "roles"("Id"),
    "Username" VARCHAR(100) UNIQUE NOT NULL,
    "PasswordHash" VARCHAR(255) NOT NULL,
    "EdificiosAcceso" INTEGER[] DEFAULT '{}',
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
-- ==========================================
-- 1.1  EDIFICIO
-- ==========================================

CREATE TABLE IF NOT EXISTS "edificios" (
    "Id" SERIAL PRIMARY KEY,
    "Nombre" VARCHAR(200) NOT NULL,
    "Direccion" TEXT,
    "ConfigModulos" JSONB DEFAULT '{}',
    "MetodosCalculo" TEXT[] DEFAULT ARRAY['personas','superficie','prorrateo','consumo'],
    "ServiciosConfig" JSONB DEFAULT '{"agua":{"activo":true,"metodo":"individual"},"luz":{"activo":true,"metodo":"general_ajuste"},"gas":{"activo":true,"metodo":"general_ajuste"}}',
    "CorrelativoReciboActual" INTEGER DEFAULT 0,
    "DiasGracia" INTEGER DEFAULT 5,
    "MontoMulta" DECIMAL(10,2) DEFAULT 0,
    "DiaVencimiento" INTEGER DEFAULT 10,
    "AplicarMultas" BOOLEAN DEFAULT FALSE,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
-- ==========================================
-- 2. PERSONAS (PROPIETARIOS / INQUILINOS)
-- ==========================================

CREATE TABLE IF NOT EXISTS "propietarios" (
    "Id" SERIAL PRIMARY KEY,
    "UsuarioSistemaId" INTEGER REFERENCES "usuarios"("Id"),
    "NombreCompleto" VARCHAR(200) NOT NULL,
    "CiNit" VARCHAR(50),
    "Contacto" VARCHAR(100),
    "Email" VARCHAR(150),
    "EdificioId" INTEGER REFERENCES "edificios"("Id"),
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS "inquilinos" (
    "Id" SERIAL PRIMARY KEY,
    "UsuarioSistemaId" INTEGER REFERENCES "usuarios"("Id"),
    "NombreCompleto" VARCHAR(200) NOT NULL,
    "CiNit" VARCHAR(50),
    "Contacto" VARCHAR(100),
    "Email" VARCHAR(150),
    "EdificioId" INTEGER REFERENCES "edificios"("Id"),
    "FechaRegistro" DATE DEFAULT NOW(),
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================
-- 3. UNIDADES
-- ==========================================

CREATE TABLE IF NOT EXISTS "unidades" (
    "Id" SERIAL PRIMARY KEY,
    "EdificioId" INTEGER REFERENCES "edificios"("Id") NOT NULL,
    "PropietarioId" INTEGER REFERENCES "propietarios"("Id"),
    "InquilinoId" INTEGER REFERENCES "inquilinos"("Id"),
    "NombreUnidad" VARCHAR(100),
    "Tipo" VARCHAR(50) NOT NULL,
    "M2" DECIMAL(10,2),
    "NumHabitantes" INTEGER,
    "TieneMedidorAgua" BOOLEAN DEFAULT FALSE,
    "TieneMedidorLuz" BOOLEAN DEFAULT FALSE,
    "TieneMedidorGas" BOOLEAN DEFAULT FALSE,
    "ParticipaExpensas" BOOLEAN DEFAULT TRUE,
    "Estado" VARCHAR(20) DEFAULT 'disponible',
    "ComboId" INTEGER,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================
-- 3.1 CONTRATOS DE ALQUILER
-- ==========================================

CREATE TABLE IF NOT EXISTS "contratos" (
    "Id" SERIAL PRIMARY KEY,
    "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
    "InquilinoId" INTEGER REFERENCES "inquilinos"("Id") NOT NULL,
    "FechaInicio" DATE NOT NULL,
    "FechaFin" DATE,
    "MontoAlquiler" DECIMAL(10,2),
    "Estado" VARCHAR(20) DEFAULT 'activo',
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================
-- 4. EXPENSAS Y MÉTODOS DE CÁLCULO
-- ==========================================

CREATE TABLE IF NOT EXISTS "expensas_config" (
    "Id" SERIAL PRIMARY KEY,
    "EdificioId" INTEGER REFERENCES "edificios"("Id") NOT NULL,
    "Nombre" VARCHAR(150) NOT NULL,
    "MetodoCalculo" VARCHAR(30) NOT NULL CHECK ("MetodoCalculo" IN ('personas', 'superficie', 'prorrateo', 'consumo', 'consumo_servicio')),
    "MontoTotalFijo" DECIMAL(12,2),
    "PeriodoFrecuencia" VARCHAR(30) DEFAULT 'mensual',
    "Activo" BOOLEAN DEFAULT TRUE,
    "TipoServicio" VARCHAR(10),
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS "lecturas_medidores" (
    "Id" SERIAL PRIMARY KEY,
    "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
    "ExpensaConfigId" INTEGER REFERENCES "expensas_config"("Id") NOT NULL,
    "Periodo" VARCHAR(7) NOT NULL,
    "LecturaActual" DECIMAL(12,2) NOT NULL,
    "ConsumoCalculado" DECIMAL(12,2),
    "TipoServicio" VARCHAR(10),
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS "expensas_periodo" (
    "Id" SERIAL PRIMARY KEY,
    "ExpensaConfigId" INTEGER REFERENCES "expensas_config"("Id") NOT NULL,
    "Periodo" VARCHAR(7) NOT NULL,
    "MontoTotalAplicado" DECIMAL(12,2),
    "MetodoUsado" VARCHAR(30) NOT NULL,
    "Estado" VARCHAR(20) DEFAULT 'pendiente',
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS "expensas_detalle_unidad" (
    "Id" SERIAL PRIMARY KEY,
    "ExpensaPeriodoId" INTEGER REFERENCES "expensas_periodo"("Id") NOT NULL,
    "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
    "MontoCargado" DECIMAL(12,2) NOT NULL,
    "DesgloseCalculo" JSONB,
    "EstadoPago" VARCHAR(20) DEFAULT 'pendiente',
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================
-- 6. MULTAS Y CARGOS EXTRAORDINARIOS
-- ==========================================

CREATE TABLE IF NOT EXISTS "cargos_extraordinarios" (
    "Id" SERIAL PRIMARY KEY,
    "EdificioId" INTEGER REFERENCES "edificios"("Id") NOT NULL,
    "Concepto" VARCHAR(200) NOT NULL,
    "Monto" DECIMAL(12,2) NOT NULL,
    "Descripcion" TEXT,
    "PeriodoAplicacion" VARCHAR(7),
    "EsMulta" BOOLEAN DEFAULT FALSE,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS "cargos_extra_unidad" (
    "Id" SERIAL PRIMARY KEY,
    "CargoId" INTEGER REFERENCES "cargos_extraordinarios"("Id") NOT NULL,
    "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
    "EstadoPago" VARCHAR(20) DEFAULT 'pendiente',
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================
-- 7. SALDOS A FAVOR
-- ==========================================

CREATE TABLE IF NOT EXISTS "saldos_favor" (
    "Id" SERIAL PRIMARY KEY,
    "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
    "EdificioId" INTEGER REFERENCES "edificios"("Id") NOT NULL,
    "Saldo" DECIMAL(12,2) NOT NULL DEFAULT 0,
    "FechaCreacion" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    "UltimaActualizacion" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================
-- 8. PAGOS Y RECIBOS
-- ==========================================
CREATE TABLE IF NOT EXISTS "recibos" (
    "Id" SERIAL PRIMARY KEY,
    "EdificioId" INTEGER REFERENCES "edificios"("Id") NOT NULL,
    "NumeroCorrelativo" INTEGER NOT NULL,
    "FechaEmision" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    "DetalleJson" JSONB NOT NULL,
    "MontoTotal" DECIMAL(12,2) NOT NULL,
    "RutaPdf" VARCHAR(500),
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS "pagos" (
    "Id" SERIAL PRIMARY KEY,
    "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
    "ConceptoTipo" VARCHAR(30) NOT NULL,
    "ConceptoDetalleId" INTEGER,
    "MontoPagado" DECIMAL(12,2) NOT NULL,
    "MetodoPago" VARCHAR(50) NOT NULL,
    "FechaPago" DATE NOT NULL,
    "ReciboId" INTEGER REFERENCES "recibos"("Id"),
    "PagadoPorNombre" VARCHAR(200) DEFAULT NULL,
    "PagadoPorTipo" VARCHAR(20) DEFAULT NULL,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================
-- 9. AUDITORÍA DEL SISTEMA
-- ==========================================

CREATE TABLE IF NOT EXISTS "auditoria_sistema" (
    "Id" SERIAL PRIMARY KEY,
    "UsuarioId" INTEGER REFERENCES "usuarios"("Id"),
    "Accion" VARCHAR(100) NOT NULL,
    "TablaAfectada" VARCHAR(100) NOT NULL,
    "RegistroId" INTEGER,
    "IpOrigen" VARCHAR(45),
    "DatosPrevios" JSONB,
    "DatosNuevos" JSONB,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ==========================================
-- 10. SERVICIOS BÁSICOS (Agua, Luz, Gas)
-- ==========================================

CREATE TABLE IF NOT EXISTS "servicios_config" (
    "Id" SERIAL PRIMARY KEY,
    "EdificioId" INTEGER REFERENCES "edificios"("Id") NOT NULL,
    "TipoServicio" VARCHAR(20) NOT NULL CHECK ("TipoServicio" IN ('agua', 'luz', 'gas')),
    "Activo" BOOLEAN DEFAULT TRUE,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE ("EdificioId", "TipoServicio")
);

CREATE TABLE IF NOT EXISTS "servicios_lecturas" (
    "Id" SERIAL PRIMARY KEY,
    "EdificioId" INTEGER REFERENCES "edificios"("Id") NOT NULL,
    "TipoServicio" VARCHAR(20) NOT NULL,
    "Periodo" VARCHAR(7) NOT NULL,
    "LecturaAnterior" DECIMAL(12,2),
    "LecturaActual" DECIMAL(12,2),
    "ConsumoTotal" DECIMAL(12,2),
    "MontoTotal" DECIMAL(12,2) NOT NULL,
    "TarifaCalculada" DECIMAL(12,2),
    "MetodoCargo" VARCHAR(30) NOT NULL CHECK ("MetodoCargo" IN ('medidores_individuales', 'prorrateo_unidades', 'prorrateo_personas')),
    "Estado" VARCHAR(20) DEFAULT 'pendiente',
    "DiferenciaMonto" DECIMAL(12,2),
    "ComunGenerado" BOOLEAN DEFAULT FALSE,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE ("EdificioId", "TipoServicio", "Periodo")
);

CREATE TABLE IF NOT EXISTS "servicios_unidad_config" (
    "Id" SERIAL PRIMARY KEY,
    "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
    "TipoServicio" VARCHAR(20) NOT NULL,
    "ParticipaProrrateo" BOOLEAN DEFAULT FALSE,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE ("UnidadId", "TipoServicio")
);

CREATE TABLE IF NOT EXISTS "servicios_lecturas_unidad" (
    "Id" SERIAL PRIMARY KEY,
    "LecturaId" INTEGER REFERENCES "servicios_lecturas"("Id") NOT NULL,
    "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
    "LecturaAnterior" DECIMAL(12,2),
    "LecturaActual" DECIMAL(12,2),
    "FechaLecturaActual" DATE,
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE ("LecturaId", "UnidadId")
);

CREATE TABLE IF NOT EXISTS "servicios_cargos" (
    "Id" SERIAL PRIMARY KEY,
    "LecturaId" INTEGER REFERENCES "servicios_lecturas"("Id") NOT NULL,
    "UnidadId" INTEGER REFERENCES "unidades"("Id") NOT NULL,
    "MontoCargado" DECIMAL(12,2) NOT NULL,
    "EstadoPago" VARCHAR(20) DEFAULT 'pendiente',
    "PagoId" INTEGER REFERENCES "pagos"("Id"),
    "EstadoAuditoria" BOOLEAN DEFAULT TRUE,
    "UsuarioAuditoria" VARCHAR(100),
    "FechaAuditoria" TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE ("LecturaId", "UnidadId")
);

-- ==========================================
-- ÍNDICES DE RENDIMIENTO
-- ==========================================
CREATE INDEX IF NOT EXISTS "idx_unidades_edificio" ON "unidades"("EdificioId");
CREATE INDEX IF NOT EXISTS "idx_unidades_participa" ON "unidades"("ParticipaExpensas", "EstadoAuditoria");
CREATE INDEX IF NOT EXISTS "idx_expensas_edificio" ON "expensas_config"("EdificioId");
CREATE INDEX IF NOT EXISTS "idx_detall_expensa_unidad" ON "expensas_detalle_unidad"("ExpensaPeriodoId", "UnidadId");
CREATE INDEX IF NOT EXISTS "idx_recibos_edificio_correlativo" ON "recibos"("EdificioId", "NumeroCorrelativo");
CREATE INDEX IF NOT EXISTS "idx_auditoria_tabla_fecha" ON "auditoria_sistema"("TablaAfectada", "FechaAuditoria" DESC);
CREATE INDEX IF NOT EXISTS "idx_contratos_unidad" ON "contratos"("UnidadId");
CREATE INDEX IF NOT EXISTS "idx_saldos_unidad" ON "saldos_favor"("UnidadId");
CREATE INDEX IF NOT EXISTS "idx_serv_lecturas_edificio_periodo" ON "servicios_lecturas"("EdificioId", "Periodo");
CREATE INDEX IF NOT EXISTS "idx_serv_lecturas_unidad" ON "servicios_lecturas_unidad"("LecturaId", "UnidadId");
CREATE INDEX IF NOT EXISTS "idx_serv_cargos_lectura" ON "servicios_cargos"("LecturaId", "UnidadId");
CREATE INDEX IF NOT EXISTS "idx_serv_cargos_pago" ON "servicios_cargos"("PagoId");
CREATE INDEX IF NOT EXISTS "idx_serv_unidad_config" ON "servicios_unidad_config"("UnidadId", "TipoServicio");

-- ==========================================
-- SEED INICIAL: ROLES Y USUARIO MASTER
-- ==========================================

-- Insertar roles base con IDs fijos
INSERT INTO "roles" ("Id", "Nombre", "Permisos", "UsuarioAuditoria")
VALUES 
    (1, 'master', '{"all": true, "audit": true, "modules": true}', 'SYSTEM'),
    (2, 'administrador', '{"edificios": true, "unidades": true, "pagos": true}', 'SYSTEM'),
    (3, 'propietario', '{"ver_propias": true, "reportes": true}', 'SYSTEM'),
    (4, 'inquilino', '{"ver_alquiladas": true}', 'SYSTEM')
ON CONFLICT ("Id") DO UPDATE SET "Nombre" = EXCLUDED."Nombre";

-- Resetear secuencia de roles
SELECT setval(pg_get_serial_sequence('"roles"', 'Id'), 4, true);

-- Insertar usuario MASTER por defecto
INSERT INTO "usuarios" ("Id", "RolId", "Username", "PasswordHash", "UsuarioAuditoria")
VALUES (1, 1, 'MASTER', '$2b$12$/Xa96zwnYN5yUMCEbdOuIe09fyGLnTfOOuXUyPJvz95t/iwFCEkgi', 'SYSTEM')
ON CONFLICT ("Id") DO UPDATE SET "PasswordHash" = EXCLUDED."PasswordHash";

INSERT INTO "usuarios" ("Id", "RolId", "Username", "PasswordHash", "UsuarioAuditoria")
VALUES
    (2, 2, 'ROCIO', '$2b$12$gG2R3qcHj8xHuqsafBAEkOO2PN06Jb3gt8PtLbxstypStWyac3ea2', 'SYSTEM'),
    (3, 2, 'LILIAN', '$2b$12$gG2R3qcHj8xHuqsafBAEkOO2PN06Jb3gt8PtLbxstypStWyac3ea2', 'SYSTEM'),
    (4, 2, 'LIZ', '$2b$12$gG2R3qcHj8xHuqsafBAEkOO2PN06Jb3gt8PtLbxstypStWyac3ea2', 'SYSTEM')
ON CONFLICT ("Id") DO UPDATE SET "PasswordHash" = EXCLUDED."PasswordHash";

-- Resetear secuencia de usuarios
SELECT setval(pg_get_serial_sequence('"usuarios"', 'Id'), 4, true);

-- ==========================================
-- VISTAS ÚTILES PARA CONSULTAS FRECUENTES
-- ==========================================

-- Vista: Unidades con propietario e inquilino (incluye contratos)
CREATE OR REPLACE VIEW "v_unidades_completas" AS
SELECT 
    u."Id",
    u."NombreUnidad",
    u."Tipo",
    u."M2",
    u."NumHabitantes",
    u."Estado",
    e."Nombre" AS "EdificioNombre",
    p."NombreCompleto" AS "PropietarioNombre",
    COALESCE(i_inq."NombreCompleto", i_cont."NombreCompleto") AS "InquilinoNombre",
    c."FechaInicio",
    c."FechaFin"
FROM "unidades" u
JOIN "edificios" e ON u."EdificioId" = e."Id"
JOIN "propietarios" p ON u."PropietarioId" = p."Id"
LEFT JOIN "inquilinos" i_inq ON u."InquilinoId" = i_inq."Id"
LEFT JOIN "contratos" c ON u."Id" = c."UnidadId" AND c."Estado" = 'activo' AND c."EstadoAuditoria" = TRUE
LEFT JOIN "inquilinos" i_cont ON c."InquilinoId" = i_cont."Id"
WHERE u."EstadoAuditoria" = TRUE;

-- Vista: Estado de pagos por unidad
CREATE OR REPLACE VIEW "v_estado_pagos_unidad" AS
SELECT 
    u."Id" AS "UnidadId",
    u."NombreUnidad",
    e."Nombre" AS "Edificio",
    u."Tipo",
    COALESCE(SUM(CASE WHEN ed."EstadoPago" = 'pendiente' THEN ed."MontoCargado" ELSE 0 END), 0) AS "DeudaExpensas",
    COALESCE(SUM(CASE WHEN ed."EstadoPago" = 'pagado' THEN ed."MontoCargado" ELSE 0 END), 0) AS "PagadoExpensas",
    COUNT(CASE WHEN ed."EstadoPago" = 'pendiente' THEN 1 END) AS "CargosPendientes"
FROM "unidades" u
JOIN "edificios" e ON u."EdificioId" = e."Id"
LEFT JOIN "expensas_detalle_unidad" ed ON u."Id" = ed."UnidadId" AND ed."EstadoAuditoria" = TRUE
WHERE u."EstadoAuditoria" = TRUE
GROUP BY u."Id", u."NombreUnidad", e."Nombre", u."Tipo";

-- ==========================================
-- FUNCIONES UTILITARIAS
-- ==========================================

-- Función: Obtener siguiente correlativo de recibo (thread-safe)
CREATE OR REPLACE FUNCTION "fn_obtener_correlativo_recibo"("p_edificio_id" INTEGER)
RETURNS INTEGER AS $$
DECLARE
    v_correlativo INTEGER;
BEGIN
    UPDATE "edificios"
    SET "CorrelativoReciboActual" = "CorrelativoReciboActual" + 1
    WHERE "Id" = "p_edificio_id" AND "EstadoAuditoria" = TRUE
    RETURNING "CorrelativoReciboActual" INTO v_correlativo;
    
    RETURN v_correlativo;
END;
$$ LANGUAGE plpgsql;

-- Función: Verificar si unidad participa en cálculo de expensas
CREATE OR REPLACE FUNCTION "fn_unidad_participa_expensas"("p_unidad_id" INTEGER)
RETURNS BOOLEAN AS $$
BEGIN
    RETURN EXISTS (
        SELECT 1 FROM "unidades"
        WHERE "Id" = "p_unidad_id"
        AND "ParticipaExpensas" = TRUE
        AND "EstadoAuditoria" = TRUE
    );
END;
$$ LANGUAGE plpgsql;

-- ==========================================
-- CONFIRMACIÓN DE INSTALACIÓN
-- ==========================================

SELECT '✅ Base de datos DBEdificios creada exitosamente' AS "Estado";
SELECT '✅ Tablas creadas: ' || COUNT(*) || ' tablas' AS "Resumen" FROM information_schema.tables WHERE table_schema = 'public';
SELECT '✅ Roles creados: ' || COUNT(*) AS "Roles" FROM "roles" WHERE "EstadoAuditoria" = TRUE;
SELECT '✅ Usuario MASTER: MASTER / Contraseña: 12345678' AS "Acceso_Inicial";

-- 🔐 IMPORTANTE: Cambiar la contraseña del usuario master en producción
-- 🔐 IMPORTANTE: Configurar JWT_SECRET y variables de entorno en el backend
