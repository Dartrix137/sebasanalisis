"""Punto de entrada de la API de Sebasanalisis."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.api.game_modules import game_routers
from app.api.v1 import (
    admin,
    admin_billing,
    admin_legal,
    admin_overview,
    admin_payments,
    admin_sessions,
    admin_sports,
    admin_users,
    auth,
    billing,
    billing_profile,
    fake_checkout,
    games,
    legal,
    sports_images,
    webhooks,
)
from app.core.bot_check import get_bot_checker
from app.core.config import check_secrets, get_settings
from app.core.monitoring import init_monitoring
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.validation_errors import validation_exception_handler
from app.invoicing.base import get_invoice_issuer
from app.payments.base import get_payment_provider

settings = get_settings()

# uvicorn solo configura sus propios loggers. Sin un handler para "app", lo que
# la aplicacion registra en INFO no sale por ningun lado: ni el correo que
# imprime EMAIL_BACKEND=console en desarrollo, ni un fallo de envio.
_app_logger = logging.getLogger("app")
if not _app_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s - %(message)s"))
    _app_logger.addHandler(_handler)
    _app_logger.setLevel(logging.INFO)

# Falla aqui, al arrancar, si las llaves de la pasarela estan incompletas o la
# URL base no es una de las de Tipster Page; o si, con sus llaves de
# produccion, quedo puesta la pasarela simulada o el correo a archivo
# (`payments/tipsterpage.check_startup`). Deja dicho con que pasarela quedo,
# sin mostrar ninguna llave (docs/PLATAFORMA_COMPLETA.md §12 y §3.19).
_app_logger.info("Pagos: %s", get_payment_provider().describe())

# La factura electronica (§3.17, "Paso 5.4"): con INVOICE_ISSUER=siigo, sin
# sus credenciales o sus ids no arranca. Contra Siigo no se comprueba aqui: si
# Siigo esta caido, la API tiene que arrancar (lo comprueba cada emision).
_app_logger.info("Factura electronica: %s", get_invoice_issuer().describe())

# Igual con la verificacion contra bots: una sola de sus dos llaves es un error
# de configuracion, y se dice aqui y no en el primer registro.
_app_logger.info(
    "Verificacion contra bots: %s",
    "Turnstile" if get_bot_checker().site_key else "apagada (sin llaves de Turnstile)",
)

# Antes de crear la app: asi el monitoreo engancha sus rutas y sus errores.
init_monitoring(settings.sentry_dsn)

@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Al levantar el servidor, no al importar: `gen:types` importa la app sin
    # secretos. Con la clave de los JWT vacia, corta o de ejemplo, no arranca.
    check_secrets(get_settings())
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
# Los errores de validacion salen en espanol: el frontend muestra el mensaje
# tal cual (core/validation_errors.py).
app.add_exception_handler(RequestValidationError, validation_exception_handler)

# Sin esto el frontend en otro puerto no puede llamar la API: el navegador
# bloquea la peticion antes de que salga. Los tests con TestClient corren en
# proceso y no lo detectan.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# HSTS, nosniff, sin marcos y sin pagina de origen (core/security_headers.py).
# Va por fuera de CORS: tambien lleva las cabeceras la respuesta a un preflight.
app.add_middleware(SecurityHeadersMiddleware)

app.include_router(auth.router)
# El menu de juegos es de la plataforma; la mesa la montan los modulos (§7.3).
app.include_router(games.router)
for game_router in game_routers():
    app.include_router(game_router)
# Los escudos: publica, porque un <img> no manda la sesion.
app.include_router(sports_images.router)
app.include_router(admin.router)
app.include_router(admin_legal.router)
app.include_router(admin_users.router)
app.include_router(admin_sessions.router)
app.include_router(admin_sports.router)
app.include_router(legal.router)
app.include_router(billing.router)
app.include_router(billing_profile.router)
app.include_router(admin_billing.router)
app.include_router(admin_payments.router)
app.include_router(admin_overview.router)
app.include_router(webhooks.router)
# Solo responde con PAYMENT_PROVIDER=fake; con cualquier otro, 404.
app.include_router(fake_checkout.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
