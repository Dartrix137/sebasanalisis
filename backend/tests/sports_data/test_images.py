"""Escudos y fotos: que URL se acepta, como se descarga y como queda la copia.
Ningun test sale a la red."""

from __future__ import annotations

import hashlib
import io

import httpx
import pytest
from PIL import Image

from app.sports_data import images
from app.sports_data.base import SportsProviderError
from app.sports_data.images import ImageDownloader, image_url, is_photo, to_webp

ESCUDO = "https://media.api-sports.io/football/teams/33.png"
FOTO = "https://api.citoapi.com/api/v1/public/tennis/players/atp_207989-p1.jpg"


def _imagen(ancho: int = 150, alto: int = 150, formato: str = "PNG", color: str = "red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (ancho, alto), color).save(out, formato)
    return out.getvalue()


def _abrir(webp: bytes | None) -> Image.Image:
    assert webp is not None
    return Image.open(io.BytesIO(webp))


@pytest.mark.parametrize("url", [ESCUDO, FOTO])
def test_se_aceptan_las_imagenes_de_los_dos_proveedores(url: str) -> None:
    assert image_url(url) == url


@pytest.mark.parametrize(
    "valor",
    [
        None,
        "",
        33,
        "http://media.api-sports.io/football/teams/33.png",
        "https://otro.example/33.png",
        "https://media.api-sports.io@otro.example/33.png",
        "https://media.api-sports.io.otro.example/33.png",
        "https://media.api-sports.io:8443/33.png",
        "https://127.0.0.1/33.png",
        "https://media.api-sports.io/" + "a" * 300,
        "https://[mal",
    ],
)
def test_cualquier_otra_direccion_se_descarta(valor: object) -> None:
    assert image_url(valor) is None


def test_la_copia_es_webp_y_de_128_como_mucho() -> None:
    copia = _abrir(to_webp(_imagen(600, 300)))
    assert (copia.format, copia.size) == ("WEBP", (128, 64))


def test_una_imagen_chica_no_se_agranda() -> None:
    assert _abrir(to_webp(_imagen(40, 50))).size == (40, 50)


@pytest.mark.parametrize("formato", ["JPEG", "GIF"])
def test_otro_formato_con_nombre_de_png_sirve(formato: str) -> None:
    assert _abrir(to_webp(_imagen(formato=formato))).size == (128, 128)


def test_la_transparencia_se_conserva() -> None:
    out = io.BytesIO()
    Image.new("RGBA", (150, 150), (0, 0, 0, 0)).save(out, "PNG")
    assert _abrir(to_webp(out.getvalue())).convert("RGBA").getpixel((5, 5))[3] == 0


@pytest.mark.parametrize(
    "datos",
    [b"", b"<html><body>404</body></html>", b'<svg xmlns="http://www.w3.org/2000/svg"/>', _imagen()[:60], _imagen(formato="BMP")],
    ids=["vacio", "html", "svg", "cortado", "bmp"],
)
def test_lo_que_no_es_una_imagen_admitida_no_sirve(datos: bytes) -> None:
    assert to_webp(datos) is None


def test_una_imagen_enorme_no_se_abre() -> None:
    out = io.BytesIO()
    Image.new("1", (9000, 9000)).save(out, "PNG")
    assert to_webp(out.getvalue()) is None


def test_un_aviso_generico_del_proveedor_no_es_un_escudo(monkeypatch: pytest.MonkeyPatch) -> None:
    aviso = _imagen(color="gray")
    assert to_webp(aviso) is not None
    monkeypatch.setattr(images, "GENERIC", frozenset({hashlib.sha256(aviso).hexdigest()}))
    assert to_webp(aviso) is None


def test_una_foto_mas_ancha_que_alta_no_es_un_retrato() -> None:
    assert is_photo(FOTO) and not is_photo(ESCUDO)
    ancha = _imagen(500, 315)
    assert to_webp(ancha, portrait=True) is None
    assert to_webp(ancha) is not None


def test_de_un_retrato_queda_el_cuadro_de_arriba() -> None:
    foto = Image.new("RGB", (300, 600), "blue")
    foto.paste("red", (0, 0, 300, 300))
    out = io.BytesIO()
    foto.save(out, "PNG")
    copia = _abrir(to_webp(out.getvalue(), portrait=True)).convert("RGB")
    assert copia.size == (128, 128)
    rojo, _, azul = copia.getpixel((64, 120))
    assert rojo > 200 and azul < 60


def _baja(respuesta: httpx.Response | Exception) -> tuple[ImageDownloader, list[httpx.Request]]:
    pedidas: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        pedidas.append(request)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    return ImageDownloader(transport=httpx.MockTransport(responder)), pedidas


def test_descarga_sin_la_llave_de_ningun_proveedor() -> None:
    baja, pedidas = _baja(httpx.Response(200, content=b"datos"))
    assert baja.get(ESCUDO) == b"datos"
    assert not {"x-apisports-key", "x-api-key", "authorization"} & set(pedidas[0].headers)


def test_404_y_redirecciones_son_que_no_hay_imagen() -> None:
    assert _baja(httpx.Response(404))[0].get(ESCUDO) is None
    baja, pedidas = _baja(httpx.Response(302, headers={"location": "http://127.0.0.1/"}))
    assert baja.get(ESCUDO) is None
    assert len(pedidas) == 1


def test_una_descarga_demasiado_grande_se_corta() -> None:
    assert _baja(httpx.Response(200, content=b"x" * (images.MAX_BYTES + 1)))[0].get(ESCUDO) is None


@pytest.mark.parametrize("fallo", [httpx.Response(500), httpx.Response(429), httpx.ConnectError("caido")])
def test_un_fallo_pasajero_es_un_error_y_no_una_imagen_que_falta(fallo: httpx.Response | Exception) -> None:
    with pytest.raises(SportsProviderError):
        _baja(fallo)[0].get(ESCUDO)


def test_no_descarga_de_otro_servidor() -> None:
    baja, pedidas = _baja(httpx.Response(200, content=b"x"))
    assert baja.get("https://otro.example/33.png") is None
    assert pedidas == []
