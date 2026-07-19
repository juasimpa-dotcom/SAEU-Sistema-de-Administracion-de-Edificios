#!/bin/bash
# run.sh - Iniciar backend y servir frontend

echo "🔧 Verificando dependencias..."
pip install -q -r requirements.txt

echo "🗄️  Conectando a PostgreSQL..."
python -c "from backend.database import engine; engine.connect(); print('✅ Conexión exitosa')"

echo "🚀 Iniciando servidor en http://0.0.0.0:8000"
echo "📱 Acceso LAN: http://<TU_IP>:8000"
echo "🔑 Usuario inicial: MASTER / Master123456!"

cd backend
uvicorn main:app --host 0.0.0.0 --port 8000 --reload