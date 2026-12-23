"""ligas de fabrica: enciende las del catalogo (correcciones del cliente, bloque B)

Solo datos. Enciende la temporada mas reciente de cada liga que ya este en la base;
las que falten las crea encendidas la ingesta (`core/sports_catalog.py`). No toca las
que un administrador apago. La lista va copiada aqui: una migracion no cambia cuando
cambia el catalogo.

Cada encendido deja su fila en la bitacora, sin administrador, y por ella el downgrade
sabe cuales apagar.

Revision ID: b8e3a5d1c697
Revises: a7d2f9c4b586
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8e3a5d1c697"
down_revision: str | None = "a7d2f9c4b586"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FOOTBALL = (
    "39", "140", "135", "78", "61", "2", "3", "239", "262", "128", "71", "94", "88", "203", "40",
    "141", "136", "79", "62", "307", "144", "179", "218", "197", "207", "188", "848", "13", "11",
    "98", "119", "106", "345", "41", "42", "95", "89", "204", "145", "265", "281", "242", "268",
    "250", "199", "253", "292", "169", "103", "113", "72", "5", "185", "240", "129", "208", "99",
    "293", "241", "267",
)
BASKETBALL = (
    "12", "422", "120", "194", "202", "201", "117", "95", "2", "8", "52", "242", "104", "40", "45",
    "1", "31", "56", "116", "18", "26", "151", "152", "153", "13", "225", "63", "281", "299",
)

_AUTHOR = "migracion b8e3a5d1c697"

_ENABLE = """
WITH last_action AS (
    SELECT DISTINCT ON (c.provider_ref) c.provider_ref, a.after ->> 'enabled' AS enabled
    FROM admin_audit_log a
    JOIN sports_competitions c ON c.id::text = a.target_id
    WHERE a.action = 'sports.competition.update' AND c.provider = 'apisports' AND c.sport = :sport
    ORDER BY c.provider_ref, a.created_at DESC
), latest AS (
    SELECT DISTINCT ON (provider_ref) id, provider_ref, enabled
    FROM sports_competitions
    WHERE provider = 'apisports' AND sport = :sport AND provider_ref = ANY(:refs)
    ORDER BY provider_ref, season DESC
), turned_on AS (
    UPDATE sports_competitions c SET enabled = true
    FROM latest l
    WHERE c.id = l.id AND NOT l.enabled
      AND NOT EXISTS (
          SELECT 1 FROM last_action x WHERE x.provider_ref = l.provider_ref AND x.enabled = 'false'
      )
    RETURNING c.id, c.provider_ref
), logged AS (
    INSERT INTO admin_audit_log (id, admin_email, action, target_type, target_id, before, after, reason)
    SELECT gen_random_uuid(), :author, 'sports.competition.update', 'sports_competition', id::text,
           '{"enabled": false}'::jsonb, '{"enabled": true}'::jsonb, 'Liga de fabrica'
    FROM turned_on
)
UPDATE sports_history_loads h
SET loaded = 0, total = NULL, completed_at = NULL, paused_at = NULL, retry_after = NULL, failed_games = '{}'::jsonb
FROM turned_on t
WHERE h.provider = 'apisports' AND h.sport = :sport AND h.provider_ref = t.provider_ref
"""


def upgrade() -> None:
    enable = sa.text(_ENABLE).bindparams(sa.bindparam("refs", type_=sa.ARRAY(sa.String())))
    for sport, refs in (("football", FOOTBALL), ("basketball", BASKETBALL)):
        op.get_bind().execute(enable, {"sport": sport, "refs": list(refs), "author": _AUTHOR})


def downgrade() -> None:
    # Una que un administrador movio despues se queda como la dejo.
    op.get_bind().execute(
        sa.text(
            """
            UPDATE sports_competitions c SET enabled = false
            FROM admin_audit_log m
            WHERE m.admin_email = :author AND m.target_id = c.id::text
              AND NOT EXISTS (
                  SELECT 1 FROM admin_audit_log a
                  WHERE a.action = 'sports.competition.update' AND a.target_id = m.target_id
                    AND a.created_at > m.created_at
              )
            """
        ),
        {"author": _AUTHOR},
    )
    op.get_bind().execute(sa.text("DELETE FROM admin_audit_log WHERE admin_email = :author"), {"author": _AUTHOR})
