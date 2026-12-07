"""Admin: las mesas de los jugadores, de solo lectura (2026-12-07).

Nacio de un caso de soporte: dos usuarios veian siempre "No apostar" y para
saber por que hubo que consultar la base a mano. El admin ve aqui, por cuenta,
cuantos numeros tiene cada mesa, cuantas veces el motor recomendo o dijo "No
apostar", y si la carga inicial se repite entre mesas.

No escribe nada, asi que no deja fila en la bitacora.
"""

from collections import Counter
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by

from app.api.deps import AdminUser, DbSession
from app.api.v1.admin_users import _get_or_404
from app.engine.probability import GameConfig
from app.engine.recommendation import weak_threshold_for
from app.models import Game, GameSession, GameVariant, Spin, StatisticalSuggestion, User
from app.schemas.admin import (
    AdminSessionDetailResponse,
    AdminSessionListResponse,
    AdminSessionSummary,
    AdminSpinRecommendation,
    AdminSpinRow,
)

router = APIRouter(prefix="/admin", tags=["admin"])

# Cuantas mesas trae la lista de una cuenta, la mas nueva primero.
_SESSION_ROWS = 50


def _initial_batches(db: DbSession, user_id: UUID) -> dict[UUID, str]:
    """La carga inicial de cada mesa del usuario como texto, en orden.

    Sobre todas sus mesas, no solo las que trae la lista: una mesa vieja que
    quedo fuera de las 50 tambien delata una carga repetida.
    """
    rows = db.execute(
        select(
            Spin.session_id,
            func.string_agg(Spin.result_value, aggregate_order_by(" ", Spin.spin_index)),
        )
        .join(GameSession, GameSession.id == Spin.session_id)
        .where(GameSession.user_id == user_id, Spin.source == "initial_batch")
        .group_by(Spin.session_id)
    ).all()
    return {session_id: batch for session_id, batch in rows}


def _summaries(*where: Any) -> Select[Any]:
    """Las mesas con sus conteos, en una sola consulta (sin N+1).

    Las variantes y los juegos van sin filtrar por `active`: una mesa de una
    variante que se desactivo sigue siendo una mesa del usuario.

    Las dos subconsultas se acotan a las mesas pedidas: Postgres no lleva el
    filtro de la cuenta dentro de una subconsulta agrupada, y sin esto agregaria
    los giros y las recomendaciones de todos los usuarios en cada llamada.
    """
    mesas = select(GameSession.id).where(*where)
    spins = (
        select(
            Spin.session_id.label("session_id"),
            func.count().label("spins_count"),
            func.count().filter(Spin.source == "initial_batch").label("initial_batch_count"),
            func.max(Spin.created_at).label("last_spin_at"),
        )
        .where(Spin.session_id.in_(mesas))
        .group_by(Spin.session_id)
        .subquery()
    )
    suggestions = (
        select(
            StatisticalSuggestion.session_id.label("session_id"),
            func.count()
            .filter(StatisticalSuggestion.decision == "RECOMMEND")
            .label("recommendations"),
            func.count().filter(StatisticalSuggestion.decision == "NO_BET").label("no_bets"),
            func.max(StatisticalSuggestion.signal_score).label("max_signal_score"),
        )
        .where(StatisticalSuggestion.session_id.in_(mesas))
        .group_by(StatisticalSuggestion.session_id)
        .subquery()
    )
    return (
        select(
            GameSession,
            GameVariant.name,
            Game.slug,
            func.coalesce(spins.c.spins_count, 0),
            func.coalesce(spins.c.initial_batch_count, 0),
            spins.c.last_spin_at,
            func.coalesce(suggestions.c.recommendations, 0),
            func.coalesce(suggestions.c.no_bets, 0),
            suggestions.c.max_signal_score,
        )
        .join(GameVariant, GameVariant.id == GameSession.game_variant_id)
        .join(Game, Game.id == GameVariant.game_id)
        .outerjoin(spins, spins.c.session_id == GameSession.id)
        .outerjoin(suggestions, suggestions.c.session_id == GameSession.id)
        .where(*where)
        .order_by(GameSession.started_at.desc(), GameSession.id)
    )


def _summary(row: Any, repeated: bool) -> AdminSessionSummary:
    session, variant_name, game_slug, spins, initial, last, recs, no_bets, max_score = row
    return AdminSessionSummary(
        id=session.id,
        name=session.name,
        status=session.status,
        variant_name=variant_name,
        game_slug=game_slug,
        started_at=session.started_at,
        closed_at=session.closed_at,
        last_spin_at=last,
        spins_count=spins,
        initial_batch_count=initial,
        recommendations=recs,
        no_bets=no_bets,
        max_signal_score=max_score,
        repeated_initial_batch=repeated,
    )


def _repeated(batches: dict[UUID, str]) -> set[UUID]:
    """Las mesas cuya carga inicial (no vacia) comparte otra mesa del usuario."""
    veces = Counter(batches.values())
    return {sid for sid, batch in batches.items() if batch and veces[batch] > 1}


@router.get("/users/{user_id}/sessions", response_model=AdminSessionListResponse)
def list_user_sessions(
    user_id: UUID, db: DbSession, admin: AdminUser
) -> AdminSessionListResponse:
    """Las mesas de una cuenta, la mas nueva primero, con sus conteos."""
    user = _get_or_404(db, user_id)
    total = (
        db.scalar(
            select(func.count()).select_from(GameSession).where(GameSession.user_id == user.id)
        )
        or 0
    )
    rows = db.execute(_summaries(GameSession.user_id == user.id).limit(_SESSION_ROWS)).all()
    repeated = _repeated(_initial_batches(db, user.id))
    return AdminSessionListResponse(
        items=[_summary(row, row[0].id in repeated) for row in rows], total=total
    )


@router.get("/sessions/{session_id}", response_model=AdminSessionDetailResponse)
def get_session(
    session_id: UUID, db: DbSession, admin: AdminUser
) -> AdminSessionDetailResponse:
    """Una mesa numero por numero, cada uno con lo que respondio el motor despues.

    Una recomendacion sin giro (el suyo se deshizo y el `SET NULL` la dejo
    suelta) no se pinta en ningun numero.
    """
    row = db.execute(_summaries(GameSession.id == session_id)).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mesa no encontrada")
    session: GameSession = row[0]
    user = db.get(User, session.user_id)
    repeated = session.id in _repeated(_initial_batches(db, session.user_id))

    # La mas reciente de cada giro: se recorren de la mas vieja a la mas nueva
    # y la ultima pisa a las anteriores.
    por_giro: dict[UUID, StatisticalSuggestion] = {}
    for suggestion in db.scalars(
        select(StatisticalSuggestion)
        .where(
            StatisticalSuggestion.session_id == session.id,
            StatisticalSuggestion.spin_id.is_not(None),
        )
        .order_by(StatisticalSuggestion.created_at, StatisticalSuggestion.id)
    ):
        if suggestion.spin_id is not None:
            por_giro[suggestion.spin_id] = suggestion

    spins = db.scalars(
        select(Spin).where(Spin.session_id == session.id).order_by(Spin.spin_index)
    ).all()

    config = GameConfig.from_dict(session.variant.categories_json)
    threshold = config.recommendation_threshold
    return AdminSessionDetailResponse(
        session=_summary(row, repeated),
        user_email=user.email if user is not None else "",
        recommendation_threshold=threshold,
        weak_threshold=weak_threshold_for(config.weak_threshold, threshold),
        spins=[
            AdminSpinRow(
                spin_index=spin.spin_index,
                result_value=spin.result_value,
                source=spin.source,
                created_at=spin.created_at,
                recommendation=_recommendation(por_giro.get(spin.id)),
            )
            for spin in spins
        ],
    )


def _recommendation(suggestion: StatisticalSuggestion | None) -> AdminSpinRecommendation | None:
    if suggestion is None:
        return None
    return AdminSpinRecommendation(
        decision=suggestion.decision,
        category=suggestion.category,
        option_label=suggestion.option_label,
        signal_score=suggestion.signal_score,
        signal_band=suggestion.signal_band,
        outcome=suggestion.outcome,
    )
