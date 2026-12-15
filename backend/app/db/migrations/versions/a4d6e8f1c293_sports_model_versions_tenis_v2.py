"""sports_model_versions: version 2 del tenis, con la fuerza del rival y el ranking

Fase 6. Solo datos.

La version 1 (Markov con el saque y el resto sin mirar al rival) quedo en una
moneda en la comprobacion del 2026-12-14. La version 2 (`tennis_ranked`) ajusta
el saque y el resto de cada jugador contra la fuerza de sus rivales y parte del
ranking ATP o WTA de esa semana. Se eligio, con `ridge` 200, en los partidos del
19 de octubre al 8 de noviembre de 2026, con el protocolo fijado antes de medir
(`docs/superpowers/specs/2026-12-15-tenis-fuerza-del-rival-design.md`). Eso es
una eleccion, no un backtest: el informe dice "sin medir", y la prueba limpia
(partidos desde el 14 de diciembre de 2026) se informa aparte.

Al no tener la liga ni el ajuste general una version fijada, la API usa la mas
alta: la 2. En `/admin/deportes` se puede volver a la 1.

No pisa nada: si ya hay una version 2 de un mercado, no la toca. El downgrade
borra solo las filas que dejo esta migracion (version 2 con estos parametros).

Revision ID: a4d6e8f1c293
Revises: f2c7a9e4b618
Create Date: 2026-12-15
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4d6e8f1c293"
down_revision: str | None = "f2c7a9e4b618"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RANKED = {"model": "tennis_ranked", "ridge": 200.0, "window_days": 730, "rank_cap": 2000.0}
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
        "Elegida entre seis candidatos con los partidos del 19 de octubre al 8 de noviembre de 2026 "
        "(log loss del ganador 0,6502 contra 0,6937 de la version 1 y 0,6207 de las casas, en los 521 "
        "partidos que estimaban todos): eso es una eleccion, no es un backtest. En esa ventana se paso de "
        "confiada entre el 60 y el 80 %. La prueba limpia son los partidos desde el 14 de diciembre de 2026, "
        "y se informa aparte."
    ),
    "reports": [],
}


def _params(period: str) -> dict[str, object]:
    return {
        "by_period": {period: dict(_RANKED)},
        "min_history": 100,
        "criterion": "ninguno",
        "data": "Cito (tennisapi.dev), plan Pro mensual, con el ranking de cada partido",
    }


def upgrade() -> None:
    bind = op.get_bind()
    for key, period in sorted(_PERIODS.items()):
        bind.execute(
            sa.text(
                "INSERT INTO sports_model_versions (id, market_key, version, params_json, report_json, created_at)"
                " SELECT gen_random_uuid(), CAST(:k AS varchar), 2, CAST(:p AS jsonb), CAST(:r AS jsonb), now()"
                " WHERE NOT EXISTS (SELECT 1 FROM sports_model_versions WHERE market_key = CAST(:k AS varchar) AND version = 2)"
            ),
            {"k": key, "p": json.dumps(_params(period)), "r": json.dumps(_REPORT)},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for key, period in sorted(_PERIODS.items()):
        bind.execute(
            sa.text(
                "DELETE FROM sports_model_versions"
                " WHERE market_key = :k AND version = 2 AND params_json = CAST(:p AS jsonb)"
            ),
            {"k": key, "p": json.dumps(_params(period))},
        )
