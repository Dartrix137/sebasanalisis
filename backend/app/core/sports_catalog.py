"""Las ligas que vienen encendidas de fabrica (correcciones del cliente, bloque B, 2026-12-23).

Los numeros son los de api-sports (`/leagues`), comprobados con la llave el 2026-12-23.
**El orden es el de la carga del historial**: con el tope diario, las estadisticas de
todas tardan unos doce dias, asi que van primero las mas seguidas que estan en
temporada, y al final las que vuelven a jugar en febrero o marzo.

Que entra: lo que pidio el cliente y el modelo puede estimar. Solo se estima un equipo
con seis partidos o mas **en esa competicion**, y no se mezclan historiales de ligas
distintas sin medirlo. Por eso quedan fuera casi todas las copas nacionales (en la FA
Cup, los dos equipos llegan a seis en el 9 % de los partidos) y las supercopas. Lo que
quedo fuera, con su motivo, esta en `docs/deportes/ligas-habilitadas.md`.

Encender aqui no manda sobre el administrador: una liga que el apago no se vuelve a
encender (`suspended_by_admin`). El tenis no esta: sus dos circuitos se encienden en el
admin, porque su historial se carga a mano y Cito lo cobra distinto.
"""

from __future__ import annotations

from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from app.models import AdminAuditLog, SportsCompetition

PROVIDER = "apisports"

#: (numero, liga)
FOOTBALL: tuple[tuple[str, str], ...] = (
    ("39", "Inglaterra: Premier League"),
    ("140", "Espana: La Liga"),
    ("135", "Italia: Serie A"),
    ("78", "Alemania: Bundesliga"),
    ("61", "Francia: Ligue 1"),
    ("2", "UEFA Champions League"),
    ("3", "UEFA Europa League"),
    ("239", "Colombia: Primera A"),
    ("262", "Mexico: Liga MX"),
    ("128", "Argentina: Liga Profesional"),
    ("71", "Brasil: Serie A"),
    ("94", "Portugal: Primeira Liga"),
    ("88", "Paises Bajos: Eredivisie"),
    ("203", "Turquia: Super Lig"),
    ("40", "Inglaterra: Championship"),
    ("141", "Espana: Segunda Division"),
    ("136", "Italia: Serie B"),
    ("79", "Alemania: 2. Bundesliga"),
    ("62", "Francia: Ligue 2"),
    ("307", "Arabia Saudita: Pro League"),
    ("144", "Belgica: Pro League"),
    ("179", "Escocia: Premiership"),
    ("218", "Austria: Bundesliga"),
    ("197", "Grecia: Super League"),
    ("207", "Suiza: Super League"),
    ("188", "Australia: A-League"),
    ("848", "UEFA Conference League"),
    ("13", "CONMEBOL Libertadores"),
    ("11", "CONMEBOL Sudamericana"),
    ("98", "Japon: J1 League"),
    ("119", "Dinamarca: Superliga"),
    ("106", "Polonia: Ekstraklasa"),
    ("345", "Chequia: primera division"),
    ("41", "Inglaterra: League One"),
    ("42", "Inglaterra: League Two"),
    ("95", "Portugal: Liga Portugal 2"),
    ("89", "Paises Bajos: Eerste Divisie"),
    ("204", "Turquia: 1. Lig"),
    ("145", "Belgica: segunda division"),
    ("265", "Chile: Primera Division"),
    ("281", "Peru: Liga 1"),
    ("242", "Ecuador: Serie A"),
    ("268", "Uruguay: Primera Division"),
    ("250", "Paraguay: Primera Division"),
    ("199", "Grecia: Copa"),
    ("253", "Estados Unidos: MLS"),
    ("292", "Corea del Sur: K League 1"),
    ("169", "China: Superliga"),
    ("103", "Noruega: Eliteserien"),
    ("113", "Suecia: Allsvenskan"),
    ("72", "Brasil: Serie B"),
    ("5", "UEFA Nations League"),
    ("185", "Escocia: Copa de la Liga"),
    # Sin estadisticas de partido en el proveedor: solo goles.
    ("240", "Colombia: Primera B"),
    ("129", "Argentina: Primera Nacional"),
    ("208", "Suiza: Challenge League"),
    ("99", "Japon: J2 League"),
    ("293", "Corea del Sur: K League 2"),
    ("241", "Colombia: Copa"),
    ("267", "Chile: Copa"),
)

BASKETBALL: tuple[tuple[str, str], ...] = (
    ("12", "NBA"),
    ("422", "NBA Cup"),
    ("120", "Euroliga"),
    ("194", "EuroCup"),
    ("202", "Basketball Champions League"),
    ("201", "FIBA Europe Cup"),
    ("117", "Espana: ACB"),
    ("95", "Espana: Primera FEB"),
    ("2", "Francia: primera division"),
    ("8", "Francia: segunda division"),
    ("52", "Italia: Serie A"),
    ("242", "Italia: Serie A2"),
    ("104", "Turquia: BSL"),
    ("40", "Alemania: BBL"),
    ("45", "Grecia: primera division"),
    ("1", "Australia: NBL"),
    ("31", "China: CBA"),
    ("56", "Japon: B.League"),
    ("116", "Estados Unidos: NCAA"),
    ("18", "Argentina: Liga Nacional"),
    ("26", "Brasil: NBB"),
    ("151", "Filipinas: PBA, Philippine Cup"),
    ("152", "Filipinas: PBA, Governors Cup"),
    ("153", "Filipinas: PBA, Commissioners Cup"),
    ("13", "Estados Unidos: WNBA"),
    ("225", "Colombia: Liga Profesional"),
    ("63", "Mexico: LNBP"),
    ("281", "Mundial FIBA y sus clasificatorias"),
    ("299", "Basketball Champions League Americas"),
)

_ORDER = {
    ("football", ref): n for n, (ref, _) in enumerate(FOOTBALL)
} | {("basketball", ref): n for n, (ref, _) in enumerate(BASKETBALL)}  # fmt: skip


def in_catalog(provider: str, sport: str, ref: str) -> bool:
    return provider == PROVIDER and (sport, ref) in _ORDER


def load_order(sport: str, ref: str) -> int:
    """En que orden se carga su historial. Una que eligio el administrador fuera del
    catalogo va primero: la esta esperando."""
    return _ORDER.get((sport, ref), -1)


def suspended_by_admin(db: Session, provider: str, sport: str, ref: str) -> bool:
    """Si lo ultimo que hizo un administrador con esa liga fue apagarla."""
    last = db.scalar(
        select(AdminAuditLog.after)
        .join(SportsCompetition, cast(SportsCompetition.id, String) == AdminAuditLog.target_id)
        .where(
            AdminAuditLog.action == "sports.competition.update",
            SportsCompetition.provider == provider,
            SportsCompetition.sport == sport,
            SportsCompetition.provider_ref == ref,
        )
        .order_by(AdminAuditLog.created_at.desc())
        .limit(1)
    )
    return last is not None and last.get("enabled") is False
