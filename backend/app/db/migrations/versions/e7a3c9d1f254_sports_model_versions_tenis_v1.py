"""sports_model_versions: version 1 del tenis, sin backtest

Fase 6, tarea 6. Solo datos.

El usuario decidio el 2026-12-10 seguir con el plan Pro mensual de Cito, que
da 2.500 creditos al mes para los partidos de hace mas de 90 dias: no alcanza
para el backtest del tenis con el criterio fijado (dos temporadas de prueba y
el historial de las dos anteriores). El tenis sale con esta version 1 sin
medir, como la decision n.o 1 de PLATAFORMA_COMPLETA.md 8.5 permite: su
informe dice `market_verdict` "sin medir" y nunca se presenta como validado.

Los cuatro mercados usan el modelo de Markov por punto (`tennis_markov`) con
los parametros por defecto del motor; el Elo por superficie queda en el codigo
sin version. `min_history` es el mismo minimo del tramo A (100 partidos del
circuito con marcador de sets en la ventana).

No pisa nada: si ya hay una version 1 de un mercado, no la toca. El downgrade
borra solo las filas que dejo esta migracion (version 1 con estos parametros).

Revision ID: e7a3c9d1f254
Revises: c8e1f4a7d250
Create Date: 2026-12-10
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7a3c9d1f254"
down_revision: str | None = "c8e1f4a7d250"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MARKOV = {"model": "tennis_markov", "k": 300.0, "window_days": 730, "min_matches": 5}
_PERIODS = {
    "tennis.winner": "full",
    "tennis.set_winner": "set",
    "tennis.games": "full",
    "tennis.games_handicap": "full",
}
_REPORT = {
    "criterion": "ninguno",
    "market_verdict": "sin medir",
    "reason": (
        "Sin backtest: el plan Pro mensual de Cito da 2.500 creditos al mes para los partidos de hace mas de "
        "90 dias, y el criterio fijado pide dos temporadas de prueba con el historial de las dos anteriores. "
        "Decidido por el usuario el 2026-12-10."
    ),
    "reports": [],
}


def _params(period: str) -> dict[str, object]:
    return {
        "by_period": {period: dict(_MARKOV)},
        "min_history": 100,
        "criterion": "ninguno",
        "data": "Cito (tennisapi.dev), plan Pro mensual",
    }


def upgrade() -> None:
    bind = op.get_bind()
    for key, period in sorted(_PERIODS.items()):
        bind.execute(
            sa.text(
                "INSERT INTO sports_model_versions (id, market_key, version, params_json, report_json, created_at)"
                " SELECT gen_random_uuid(), CAST(:k AS varchar), 1, CAST(:p AS jsonb), CAST(:r AS jsonb), now()"
                " WHERE NOT EXISTS (SELECT 1 FROM sports_model_versions WHERE market_key = CAST(:k AS varchar) AND version = 1)"
            ),
            {"k": key, "p": json.dumps(_params(period)), "r": json.dumps(_REPORT)},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for key, period in sorted(_PERIODS.items()):
        bind.execute(
            sa.text(
                "DELETE FROM sports_model_versions"
                " WHERE market_key = :k AND version = 1 AND params_json = CAST(:p AS jsonb)"
            ),
            {"k": key, "p": json.dumps(_params(period))},
        )
