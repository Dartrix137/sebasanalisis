"""Control de acceso a los juegos (docs/PLATAFORMA_COMPLETA.md §2).

`has_access` es la UNICA funcion que decide si una cuenta puede usar la mesa.
Ningun endpoint repite esta logica: los routers de juego la aplican con la
dependencia `RequireAccess` (`api/deps.py`), y `GET /auth/me` y el panel de
administracion muestran la misma decision.

Las reglas van en el orden de §2.2. Con `game`, la regla n.º 7 exige ademas
que el plan de la suscripcion incluya ese juego (§7.4). Los routers aplican
`RequireAccess` (sin juego) y, donde el juego se conoce (al abrir una mesa y en
cada llamada sobre una mesa), `require_game_access` vuelve a preguntar aqui con
el juego.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import legal
from app.models import Game, PlanGame, Subscription, User

AccessReason = Literal[
    # Con acceso: de donde sale.
    "admin",
    "full",
    "invited",
    "subscription",
    # Sin acceso: por que.
    "suspended",
    "paused",
    "consent_required",
    "expired",
    "no_access",
    # Solo con `game`: la suscripcion da acceso, pero su plan no incluye el juego.
    "game_not_in_plan",
]

# `canceled` cuenta: la cancelacion es al final del periodo ya pagado (§3.6).
# `past_due` tambien: mientras se reintenta el cobro, el periodo que ya se pago
# sigue corriendo; el acceso cae en `current_period_end`, sin gracia (§3.5).
_SUBSCRIPTION_STATUSES_WITH_ACCESS = ("active", "canceled", "past_due")


@dataclass(frozen=True)
class AccessDecision:
    granted: bool
    reason: AccessReason
    # Hasta cuando vale el acceso, si vence; o cuando vencio, si el motivo es
    # `expired`. Null en los accesos sin vencimiento.
    until: datetime | None = None


def has_access(
    db: Session, user: User, now: datetime, game: Game | None = None
) -> AccessDecision:
    """Decide el acceso a la mesa. Con `game`, el acceso a ese juego.

    Los accesos que no vienen de una suscripcion (administrador, `full`,
    `invited`) incluyen todos los juegos.
    """
    # 1. Cuenta suspendida por un administrador: sin acceso, pase lo que pase.
    if not user.is_active:
        return AccessDecision(granted=False, reason="suspended")

    # 1b. Pausa que pidio la propia cuenta (requerimientos del cliente para
    #     deportes, "mecanismos de pausa"): ningun juego hasta la fecha, ni con
    #     una suscripcion vigente ni siendo administrador. `until` dice hasta cuando.
    if user.paused_until is not None and user.paused_until > now:
        return AccessDecision(granted=False, reason="paused", until=user.paused_until)

    # 2. Sin los documentos vigentes aceptados y la mayoria de edad declarada
    #    no hay mesa. Va antes que el rol: un administrador tambien acepta.
    if legal.pending_consent(db, user).any:
        return AccessDecision(granted=False, reason="consent_required")

    # 3. Administrador.
    if user.role == "admin":
        return AccessDecision(granted=True, reason="admin")

    # 4. Acceso completo sin vencimiento: cortesias permanentes, equipo interno.
    if user.access_type == "full":
        return AccessDecision(granted=True, reason="full")

    # 5. Acceso manual con vencimiento opcional.
    invited_expired_at: datetime | None = None
    if user.access_type == "invited":
        if user.access_expires_at is None or user.access_expires_at > now:
            return AccessDecision(granted=True, reason="invited", until=user.access_expires_at)
        invited_expired_at = user.access_expires_at

    # 6. Suscripcion con el periodo pagado todavia vigente.
    vigente = db.execute(
        select(Subscription.current_period_end, Subscription.plan_id)
        .where(
            Subscription.user_id == user.id,
            Subscription.status.in_(_SUBSCRIPTION_STATUSES_WITH_ACCESS),
            Subscription.current_period_end.is_not(None),
        )
        .order_by(Subscription.current_period_end.desc())
        .limit(1)
    ).first()
    period_end = vigente.current_period_end if vigente is not None else None
    if vigente is not None and period_end is not None and period_end > now:
        # 7. Con un juego, su plan tiene que incluirlo. Un plan sin filas en
        #    `plan_games` incluye todos, tambien los que se creen despues.
        if game is not None and not plan_includes(db, vigente.plan_id, game.id):
            return AccessDecision(granted=False, reason="game_not_in_plan")
        return AccessDecision(granted=True, reason="subscription", until=period_end)

    # 8. Cualquier otro caso. Se distingue "tuvo acceso y vencio" de "nunca
    #    tuvo" para que la pantalla diga lo que paso. Una suscripcion que el job
    #    de renovaciones ya marco como `expired` tambien cuenta como "vencio".
    if period_end is None:
        period_end = db.scalar(
            select(Subscription.current_period_end)
            .where(
                Subscription.user_id == user.id,
                Subscription.status == "expired",
                Subscription.current_period_end.is_not(None),
            )
            .order_by(Subscription.current_period_end.desc())
            .limit(1)
        )
    vencimientos = [d for d in (invited_expired_at, period_end) if d is not None]
    if vencimientos:
        return AccessDecision(granted=False, reason="expired", until=max(vencimientos))
    return AccessDecision(granted=False, reason="no_access")


def plan_includes(db: Session, plan_id: uuid.UUID, game_id: uuid.UUID) -> bool:
    """Si el plan incluye el juego (§7.4). Sin filas, el plan incluye todos."""
    juegos = set(db.scalars(select(PlanGame.game_id).where(PlanGame.plan_id == plan_id)))
    return not juegos or game_id in juegos


def current_subscriptions_of_plan(db: Session, plan_id: uuid.UUID, now: datetime) -> int:
    """Cuantas suscripciones de un plan dan acceso hoy (la regla n.º 6).

    Lo usa el admin para no quitarle un juego a un plan mientras haya quien ya
    pago por el (§7.4). Vive aqui para no repetir que estados dan acceso.
    """
    return (
        db.scalar(
            select(func.count())
            .select_from(Subscription)
            .where(
                Subscription.plan_id == plan_id,
                Subscription.status.in_(_SUBSCRIPTION_STATUSES_WITH_ACCESS),
                Subscription.current_period_end > now,
            )
        )
        or 0
    )
