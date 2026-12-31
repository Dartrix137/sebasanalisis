"""Las guias de uso de cada juego: videos de YouTube y sus PDF (2026-11-12).

Decidido por el usuario: los videos van en YouTube como "no listados", y se
incrustan desde `www.youtube-nocookie.com` (el modo de privacidad mejorada); el
PDF de la ruleta va en Cloudinary. Los dos son terceros: estan en las politicas de
cookies y de datos, y cambiar de proveedor pide una version nueva de esas politicas.

Los PDF de deportes los sirve nuestro frontend, desde `frontend/public/guias`
(decidido por el usuario el 2026-12-31): los escribe `frontend/scripts/guide-pdf.mjs`
y se despliegan con el resto. Quien tenga su enlace directo puede abrirlos.

El catalogo vive en codigo, por el `type` del juego (unico y estable; el
`module` lo comparten la ruleta y los juegos discretos futuros). No son
secretos, pero solo viajan por `GET /games/{slug}/guides`, que exige acceso:
asi no quedan en el bundle publico del frontend.

Los textos se revisan contra la regla de lenguaje no predictivo (CLAUDE.md).
"""

import re
from dataclasses import dataclass

YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
CLOUDINARY_PREFIX = "https://res.cloudinary.com/"
#: Un PDF servido por nuestro frontend: la ruta, sin el dominio.
OWN_PDF = re.compile(r"^/guias/[a-z0-9-]+\.pdf$")


@dataclass(frozen=True)
class GuideVideo:
    title: str
    youtube_id: str
    #: La duracion real, en segundos, como la dice YouTube.
    seconds: int
    #: Que ensena, en una linea. En deportes va en la ayuda del menu.
    text: str = ""


@dataclass(frozen=True)
class GuidePdf:
    title: str
    url: str


@dataclass(frozen=True)
class GameGuides:
    videos: tuple[GuideVideo, ...]
    pdfs: tuple[GuidePdf, ...]


# Un juego sin entrada no tiene guias: el endpoint responde la lista vacia y la
# ventana del inicio no se abre. Deportes (`type` "sports") entra aqui cuando el
# cliente grabe sus videos: uno por funcion ("La mejor apuesta del dia",
# "Analizar un partido", "Analizar mi apuesta"), cada uno con su `text`. Con eso
# aparecen solos en el inicio, en la ayuda de deportes y en "Ayuda y tutoriales".
# Los textos y los titulos ya escritos estan en `docs/deportes/guiones-videos.md`.
GUIDES: dict[str, GameGuides] = {
    "roulette": GameGuides(
        videos=(
            GuideVideo(title="Parte 1", youtube_id="cZ0VoSNrKUM", seconds=713),
            GuideVideo(title="Parte 2", youtube_id="la34ov-blyM", seconds=897),
        ),
        # `fl_attachment` hace que Cloudinary lo entregue como descarga.
        pdfs=(
            GuidePdf(
                title="la guía paso a paso (PDF)",
                url=(
                    "https://res.cloudinary.com/zs841cjr/image/upload/fl_attachment/"
                    "v1794508519/GU%C3%8DA_PASO_A_PASO_PARA_UTILIZAR_EL_BOT.pdf"
                ),
            ),
        ),
    ),
    "sports": GameGuides(
        videos=(),
        pdfs=(
            GuidePdf(title="la guía rápida de deportes (PDF)", url="/guias/guia-rapida.pdf"),
            GuidePdf(title="el manual de deportes (PDF)", url="/guias/manual-de-deportes.pdf"),
        ),
    ),
}


def guides_for(game_type: str) -> GameGuides:
    """Las guias de un juego por su `type`, o ninguna."""
    return GUIDES.get(game_type, GameGuides(videos=(), pdfs=()))


def validate(guides: GameGuides) -> None:
    """Falla si un id de YouTube o la URL de un PDF no tienen la forma esperada.

    Lo corren los tests sobre todo el catalogo: un id mal copiado no se
    descubre en produccion con un recuadro de "video no disponible".
    """
    for video in guides.videos:
        if not YOUTUBE_ID.fullmatch(video.youtube_id):
            raise ValueError(f"Id de YouTube invalido: {video.youtube_id!r}")
        if video.seconds <= 0:
            raise ValueError(f"Falta la duracion del video {video.youtube_id!r}")
    for pdf in guides.pdfs:
        if not (pdf.url.startswith(CLOUDINARY_PREFIX) or OWN_PDF.fullmatch(pdf.url)):
            raise ValueError(f"El PDF no esta en Cloudinary ni en /guias: {pdf.url!r}")
