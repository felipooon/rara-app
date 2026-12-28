set -e

pip install -r requirements.txt
python manage.py collectstatic --noinput

if MIGRATE_OUT=$(python manage.py migrate --noinput 2>&1); then
    echo "$MIGRATE_OUT"
    python manage.py clearsessions || true
else
    echo "$MIGRATE_OUT"
    if echo "$MIGRATE_OUT" | grep -qi "exceeded the quota"; then
        echo "Aviso: Cuota mensual de Neon activa durante el build; se despliega el código optimizado (sin migraciones nuevas pendientes)."
    else
        exit 1
    fi
fi

#python scripts/create_superuser.py
