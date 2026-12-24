"""Fixtures de tests de integracion.

Los tests corren contra una base PostgreSQL real (`sebasanalisis_test`, creada
al vuelo en el mismo contenedor), no contra SQLite: el schema usa JSONB, UUID
nativo y CHECK constraints que SQLite no reproduce.
"""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings

#: Otra base por variable de entorno: deja correr grupos de tests en paralelo.
TEST_DB_NAME = os.environ.get("TEST_DB_NAME", "sebasanalisis_test")


#: (tipo, version) de los borradores que dejaron las migraciones.
SEEDED_LEGAL_DRAFTS: set[tuple[str, int]] = set()


@pytest.fixture(scope="session", autouse=True)
def test_database() -> Iterator[str]:
    """Crea la base de test desde cero y aplica el schema con Alembic."""
    base_url = get_settings().database_url
    admin_url = base_url.rsplit("/", 1)[0] + "/postgres"
    test_url = base_url.rsplit("/", 1)[0] + f"/{TEST_DB_NAME}"

    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                f"WHERE datname = '{TEST_DB_NAME}' AND pid <> pg_backend_pid()"
            )
        )
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}"'))
        conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    admin.dispose()

    os.environ["DATABASE_URL"] = test_url
    # Los tests nunca emiten facturas de verdad, aunque el .env local tenga las
    # credenciales de Siigo: el que las necesita usa la fixture `siigo`.
    os.environ["INVOICE_ISSUER"] = "none"
    get_settings.cache_clear()

    from alembic import command
    from alembic.config import Config

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", test_url)
    command.upgrade(cfg, "head")

    # La migracion 7b636895d186 deja la version 2 de terminos, datos y cookies
    # como borradores. Los tests crean y publican sus propias versiones, y solo
    # puede haber un borrador por tipo: se anota cuales dejo (lo comprueba
    # `test_legal.py`) y se quitan.
    engine = create_engine(test_url)
    with engine.begin() as conn:
        SEEDED_LEGAL_DRAFTS.update(
            (kind, version)
            for kind, version in conn.execute(
                text("SELECT kind, version FROM legal_documents WHERE published_at IS NULL")
            )
        )
        conn.execute(text("DELETE FROM legal_documents WHERE published_at IS NULL"))
    engine.dispose()

    yield test_url

    get_settings.cache_clear()


@pytest.fixture
def outbox() -> Iterator[list]:
    """Los correos que la API "envio" durante el test, en orden.

    Sustituye el sender real por un `FakeEmailSender`: ningun test envia correo.
    """
    from app.core.email import FakeEmailSender, get_email_sender
    from app.main import app

    fake = FakeEmailSender()
    app.dependency_overrides[get_email_sender] = lambda: fake
    yield fake.sent
    app.dependency_overrides.pop(get_email_sender, None)


@pytest.fixture
def db(test_database: str) -> Iterator[object]:
    """Sesion directa a la base de test, para preparar o inspeccionar filas."""
    engine = create_engine(test_database, poolclass=None)
    with sessionmaker(bind=engine, future=True)() as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(test_database: str, outbox: list) -> Iterator[TestClient]:
    """Cliente HTTP con la sesion de DB apuntando a la base de test."""
    from app.db.session import get_db
    from app.main import app

    engine = create_engine(test_database, poolclass=None)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    def override_get_db() -> Iterator[object]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    from app.payments.base import UnconfiguredPaymentProvider, get_payment_provider

    app.dependency_overrides[get_db] = override_get_db
    # Sin pasarela, tenga lo que tenga el `.env` local: ningun test depende de
    # la configuracion de quien lo corre. El test que necesita un proveedor lo
    # pone encima (fixture `pasarela`).
    app.dependency_overrides[get_payment_provider] = UnconfiguredPaymentProvider
    # Igual con la verificacion contra bots: apagada, salvo en el test que la
    # prueba (test_bot_check.py).
    from app.core.bot_check import DisabledBotChecker, get_bot_checker

    app.dependency_overrides[get_bot_checker] = DisabledBotChecker
    with TestClient(app) as c:
        register_with_consents(c, test_database)
        yield c
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_payment_provider, None)
    app.dependency_overrides.pop(get_bot_checker, None)
    engine.dispose()


@pytest.fixture
def tipster(client: TestClient) -> Iterator[object]:
    """Tipster Page: su proveedor de verdad sobre un transporte HTTP simulado
    (`tipster_sandbox.py`). Es la pasarela del pago manual."""
    from app.main import app
    from app.payments.base import get_payment_provider
    from tests.api.tipster_sandbox import TipsterSandbox

    sandbox = TipsterSandbox()
    anterior = app.dependency_overrides.get(get_payment_provider)
    app.dependency_overrides[get_payment_provider] = lambda: sandbox.provider
    yield sandbox
    app.dependency_overrides[get_payment_provider] = anterior


@pytest.fixture
def pasarela(client: TestClient) -> Iterator[object]:
    """La pasarela simulada con controles (`pasarela_simulada.py`): la de la
    renovacion automatica y la anulacion, que Tipster Page no tiene."""
    from app.main import app
    from app.payments.base import get_payment_provider
    from tests.api.pasarela_simulada import PasarelaSimulada

    simulada = PasarelaSimulada()
    anterior = app.dependency_overrides.get(get_payment_provider)
    app.dependency_overrides[get_payment_provider] = lambda: simulada
    yield simulada
    app.dependency_overrides[get_payment_provider] = anterior


@pytest.fixture
def siigo(db, monkeypatch) -> Iterator[object]:
    """Siigo: el emisor de verdad sobre un transporte HTTP simulado
    (`siigo_sandbox.py`), con las tasas simuladas. Lo usan la tarea de fondo
    que sigue a un pago aprobado y el job."""
    from sqlalchemy import text as sql

    from app.core import exchange_rates
    from app.invoicing import base
    from tests.api.siigo_sandbox import SiigoSandbox, TasasSimuladas

    sandbox = SiigoSandbox()
    sandbox.tasas = TasasSimuladas()
    monkeypatch.setattr(base, "get_invoice_issuer", lambda: sandbox.issuer)
    monkeypatch.setattr(exchange_rates, "get_rate_sources", lambda: sandbox.tasas)
    # Una corrida emite todo lo pendiente: las facturas de otros tests no entran.
    db.execute(sql("DELETE FROM credit_notes"))
    db.execute(sql("DELETE FROM invoices"))
    db.execute(sql("DELETE FROM exchange_rates"))
    db.commit()
    yield sandbox
    db.rollback()
    db.execute(sql("DELETE FROM exchange_rates"))
    db.commit()


@pytest.fixture(autouse=True)
def clean_checkout_pages() -> Iterator[None]:
    """Las paginas de pago de un solo uso viven en memoria: se limpian entre tests."""
    from app.core import checkout_pages

    checkout_pages.clear()
    yield
    checkout_pages.clear()


def register_with_consents(client: TestClient, database_url: str) -> None:
    """Hace que `client.post("/auth/register", ...)` deje una cuenta lista para
    usar la mesa: con los documentos aceptados y con acceso.

    Desde la Fase 4 una cuenta nueva necesita dos cosas que casi ningun test
    trata: los consentimientos del registro (paso 2, §6.3) y que alguien le de
    acceso (paso 3, §2). Para no repetirlo en cada uno:

    - un registro que no menciona NINGUNO de los dos campos de consentimiento
      recibe los vigentes, y uno sin `first_names`, la identidad de `IDENTITY`;
    - y la cuenta queda como `invited` sin vencimiento, directo en la base.

    Ojo: la respuesta del registro se arma antes de ese cambio, asi que sigue
    diciendo `access_type: "none"`.

    Un test que SI trata de consentimientos o de acceso registra con
    `client.request("POST", "/auth/register", ...)`, que no pasa por aqui, o
    con `register_raw`.
    """
    original = client.post

    def post(url, *args, json=None, **kwargs):
        if url != "/auth/register" or not isinstance(json, dict):
            return original(url, *args, json=json, **kwargs)
        if "accepted_document_ids" not in json and "adult_confirmed" not in json:
            json = {**json, **consent_fields(client)}
        if "first_names" not in json:
            json = {**json, **IDENTITY}
        response = original(url, *args, json=json, **kwargs)
        if response.status_code == 201:
            engine = create_engine(database_url)
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE users SET access_type='invited' WHERE id=:id"),
                    {"id": response.json()["user"]["id"]},
                )
            engine.dispose()
        return response

    client.post = post  # type: ignore[method-assign]


def register_raw(client: TestClient, email: str, password: str = "clave-segura-123") -> dict:
    """Registra como lo hace un cliente real: con los consentimientos y SIN
    acceso (`access_type = none`). Para los tests de acceso."""
    r = client.request(
        "POST",
        "/auth/register",
        json={"email": email, "password": password, **consent_fields(client)},
    )
    assert r.status_code == 201, r.text
    return r.json()


# Los datos que el registro pide desde el 2026-12-18 (requerimientos del
# cliente, punto 1): nombres, documento y pais.
IDENTITY = {
    "first_names": "Ana María",
    "last_names": "Gómez",
    "country_code": "Co",
    "id_type": "13",
    "id_number": "1020304050",
}


def consent_fields(client: TestClient) -> dict:
    """Los campos de un registro valido: los consentimientos, con los documentos
    vigentes, y la identidad."""
    required = client.get("/legal/required").json()
    return {
        "accepted_document_ids": [d["id"] for d in required],
        "adult_confirmed": True,
        "loss_risk_acknowledged": True,
        **IDENTITY,
    }


@pytest.fixture(autouse=True)
def clean_rate_limit() -> Iterator[None]:
    """El limitador vive en memoria del proceso: se limpia entre tests."""
    from app.core import rate_limit

    rate_limit.reset_all()
    yield
    rate_limit.reset_all()


def _register(client, email: str, password: str = "clave-segura-123") -> dict:
    return client.post("/auth/register", json={"email": email, "password": password}).json()


@pytest.fixture
def user_token(client) -> str:
    """Access token de un usuario normal con acceso a la mesa (`invited`)."""
    import uuid

    return _register(client, f"user-{uuid.uuid4().hex[:12]}@ejemplo.com")["access_token"]


@pytest.fixture
def admin_token(client, test_database: str) -> str:
    """Access token de un usuario promovido a admin directamente en la base."""
    import uuid

    email = f"admin-{uuid.uuid4().hex[:12]}@ejemplo.com"
    _register(client, email)
    engine = create_engine(test_database)
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET role='admin' WHERE email=:e"), {"e": email})
    engine.dispose()
    return client.post(
        "/auth/login", json={"email": email, "password": "clave-segura-123"}
    ).json()["access_token"]


# Lo que no es juego y por eso no exige `RequireAccess`. Lo usan los dos tests
# que recorren todas las rutas de juego (acceso y consentimiento).
OPEN_PREFIXES = (
    "/auth",
    "/legal",
    "/admin",
    # Planes y cotizacion: los usa justo quien todavia no tiene acceso.
    "/plans",
    "/billing",
    # El webhook lo autentica la firma del evento, no una cuenta.
    "/webhooks",
    # Pasarela simulada: solo responde con PAYMENT_PROVIDER=fake.
    "/dev",
    # Los escudos: un <img> no manda la sesion (`api/v1/sports_images.py`).
    "/images/sports/",
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def game_body(name: str, game_type: str, sufijo: str, **overrides: object) -> dict:
    """Cuerpo de `POST /admin/games` para un juego de prueba, activo.

    El slug sale del tipo: minusculas y guiones, como pide la URL.
    """
    return {
        "name": f"{name} {sufijo}",
        "type": f"{game_type}_{sufijo}",
        "slug": f"{game_type}-{sufijo}".replace("_", "-").lower(),
        "module": "discrete_outcome",
        "status": "active",
        "reason": "Juego de prueba",
        **overrides,
    }


#: Variante minima de dos resultados para los tests que insertan mesas a mano.
VARIANT_CONFIG = {
    "possible_outcomes": ["1", "2"],
    "categories": [
        {"id": "x", "label": "X", "groups": {"a": {"outcomes": ["1"], "payout": 1}}}
    ],
}


@pytest.fixture
def variant_id(client: TestClient, admin_token: str) -> str:
    import uuid

    sufijo = uuid.uuid4().hex[:8]
    game = client.post(
        "/admin/games",
        json=game_body("Juego", "tipo", sufijo),
        headers=auth(admin_token),
    ).json()
    return client.post(
        f"/admin/games/{game['id']}/variants",
        json={"name": "v1", "house_edge": 0.027, "config": VARIANT_CONFIG},
        headers=auth(admin_token),
    ).json()["id"]


@pytest.fixture
def owner(client: TestClient) -> dict:
    """Una cuenta normal: su correo, su token y su id."""
    import uuid

    email = f"duenio-{uuid.uuid4().hex[:10]}@ejemplo.com"
    token = _register(client, email)["access_token"]
    user_id = client.get("/auth/me", headers=auth(token)).json()["id"]
    return {"email": email, "token": token, "id": user_id}


@pytest.fixture
def deportes_abierto(db) -> Iterator[None]:
    antes = db.execute(text("SELECT status FROM games WHERE module = 'sports'")).scalar_one()
    db.execute(text("UPDATE games SET status = 'active' WHERE module = 'sports'"))
    db.commit()
    yield
    db.execute(text("UPDATE games SET status = :s WHERE module = 'sports'"), {"s": antes})
    db.commit()
