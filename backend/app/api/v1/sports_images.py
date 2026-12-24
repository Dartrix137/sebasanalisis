"""`GET /images/sports/{image_id}`: la copia de un escudo, un logo de liga o una foto.

**Publica a proposito** (2026-12-24): un `<img>` no puede mandar la sesion, que va
en una cabecera. Va fuera de `/sports`, que sigue cerrado hasta publicar el juego.
El id es al azar y solo aparece en las respuestas de `/sports`, asi que sin entrar
a deportes no hay como conocerlo; y lo unico que hay detras es la imagen.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Response, status

from app.api.deps import DbSession
from app.models import SportsImage

router = APIRouter(prefix="/images", tags=["images"])

_WEEK = 7 * 24 * 3600


@router.get(
    "/sports/{image_id}",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}, 304: {"description": "No cambio"}},
)
def sports_image(
    image_id: uuid.UUID, db: DbSession, if_none_match: Annotated[str | None, Header()] = None
) -> Response:
    """La imagen, en WebP. El navegador la guarda una semana."""
    image = db.get(SportsImage, image_id)
    if image is None or image.content is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Esa imagen no existe")
    headers = {
        "ETag": f'"{hashlib.sha256(image.content).hexdigest()[:32]}"',
        "Cache-Control": f"public, max-age={_WEEK}",
        "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    }
    if if_none_match == headers["ETag"]:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(image.content, media_type="image/webp", headers=headers)
