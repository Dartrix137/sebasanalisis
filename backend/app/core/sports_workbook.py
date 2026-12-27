"""El desempeno de deportes en Excel, solo para el administrador (D6; bloque F, 2026-12-26).

Lleva los filtros con los que se saco y los informes de backtest con su veredicto tal cual:
un archivo se reenvia, y sin eso un numero suelto se leeria como si validara un mercado.

Los textos que vienen de fuera (equipos, ligas) se escriben siempre como texto, nunca
como formula: un nombre que empiece por `=` no se ejecuta al abrir el archivo.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

import xlsxwriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.sports_analysis import BOGOTA
from app.core.sports_performance import Filters, Line
from app.engine.sports.markets import CATALOG
from app.models import SportsCompetition, SportsModelVersion, SportsParticipant
from app.schemas.admin_sports import AdminSportsPerformanceResponse, AdminSportsPerformanceTotal

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

SOURCES = {
    "daily": "Recomendación del día (cada partido cuenta una vez, con la primera)",
    "live_best": "Mejor recomendación en vivo (cada partido cuenta una vez, con la primera)",
    "live": "Todas las recomendaciones en vivo",
    "snapshot": "Foto de antes del partido (todas las opciones del mercado, recomendadas o no)",
}
SPORT_LABELS = {"football": "Fútbol", "basketball": "Baloncesto", "tennis": "Tenis"}
MARKET_LABELS = {
    "football.goals": "Goles",
    "football.team_goals": "Goles por equipo",
    "football.fouls": "Faltas",
    "football.team_fouls": "Faltas por equipo",
    "football.yellow_cards": "Tarjetas amarillas",
    "football.team_yellow_cards": "Tarjetas amarillas por equipo",
    "football.corners": "Córners",
    "football.team_corners": "Córners por equipo",
    "football.shots": "Tiros totales",
    "football.team_shots": "Tiros por equipo",
    "football.shots_on_target": "Tiros a puerta",
    "football.team_shots_on_target": "Tiros a puerta por equipo",
    "football.result": "Ganador del partido (1X2)",
    "football.double_chance": "Doble oportunidad",
    "football.both_score": "Ambos marcan",
    "football.draw_no_bet": "Empate no válido",
    "football.handicap": "Hándicap asiático",
    "basketball.winner": "Ganador",
    "basketball.points": "Puntos totales",
    "basketball.team_points": "Puntos por equipo",
    "basketball.handicap": "Hándicap de puntos",
    "basketball.team_rebounds": "Rebotes por equipo",
    "basketball.team_assists": "Asistencias por equipo",
    "basketball.player_points": "Puntos del jugador",
    "basketball.player_rebounds": "Rebotes del jugador",
    "basketball.player_assists": "Asistencias del jugador",
    "basketball.player_points_rebounds": "Puntos + rebotes del jugador",
    "basketball.player_points_assists": "Puntos + asistencias del jugador",
    "basketball.player_rebounds_assists": "Rebotes + asistencias del jugador",
    "basketball.player_pra": "Puntos + rebotes + asistencias del jugador",
    "tennis.winner": "Ganador del partido",
    "tennis.set_winner": "Ganador de set",
    "tennis.sets": "Total de sets",
    "tennis.games": "Total de juegos",
    "tennis.player_games": "Juegos por jugador",
    "tennis.games_handicap": "Hándicap de juegos",
}
SELECTION_LABELS = {
    "over": "Más", "under": "Menos", "home": "Local", "away": "Visitante", "draw": "Empate", "yes": "Sí", "no": "No",
    "home_over": "Local: más", "home_under": "Local: menos", "away_over": "Visitante: más",
    "away_under": "Visitante: menos", "home_draw": "Local o empate", "home_away": "Local o visitante",
    "draw_away": "Empate o visitante",
}  # fmt: skip
BAND_LABELS = {"strong": "Fuerte", "medium": "Medio", "weak": "Débil (hasta el 24 dic)", "none": "Bajo"}
SETTLEMENT_LABELS = {"won": "Ganada", "lost": "Perdida", "void": "Devuelta", "half_won": "Media ganada",
    "half_lost": "Media perdida", None: "Pendiente"}

_PERCENT, _TWO, _WHEN, _HEAD = "percent", "two", "when", "head"


def period_label(period: str, sport: str, set_number: int | None = None) -> str:
    if period == "full":
        return "Partido completo"
    if period == "set":
        return f"Set {set_number}" if set_number else "Un set"
    quarters = {"q1": "Primer cuarto", "q2": "Segundo cuarto", "q3": "Tercer cuarto", "q4": "Último cuarto"}
    if period in quarters:
        return quarters[period]
    if sport == "basketball":
        return "Primera mitad" if period == "first_half" else "Segunda mitad"
    return "Primer tiempo" if period == "first_half" else "Segundo tiempo"


def _bogota(value: datetime) -> datetime:
    """La hora de Colombia, sin zona: Excel no guarda zonas."""
    return value.astimezone(BOGOTA).replace(tzinfo=None)


class _Book:
    def __init__(self) -> None:
        self.buffer = BytesIO()
        self.book = xlsxwriter.Workbook(
            self.buffer, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
        )
        self.formats = {
            _HEAD: self.book.add_format({"bold": True, "bottom": 1, "text_wrap": True, "valign": "top"}),
            _PERCENT: self.book.add_format({"num_format": "0.0%"}),
            _TWO: self.book.add_format({"num_format": "0.00"}),
            _WHEN: self.book.add_format({"num_format": "yyyy-mm-dd hh:mm"}),
        }

    def sheet(self, name: str, columns: Sequence[tuple[str, int, str | None]], rows: Iterable[Sequence[Any]]) -> None:
        """Una hoja con sus columnas (titulo, ancho, formato) y sus filas. None deja la celda vacia."""
        sheet = self.book.add_worksheet(name)
        for c, (title, width, kind) in enumerate(columns):
            sheet.set_column(c, c, width, self.formats[kind] if kind else None)
            sheet.write_string(0, c, title, self.formats[_HEAD])
        sheet.freeze_panes(1, 0)
        for r, row in enumerate(rows, start=1):
            for c, value in enumerate(row):
                kind = columns[c][2]
                if value is None:
                    continue
                if isinstance(value, str):
                    sheet.write_string(r, c, value)
                elif isinstance(value, datetime):
                    sheet.write_datetime(r, c, _bogota(value), self.formats[_WHEN])
                else:
                    sheet.write_number(r, c, value, self.formats[kind] if kind else None)

    def close(self) -> bytes:
        self.book.close()
        return self.buffer.getvalue()


_TOTAL_COLUMNS: list[tuple[str, int, str | None]] = [
    ("Recomendadas", 14, None), ("Ganadas", 10, None), ("Perdidas", 10, None), ("Devueltas", 10, None),
    ("Pendientes", 11, None), ("No apostar / bajo el mínimo", 16, None), ("Cuota promedio", 10, _TWO),
    ("Comparadas (sin líneas de cuarto)", 16, None), ("Ganadas esperadas por el modelo, de las comparadas", 20, _TWO), ("Unidades", 10, _TWO), ("ROI", 9, _PERCENT),
    ("Caída máxima (unidades)", 14, _TWO),
]  # fmt: skip


def _total_row(t: AdminSportsPerformanceTotal) -> list[Any]:
    return [
        t.recommended, t.won, t.lost, t.void, t.pending, t.no_bet, t.mean_odds, t.compared, t.expected_won, t.profit_units,
        t.roi, t.max_drawdown,
    ]  # fmt: skip


def _summary(db: Session, f: Filters, p: AdminSportsPerformanceResponse, now: datetime) -> list[tuple[str, Any]]:
    league = None if f.competition_id is None else db.get(SportsCompetition, f.competition_id)

    def interval(low: float | None, high: float | None, percent: bool) -> str:
        if low is None or high is None:
            return "Menos de 30 partidos cerrados: no alcanza"
        return f"[{low:+.1%}, {high:+.1%}]" if percent else f"[{low:+.4f}, {high:+.4f}]"

    dates = "Todas" if not (p.date_from or p.date_to) else f"{p.date_from or 'el inicio'} a {p.date_to or 'hoy'}"
    odds = "Todas" if not (f.odds_min or f.odds_max) else f"{f.odds_min or '1'} a {f.odds_max or 'sin máximo'}"
    rows: list[tuple[str, Any]] = [
        ("Generado (hora de Colombia)", now),
        ("Qué se mide", SOURCES[f.source]),
        ("Deporte", SPORT_LABELS[f.sport] if f.sport else "Todos"),
        ("Liga", league.name if league else "Todas"),
        ("Mercado", MARKET_LABELS[f.market_key] if f.market_key else "Todos"),
        ("Período", period_label(f.period, f.sport or "") if f.period else "Todos"),
        ("Días del partido", dates),
        ("Cuota", odds),
        ("Versión del modelo", f.version or "Todas"),
    ]
    if p.min_edge is not None:
        rows.append(("Valor mínimo para contar como recomendada", f"{p.min_edge:.1%}"))
    rows += [(title, value) for (title, _, _), value in zip(_TOTAL_COLUMNS, _total_row(p.total), strict=True)]
    rows.append(("Intervalo del ROI (95 %, por partido)", interval(p.roi_low, p.roi_high, True)))
    if p.comparison is not None:
        c = p.comparison
        rows += [
            ("Error del modelo (log-loss)", c.model_log_loss),
            ("Error de la cuota (log-loss)", c.market_log_loss),
            ("Diferencia (negativa: el modelo describió mejor)", c.diff),
            ("Intervalo de la diferencia (95 %, por partido)", interval(c.diff_low, c.diff_high, False)),
        ]
    rows.append((
        "Nota",
        "Describe lo que ya pasó. No reemplaza el backtest ni valida un mercado: el veredicto de cada uno "
        "está en la hoja Informes. Elegir los filtros después de ver el resultado infla lo que se ve.",
    ))  # fmt: skip
    return rows


def _detail(db: Session, lines: Sequence[Line]) -> Iterable[list[Any]]:
    ids = {x.event.home_id for x in lines} | {x.event.away_id for x in lines}
    ids |= {x.player_id for x in lines if x.player_id is not None}
    names: dict[Any, str] = {}
    pending = list(ids)
    # Por partes: Postgres admite 65.535 parametros por consulta.
    for start in range(0, len(pending), 5000):
        part = pending[start : start + 5000]
        query = select(SportsParticipant.id, SportsParticipant.name).where(SportsParticipant.id.in_(part))
        names.update(db.execute(query).tuples().all())
    for x in lines:
        ev, sport = x.event, x.competition.sport
        score = None if ev.home_score is None or ev.away_score is None else f"{ev.home_score}-{ev.away_score}"
        net = x.graded.net if x.graded is not None and x.recommended else None
        yield [
            ev.starts_at, SPORT_LABELS[sport], x.competition.name, names.get(ev.home_id, ""), names.get(ev.away_id, ""),
            MARKET_LABELS.get(x.market_key, x.market_key), period_label(x.period, sport, x.set_number),
            SELECTION_LABELS.get(x.selection, x.selection), x.line, names.get(x.player_id) if x.player_id else None,
            x.odds, x.model_probability, x.market_probability, x.edge, BAND_LABELS[x.band] if x.band else None,
            "Apostar" if x.recommended else "No apostar",
            SETTLEMENT_LABELS[x.settlement.value if x.settlement else None], net, score, x.version, x.at,
        ]  # fmt: skip


def _reports(db: Session, f: Filters) -> Iterable[list[Any]]:
    """Un renglon por serie probada, o uno por version si no se probo ninguna."""
    query = select(SportsModelVersion).order_by(SportsModelVersion.market_key, SportsModelVersion.version)
    order = {key: i for i, key in enumerate(CATALOG)}
    found = [
        v
        for v in db.scalars(query)
        if v.market_key in CATALOG
        and (f.market_key is None or v.market_key == f.market_key)
        and (f.sport is None or CATALOG[v.market_key].sport.value == f.sport)
    ]
    for v in sorted(found, key=lambda v: (order[v.market_key], v.version)):
        report = v.report_json or {}
        base = [MARKET_LABELS[v.market_key], v.version, v.created_at]
        parts = [p for p in report.get("reports") or () if isinstance(p, dict)]
        if not parts:
            yield [*base, None, None, report.get("market_verdict") or "sin informe", None, None, None, None, None,
                   report.get("reason")]  # fmt: skip
        for p in parts:
            passed = p.get("tramo_a_passed")
            ci = p.get("ci") if isinstance(p.get("ci"), dict) else {}
            period = p.get("period")
            yield [
                *base,
                period_label(period, CATALOG[v.market_key].sport.value) if period else None,
                {"home": "Local", "away": "Visitante"}.get(p.get("side")),
                p.get("market_verdict") or report.get("market_verdict") or "sin veredicto",
                None if passed is None else "Sí" if passed else "No",
                p.get("events"), p.get("log_loss_diff"), ci.get("low"), ci.get("high"),
                "; ".join(str(r) for r in p.get("reasons") or ()) or None,
            ]  # fmt: skip


def workbook(
    db: Session, f: Filters, p: AdminSportsPerformanceResponse, lines: Sequence[Line], now: datetime
) -> bytes:
    book = _Book()
    book.sheet("Resumen", [("Dato", 46, None), ("Valor", 90, None)], _summary(db, f, p, now.astimezone(UTC)))
    book.sheet(
        "Por mercado",
        [("Deporte", 12, None), ("Mercado", 34, None), *_TOTAL_COLUMNS],
        [[SPORT_LABELS[m.sport], MARKET_LABELS[m.market_key], *_total_row(m)] for m in p.markets],
    )
    book.sheet(
        "Calibración",
        [
            ("Estimación desde", 12, _PERCENT), ("Hasta", 10, _PERCENT), ("Opciones", 10, None),
            ("Media del modelo", 12, _PERCENT), ("Media de la cuota", 12, _PERCENT), ("Se cumplió", 12, _PERCENT),
            ("Intervalo desde (95 %)", 14, _PERCENT), ("Intervalo hasta", 12, _PERCENT),
        ],
        [[b.low, b.high, b.count, b.model, b.market, b.observed, b.observed_low, b.observed_high] for b in p.calibration],
    )  # fmt: skip
    book.sheet(
        "Detalle",
        [
            ("Partido (hora de Colombia)", 18, _WHEN), ("Deporte", 11, None), ("Liga", 24, None), ("Local", 24, None),
            ("Visitante", 24, None), ("Mercado", 28, None), ("Período", 17, None), ("Opción", 18, None),
            ("Línea", 8, None), ("Jugador", 22, None), ("Cuota", 8, _TWO), ("Estimación del modelo", 12, _PERCENT),
            ("Probabilidad de la cuota", 13, _PERCENT), ("Valor esperado", 11, _PERCENT), ("Nivel", 10, None),
            ("Decisión", 12, None), ("Resultado", 11, None), ("Unidades", 10, _TWO), ("Marcador", 10, None),
            ("Versión", 9, None), ("Calculada (hora de Colombia)", 18, _WHEN),
        ],
        _detail(db, lines),
    )  # fmt: skip
    book.sheet(
        "Informes",
        [
            ("Mercado", 34, None), ("Versión", 9, None), ("Guardada", 17, _WHEN), ("Período", 17, None),
            ("Lado", 10, None), ("Veredicto contra las cuotas", 24, None), ("Mejoró el promedio de la liga", 16, None),
            ("Partidos", 10, None), ("Diferencia de log-loss", 13, None), ("Intervalo desde", 12, None),
            ("Intervalo hasta", 12, None), ("Motivos", 80, None),
        ],
        _reports(db, f),
    )  # fmt: skip
    return book.close()
