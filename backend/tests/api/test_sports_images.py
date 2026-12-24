"""Escudos y fotos servidos por nuestra API (correcciones del cliente, D7)."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.core import sports_images
from app.core.sports_images import look_up_photos, refresh_images
from app.core.sports_ingest import ingest, sync_competitions
from app.engine.sports.markets import Sport
from app.models import SportsCompetition, SportsEvent, SportsImage, SportsParticipant
from app.sports_data.base import CompetitionData, EventData, SportsProviderError
from app.sports_data.fake import FakeSportsProvider
from app.sports_data.images import ImageDownloader
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, _ahora

AHORA = datetime(2032, 4, 12, 12, 0, tzinfo=UTC)
LOGOS = "https://media.api-sports.io/football"


def _png(color: str = "red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (150, 150), color).save(out, "PNG")
    return out.getvalue()


class Cdn:
    """El servidor de imagenes: lo que no se le cargue es 404."""

    def __init__(self) -> None:
        self.archivos: dict[str, bytes | int] = {}
        self.pedidas: list[str] = []
        self.descarga = ImageDownloader(transport=httpx.MockTransport(self._responde))

    def _responde(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.pedidas.append(url)
        dato = self.archivos.get(url, 404)
        return httpx.Response(dato) if isinstance(dato, int) else httpx.Response(200, content=dato)


@pytest.fixture
def cdn(db) -> Cdn:
    """Solo cuentan las direcciones del test: lo que dejaron otros se quita."""
    db.query(SportsParticipant).update({"image_url": None})
    db.query(SportsCompetition).update({"image_url": None})
    db.query(SportsImage).delete()
    db.commit()
    return Cdn()


def _url(que: str = "teams") -> str:
    return f"{LOGOS}/{que}/{uuid.uuid4().hex[:10]}.png"


def _partido(
    db, *, empieza: datetime = AHORA + timedelta(hours=5), encendida: bool = True, estado: str = "scheduled",
    deporte: str = "football", proveedor: str | None = None,
) -> tuple[SportsEvent, SportsCompetition, SportsParticipant, SportsParticipant]:  # fmt: skip
    sufijo = uuid.uuid4().hex[:8]
    proveedor = proveedor or f"fake-{sufijo}"
    liga = SportsCompetition(
        sport=deporte, provider=proveedor, provider_ref=f"liga-{sufijo}", name="Liga", season="2032", enabled=encendida
    )
    lados = [
        SportsParticipant(
            sport=deporte, provider=proveedor, provider_ref=f"{lado}-{sufijo}", name=lado,
            kind="player" if deporte == "tennis" else "team",
        )  # fmt: skip
        for lado in ("Local", "Visita")
    ]
    db.add_all([liga, *lados])
    db.flush()
    ev = SportsEvent(
        competition_id=liga.id, provider_ref=f"p-{sufijo}", starts_at=empieza, status=estado,
        home_id=lados[0].id, away_id=lados[1].id,
    )  # fmt: skip
    db.add(ev)
    db.commit()
    return ev, liga, lados[0], lados[1]


def _con_escudo(db, **kw) -> str:
    url = _url()
    _, _, local, _ = _partido(db, **kw)
    local.image_url = url
    db.commit()
    return url


def _copia(db, url: str) -> SportsImage | None:
    db.expire_all()
    return db.scalar(select(SportsImage).where(SportsImage.source_url == url))


# ---------- La ingesta guarda la direccion ----------


def test_el_calendario_guarda_el_escudo_de_cada_equipo_y_no_lo_borra(db) -> None:
    proveedor = FakeSportsProvider(name=f"fake-{uuid.uuid4().hex[:8]}")
    liga = SportsCompetition(
        sport="football", provider=proveedor.name, provider_ref="39", name="Liga", season="2032", enabled=True
    )
    db.add(liga)
    db.commit()
    local, visita = _url(), _url()

    def llega(home: tuple[str, str | None], away: tuple[str, str | None]) -> None:
        proveedor.events["p1"] = EventData(
            provider_ref="p1", competition_ref="39", season="2032", starts_at=AHORA + timedelta(hours=3),
            status="scheduled", home_ref=home[0], home_name=home[0], away_ref=away[0], away_name=away[0],
            home_image_url=home[1], away_image_url=away[1],
        )  # fmt: skip
        ingest(db, proveedor, Sport.football, AHORA)
        db.expire_all()

    def escudos() -> dict[str, str | None]:
        filas = db.scalars(select(SportsParticipant).where(SportsParticipant.provider == proveedor.name))
        return {p.provider_ref: p.image_url for p in filas}

    llega(("A", local), ("B", visita))
    assert escudos() == {"A": local, "B": visita}
    llega(("A", None), ("B", None))
    assert escudos() == {"A": local, "B": visita}
    # Con los lados al reves, cada escudo sigue con su equipo.
    nuevo = _url()
    llega(("B", visita), ("A", nuevo))
    assert escudos() == {"A": nuevo, "B": visita}


def test_las_ligas_guardan_su_logo_tambien_las_que_ya_estaban(db) -> None:
    proveedor = FakeSportsProvider(name=f"fake-{uuid.uuid4().hex[:8]}")
    logo = _url("leagues")

    def llega(url: str | None) -> str | None:
        proveedor.competitions_data[Sport.football] = [
            CompetitionData(Sport.football, "39", "Liga", None, "2032", image_url=url)
        ]
        sync_competitions(db, proveedor, Sport.football)
        db.expire_all()
        return db.scalar(select(SportsCompetition.image_url).where(SportsCompetition.provider == proveedor.name))

    assert llega(None) is None
    assert llega(logo) == logo
    assert llega(None) == logo


# ---------- La copia ----------


def test_se_guarda_una_copia_chica_y_no_se_vuelve_a_pedir(db, cdn: Cdn) -> None:
    url = _con_escudo(db)
    cdn.archivos[url] = _png()
    assert refresh_images(db, cdn.descarga, AHORA) == (1, 0)
    copia = _copia(db, url)
    assert copia is not None and copia.content is not None
    assert Image.open(io.BytesIO(copia.content)).size == (128, 128)
    assert refresh_images(db, cdn.descarga, AHORA + timedelta(days=30)) == (0, 0)
    assert cdn.pedidas == [url]


def test_solo_se_bajan_las_de_los_partidos_por_jugar_de_ligas_encendidas(db, cdn: Cdn) -> None:
    liga_encendida, liga_apagada = _url("leagues"), _url("leagues")
    _, encendida, _, _ = _partido(db)
    encendida.image_url = liga_encendida
    _, apagada, _, _ = _partido(db, encendida=False)
    apagada.image_url = liga_apagada
    db.commit()
    en_juego = _con_escudo(db, estado="live", empieza=AHORA - timedelta(hours=1))
    por_jugar = _con_escudo(db)
    _con_escudo(db, encendida=False)
    _con_escudo(db, estado="finished", empieza=AHORA - timedelta(days=3))
    refresh_images(db, cdn.descarga, AHORA)
    assert set(cdn.pedidas) == {liga_encendida, en_juego, por_jugar}


def test_primero_las_ligas_y_los_partidos_mas_cercanos_hasta_el_tope(db, cdn: Cdn) -> None:
    lejos = _con_escudo(db, empieza=AHORA + timedelta(days=3))
    cerca = _con_escudo(db, empieza=AHORA + timedelta(hours=1))
    _, liga, _, _ = _partido(db, empieza=AHORA + timedelta(days=5))
    liga.image_url = _url("leagues")
    db.commit()
    refresh_images(db, cdn.descarga, AHORA, limit=2)
    assert cdn.pedidas == [liga.image_url, cerca]
    refresh_images(db, cdn.descarga, AHORA, limit=2)
    assert cdn.pedidas[2:] == [lejos]


def test_un_escudo_que_falta_se_vuelve_a_buscar_a_la_semana(db, cdn: Cdn) -> None:
    url = _con_escudo(db)
    refresh_images(db, cdn.descarga, AHORA)
    copia = _copia(db, url)
    assert copia is not None and copia.content is None
    refresh_images(db, cdn.descarga, AHORA + timedelta(hours=1))
    assert len(cdn.pedidas) == 1
    cdn.archivos[url] = _png()
    db.query(SportsEvent).update({"starts_at": AHORA + timedelta(days=8, hours=1)})
    db.commit()
    refresh_images(db, cdn.descarga, AHORA + timedelta(days=8))
    copia = _copia(db, url)
    assert copia is not None and copia.content is not None


def test_a_los_90_dias_se_actualiza_y_si_ya_no_esta_queda_la_que_habia(db, cdn: Cdn) -> None:
    ev, _, local, _ = _partido(db)
    local.image_url = url = _url()
    db.commit()
    cdn.archivos[url] = _png("red")
    refresh_images(db, cdn.descarga, AHORA)
    primera = _copia(db, url).content

    luego = AHORA + timedelta(days=91)
    ev.starts_at = luego + timedelta(hours=3)
    db.commit()
    cdn.archivos[url] = _png("blue")
    refresh_images(db, cdn.descarga, luego)
    segunda = _copia(db, url).content
    assert segunda != primera

    luego += timedelta(days=91)
    ev.starts_at = luego + timedelta(hours=3)
    db.commit()
    del cdn.archivos[url]
    refresh_images(db, cdn.descarga, luego)
    assert _copia(db, url).content == segunda


def test_un_fallo_pasajero_no_se_anota_y_varios_seguidos_paran_la_corrida(db, cdn: Cdn) -> None:
    urls = [_con_escudo(db, empieza=AHORA + timedelta(hours=1 + i)) for i in range(5)]
    for url in urls:
        cdn.archivos[url] = 503
    assert refresh_images(db, cdn.descarga, AHORA) == (0, 3)
    assert len(cdn.pedidas) == 3
    assert all(_copia(db, url) is None for url in urls)
    for url in urls:
        cdn.archivos[url] = _png()
    assert refresh_images(db, cdn.descarga, AHORA) == (5, 0)


def test_la_descarga_tiene_un_tope_de_tiempo(db, cdn: Cdn, monkeypatch) -> None:
    for _ in range(3):
        _con_escudo(db)
    reloj = iter(range(0, 10_000, 40))
    monkeypatch.setattr(sports_images, "monotonic", lambda: next(reloj))
    refresh_images(db, cdn.descarga, AHORA, seconds=60)
    assert len(cdn.pedidas) == 1


# ---------- Las fotos del tenis ----------


class ProveedorConFotos(FakeSportsProvider):
    def __init__(self) -> None:
        super().__init__(name=f"fake-{uuid.uuid4().hex[:8]}")
        self.fotos: dict[str, str] = {}
        self.preguntas: list[str] = []
        self.caido = False

    def photo_url(self, player_ref: str) -> str | None:
        self.preguntas.append(player_ref)
        if self.caido:
            raise SportsProviderError("caido")
        return self.fotos.get(player_ref)


def test_la_foto_de_cada_tenista_se_pregunta_una_vez(db) -> None:
    proveedor = ProveedorConFotos()
    _, _, local, visita = _partido(db, deporte="tennis", proveedor=proveedor.name)
    foto = "https://api.citoapi.com/api/v1/public/tennis/players/atp_1.jpg"
    proveedor.fotos[local.provider_ref] = foto
    assert look_up_photos(db, proveedor, AHORA) == 1
    db.refresh(local)
    db.refresh(visita)
    assert (local.image_url, visita.image_url) == (foto, None)
    look_up_photos(db, proveedor, AHORA + timedelta(minutes=15))
    assert sorted(proveedor.preguntas) == sorted([local.provider_ref, visita.provider_ref])


def test_las_fotos_tienen_tope_por_corrida_y_empiezan_por_lo_mas_cercano(db) -> None:
    proveedor = ProveedorConFotos()
    _, _, tarde, _ = _partido(db, deporte="tennis", proveedor=proveedor.name, empieza=AHORA + timedelta(days=2))
    _, _, a, b = _partido(db, deporte="tennis", proveedor=proveedor.name, empieza=AHORA + timedelta(hours=2))
    look_up_photos(db, proveedor, AHORA, limit=2)
    assert set(proveedor.preguntas) == {a.provider_ref, b.provider_ref}
    look_up_photos(db, proveedor, AHORA, limit=2)
    assert tarde.provider_ref in proveedor.preguntas


def test_con_el_proveedor_caido_se_deja_para_la_siguiente(db) -> None:
    proveedor = ProveedorConFotos()
    proveedor.caido = True
    _, _, local, _ = _partido(db, deporte="tennis", proveedor=proveedor.name)
    assert look_up_photos(db, proveedor, AHORA) == 0
    assert len(proveedor.preguntas) == 1
    db.refresh(local)
    # Con hora: si uno solo falla siempre, no puede tapar a los demas.
    assert sum(p.image_checked_at is not None for p in db.scalars(
        select(SportsParticipant).where(SportsParticipant.provider == proveedor.name))) == 1  # fmt: skip


def test_un_proveedor_sin_fotos_no_hace_nada(db) -> None:
    assert look_up_photos(db, FakeSportsProvider(name=f"fake-{uuid.uuid4().hex[:8]}"), AHORA) == 0


# ---------- La API ----------


def test_el_partido_trae_las_imagenes_y_se_sirven_sin_sesion(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch, cdn: Cdn
) -> None:
    ahora = _ahora(monkeypatch, 27)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    escudo, falta, logo = _url(), _url(), _url("leagues")
    liga.equipos["A"].image_url, liga.equipos["B"].image_url, liga.comp.image_url = escudo, falta, logo
    db.commit()
    cdn.archivos |= {escudo: _png("red"), logo: _png("blue")}

    def partido() -> dict:
        r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token))
        assert r.status_code == 200, r.text
        return r.json()["event"]

    antes = partido()
    assert (antes["home_image"], antes["away_image"], antes["competition"]["image"]) == (None, None, None)
    refresh_images(db, cdn.descarga, ahora)
    evento = partido()
    assert evento["away_image"] is None
    assert evento["home_image"] == f"/images/sports/{_copia(db, escudo).id}"
    assert evento["competition"]["image"] == f"/images/sports/{_copia(db, logo).id}"

    r = client.get(evento["home_image"])
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/webp"
    assert r.content == _copia(db, escudo).content
    assert r.headers["cache-control"] == "public, max-age=604800"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    igual = client.get(evento["home_image"], headers={"if-none-match": r.headers["etag"]})
    assert (igual.status_code, igual.content) == (304, b"")

    # La que no tiene copia, y una que no existe.
    assert client.get(f"/images/sports/{_copia(db, falta).id}").status_code == 404
    assert client.get(f"/images/sports/{uuid.uuid4()}").status_code == 404
