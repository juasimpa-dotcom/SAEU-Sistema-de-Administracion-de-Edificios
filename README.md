Para llevar a otra PC solo necesitas:
Copiar toda la carpeta edificios/ (zip, git clone, USB, lo que sea)
En la PC destino con Docker Desktop instalado, abrir terminal y:
cd ruta/de/edificios
docker-compose up -d
Abrir http://localhost:8000

# SAEU - Sistema de Administracion de Edificios

Plataforma modular para gestion de edificios, unidades, propietarios, inquilinos y expensas.

## Stack Tecnologico

- **Backend:** FastAPI (Python 3.11+)
- **Frontend:** HTML5 + jQuery + CSS3
- **Base de Datos:** PostgreSQL 15+
- **Despliegue:** Docker / Docker Compose

## Requisitos para otra PC

- Docker Desktop instalado (Windows) o Docker Engine (Linux)
- Los archivos del proyecto (carpeta completa)

## Despliegue con Docker (recomendado)

### 1. Llevar el proyecto a la otra PC

Opciones:

- **Git:** `git clone <url-del-repo> edificios`
- **USB/Zip:** Copiar toda la carpeta `edificios` a la PC destino
- **Red:** Copiar por red la carpeta completa

### 2. Iniciar todo

Abrir una terminal (CMD, PowerShell o Terminal) en la carpeta del proyecto y ejecutar:

```bash
docker-compose up -d
```

Docker Compose se encarga de todo:
- Descarga la imagen de PostgreSQL 15
- Construye la imagen del backend con Python + FastAPI
- Inicializa la base de datos con las tablas y datos iniciales
- Expone el sistema en `http://localhost:8000`

### 3. Acceder

- **Frontend:** http://localhost:8000
- **API Health:** http://localhost:8000/api/health
- **Usuario por defecto:** `MASTER` / `123456`

### 4. Detener

```bash
docker-compose down
```

Para detener y eliminar los volumenes (borra toda la data):

```bash
docker-compose down -v
```

### 5. Ver logs

```bash
docker-compose logs -f
```

## Despliegue manual (sin Docker)

### Requisitos

- Python 3.11+
- PostgreSQL 15+
- Entorno virtual (opcional pero recomendado)

### Pasos

1. Crear la base de datos en PostgreSQL y ejecutar `BaseDatosDBEdificios.sql`
2. Configurar `backend/.env` con la URL de conexion a PostgreSQL
3. Instalar dependencias:

```bash
pip install -r requirements.txt
```

4. Iniciar el backend:

```bash
cd backend
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

5. Abrir http://localhost:8000

## Estructura del proyecto

```
edificios/
├── docker-compose.yml      # Orquestacion Docker
├── Dockerfile              # Imagen del backend
├── requirements.txt        # Dependencias Python
├── backend/                # Codigo del backend (FastAPI)
│   ├── main.py             # Punto de entrada
│   ├── config.py           # Configuracion (.env)
│   ├── database.py         # Conexion a PostgreSQL
│   ├── routers/            # Rutas de la API
│   ├── storage/            # Recibos y reportes PDF
│   └── .env                # Variables de entorno
├── frontend/               # Interfaz de usuario
│   ├── index.html          # SPA principal
│   ├── assets/             # CSS, JS, imagenes
│   └── pages/              # Paginas de la aplicacion
└── BaseDatosDBEdificios.sql # Esquema y datos iniciales
```
