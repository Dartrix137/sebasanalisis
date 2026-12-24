"""Escudos de equipos y ligas, y fotos de tenistas (correcciones del cliente, D7).

El navegador nunca los pide al proveedor: la ingesta los baja, guarda una copia
reducida (`core/sports_images.py`) y los sirve nuestra API.

De donde salen, comprobado con respuestas reales el 2026-12-24:

- **api-sports** manda la URL en cada equipo y cada liga (`logo`), en
  `media.api-sports.io`. Bajarlas no pide llave ni gasto la cuota del dia (50
  descargas entre dos consultas, y el contador bajo en una). De unas 3.550 de
  tres dias, 92 dieron 404; algunas son JPEG o GIF con nombre `.png`; y cuando no tiene
  el escudo manda, con respuesta 200, un aviso ("image not available", "official
  logo soon" o un escudo vacio). Esos avisos son `GENERIC`: sin ellos, la pantalla
  pondria una camara gris en lugar de las iniciales. Otros archivos repetidos son
  escudos de verdad (una liga con varios grupos): por eso la lista es fija y no
  "lo que se repite".
- **Cito** da la foto del jugador en `/players/{id}` (`proxied_image_url`), sin
  llave para bajarla. En una muestra de la primera semana de noviembre la tenian
  31 de 35 de la ATP y 35 de 35 de la WTA. Alguna es de un premio, con dos
  personas: una foto mas ancha que alta no se usa.

Los originales pesan 70 KB de media y hasta 440: la copia es WebP de 128
pixeles como mucho, unos 6 KB. Volver a codificarla tambien asegura que lo que servimos es
una imagen y nada mas.
"""

from __future__ import annotations

import hashlib
import io
from urllib.parse import urlsplit

import httpx
from PIL import Image

from app.sports_data.base import SportsProviderError

_LOGOS = "media.api-sports.io"
_PHOTOS = "api.citoapi.com"
MAX_URL = 300
MAX_BYTES = 3_000_000
_MAX_PIXELS = 16_000_000
_MAX_SIDE = 128
#: Una foto mas ancha que esto por su alto no es un retrato.
_MAX_PORTRAIT_RATIO = 1.2
_FORMATS = ("PNG", "JPEG", "WEBP", "GIF")

#: Los avisos de "sin escudo" de api-sports (sha256 del archivo).
GENERIC = frozenset(
    {
        # "image not available", con una camara.
        "7670cc2d08b0b4a846ac6ec076c99d3767c4d2b9322e2d31cd05871422ddbbda",
        "72f0bbb253ab54961cd5d66148e55aceb3e6bc9823da43e57a6e0812e5427430",
        # "official logo soon".
        "78e6132b4b2566fbab177137480d0f883aee9c2370bd9a668787263c1a2d9138",
        # Un escudo vacio.
        "a2cea5dc38d2802f6f45317809cba250357b375cd3ba0373754fa9b4938f453b",
        "b602abdd01273f6dd29855a6aed585747243148768da4a5a54e3cebd9989fd36",
    }
)


def image_url(value: object) -> str | None:
    """La direccion de una imagen, si es de uno de los dos proveedores; None si no.

    El servidor la va a pedir: una direccion que llega en un JSON ajeno no puede
    llevarlo a otra maquina."""
    if not isinstance(value, str) or not value or len(value) > MAX_URL:
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    # `netloc` completo: con usuario o con puerto no coincide.
    return value if parts.scheme == "https" and parts.netloc in (_LOGOS, _PHOTOS) else None


def is_photo(url: str) -> bool:
    return urlsplit(url).netloc == _PHOTOS


def to_webp(data: bytes, *, portrait: bool = False) -> bytes | None:
    """La copia que se guarda; None si no es una imagen, o no es la de ese equipo."""
    if hashlib.sha256(data).hexdigest() in GENERIC:
        return None
    try:
        with Image.open(io.BytesIO(data), formats=_FORMATS) as image:
            width, height = image.size
            # Antes de abrirla: el archivo de una imagen enorme puede ser muy chico.
            if width * height > _MAX_PIXELS or (portrait and width > height * _MAX_PORTRAIT_RATIO):
                return None
            copy = image.convert("RGBA")
        if portrait:
            # El cuadro de arriba, donde esta la cara: muchas son de medio cuerpo.
            copy = copy.crop((0, 0, width, min(width, height)))
        copy.thumbnail((_MAX_SIDE, _MAX_SIDE))
        out = io.BytesIO()
        copy.save(out, "WEBP", quality=85)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
    return out.getvalue()


class ImageDownloader:
    """Baja una imagen de un proveedor, sin ninguna llave y sin seguir redirecciones."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._client = httpx.Client(
            timeout=httpx.Timeout(10.0, connect=5.0), transport=transport, follow_redirects=False
        )

    def get(self, url: str) -> bytes | None:
        """El archivo, o None si no lo hay. Un fallo pasajero es `SportsProviderError`."""
        if image_url(url) is None:
            return None
        try:
            with self._client.stream("GET", url) as response:
                if response.status_code == 429 or response.status_code >= 500:
                    raise SportsProviderError(f"imagen: HTTP {response.status_code}")
                if response.status_code != 200:
                    return None
                data = bytearray()
                for chunk in response.iter_bytes():
                    data += chunk
                    if len(data) > MAX_BYTES:
                        return None
                return bytes(data)
        except httpx.HTTPError as exc:
            raise SportsProviderError(f"imagen: {type(exc).__name__}") from None
