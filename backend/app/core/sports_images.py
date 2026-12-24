"""La copia de los escudos y las fotos (correcciones del cliente, D7).

Lo corre el job de la ingesta, con su candado (`scripts/run_sports_ingest.py`):

1. `look_up_photos`: el calendario del tenis no trae la foto; se pregunta una vez
   por jugador (una consulta del proveedor cada una, `PHOTOS_PER_RUN` por corrida).
2. `refresh_images`: baja lo que falte de las ligas encendidas y de los equipos con
   partido por jugar. Los escudos no gastan la cuota de api-sports
   (`sports_data/images.py`).

Una imagen que el proveedor no tiene queda anotada sin contenido y se vuelve a
buscar a la semana; mientras tanto la pantalla pone las iniciales. Una copia buena
se renueva a los 90 dias, y si para entonces ya no esta, queda la que habia. Son un
adorno: un fallo no marca la corrida como fallida.

Las copias viven en la base y no en el disco: el contenedor se reemplaza en cada
despliegue. Son unos 6 KB cada una.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from time import monotonic

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import SportsCompetition, SportsEvent, SportsImage, SportsParticipant
from app.sports_data.base import PlayerPhotos, SportsDataProvider, SportsProviderError
from app.sports_data.images import ImageDownloader, is_photo, to_webp

logger = logging.getLogger("app.sports_ingest")

IMAGES_PER_RUN = 150
IMAGES_SECONDS = 60.0
PHOTOS_PER_RUN = 40
REFRESH = timedelta(days=90)
RETRY_MISSING = timedelta(days=7)
#: Fallos seguidos con los que se deja para la corrida siguiente.
_MAX_FAILURES = 3
#: Un partido en juego sigue en pantalla: los que empezaron hace menos de esto.
_STILL_PLAYING = timedelta(hours=6)


def _upcoming(now: datetime) -> tuple:
    return (
        SportsCompetition.enabled.is_(True),
        SportsEvent.status.in_(("scheduled", "live")),
        SportsEvent.starts_at > now - _STILL_PLAYING,
    )


def look_up_photos(
    db: Session, provider: SportsDataProvider, now: datetime, limit: int = PHOTOS_PER_RUN
) -> int:
    """Pregunta la foto de los jugadores con partido por jugar. Devuelve cuantas encontro."""
    if not isinstance(provider, PlayerPhotos):
        return 0
    checked = SportsParticipant.image_checked_at
    players = db.scalars(
        select(SportsParticipant)
        .join(SportsEvent, or_(SportsParticipant.id == SportsEvent.home_id, SportsParticipant.id == SportsEvent.away_id))
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            *_upcoming(now),
            SportsParticipant.provider == provider.name,
            SportsParticipant.kind == "player",
            or_(
                checked.is_(None),
                checked < now - REFRESH,
                SportsParticipant.image_url.is_(None) & (checked < now - RETRY_MISSING),
            ),
        )
        .group_by(SportsParticipant.id)
        .order_by(func.min(SportsEvent.starts_at), SportsParticipant.id)
        .limit(limit)
    ).all()
    found = 0
    for player in players:
        # Anotada antes de saber si salio bien: uno que falla siempre no tapa a los demas.
        player.image_checked_at = now
        try:
            url = provider.photo_url(player.provider_ref)
        except SportsProviderError as exc:
            db.commit()
            logger.warning("Fotos: %s: %s", player.provider_ref, exc)
            break
        if url is not None:
            player.image_url = url
            found += 1
        db.commit()
    return found


def _due(db: Session, now: datetime, limit: int) -> list[str]:
    """Las direcciones que toca bajar: las ligas y, detras, los equipos por cercania del partido."""
    pending = or_(
        SportsImage.id.is_(None),
        SportsImage.checked_at < now - REFRESH,
        SportsImage.content.is_(None) & (SportsImage.checked_at < now - RETRY_MISSING),
    )
    leagues = db.scalars(
        select(SportsCompetition.image_url)
        .outerjoin(SportsImage, SportsImage.source_url == SportsCompetition.image_url)
        .where(SportsCompetition.enabled.is_(True), SportsCompetition.image_url.is_not(None), pending)
        .distinct()
        .order_by(SportsCompetition.image_url)
        .limit(limit)
    ).all()
    teams = db.scalars(
        select(SportsParticipant.image_url)
        .join(SportsEvent, or_(SportsParticipant.id == SportsEvent.home_id, SportsParticipant.id == SportsEvent.away_id))
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .outerjoin(SportsImage, SportsImage.source_url == SportsParticipant.image_url)
        .where(*_upcoming(now), SportsParticipant.image_url.is_not(None), pending)
        .group_by(SportsParticipant.image_url)
        .order_by(func.min(SportsEvent.starts_at), SportsParticipant.image_url)
        .limit(limit)
    ).all()
    return [url for url in dict.fromkeys((*leagues, *teams)) if url is not None][:limit]


def refresh_images(
    db: Session,
    downloader: ImageDownloader,
    now: datetime,
    limit: int = IMAGES_PER_RUN,
    seconds: float = IMAGES_SECONDS,
) -> tuple[int, int]:
    """Baja las que faltan. Devuelve cuantas se revisaron y cuantas fallaron."""
    urls = _due(db, now, limit)
    db.commit()  # ninguna transaccion abierta durante las descargas
    deadline = monotonic() + seconds
    done = failures = in_a_row = 0
    for url in urls:
        if monotonic() >= deadline or in_a_row >= _MAX_FAILURES:
            break
        try:
            data = downloader.get(url)
        except SportsProviderError as exc:
            failures += 1
            in_a_row += 1
            logger.warning("Imagenes: %s: %s", url, exc)
            continue
        in_a_row = 0
        content = None if data is None else to_webp(data, portrait=is_photo(url))
        image = db.scalar(select(SportsImage).where(SportsImage.source_url == url))
        if image is None:
            image = SportsImage(source_url=url)
            db.add(image)
        image.checked_at = now
        if content is not None:
            image.content = content
        db.commit()
        done += 1
    return done, failures


def image_paths(db: Session, urls: Iterable[str | None]) -> dict[str, str]:
    """La ruta de nuestra API de cada direccion con copia; las demas no estan."""
    wanted = {url for url in urls if url}
    if not wanted:
        return {}
    rows = db.execute(
        select(SportsImage.source_url, SportsImage.id).where(
            SportsImage.source_url.in_(wanted), SportsImage.content.is_not(None)
        )
    )
    return {url: image_path(image_id) for url, image_id in rows.tuples()}


def image_path(image_id: uuid.UUID) -> str:
    return f"/images/sports/{image_id}"
