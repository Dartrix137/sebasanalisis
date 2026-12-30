"""Router de sesiones de mesa y de los giros que se registran en ellas.

Todos los numeros los ingresa el usuario a mano: giro a giro durante la sesion,
o de una vez con la carga inicial al abrirla (§3.5). El proyecto no lee
pantallazos ni llama a ninguna IA.

Regla de §3.6: toda consulta filtra por el `user_id` del token. Nunca se resuelve
una sesion por el id de la URL sin comprobar quien es el dueno.
"""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import (
    CurrentUser,
    DbSession,
    RequireAccess,
    RequireGameAccess,
    require_game_access,
)
from app.engine import bankroll as bk
from app.engine.bulk_entry import EntryOrder, prepare_bulk_entry
from app.engine.probability import GameConfig
from app.engine.session_stats import BetRound, PlacedBet, session_bet_stats
from app.models import Bet, Game, GameSession, GameVariant, Spin, StatisticalSuggestion, User
from app.schemas.games import GameVariantConfig
from app.schemas.sessions import (
    CreateSessionRequest,
    SessionResponse,
    SessionStatus,
    SessionSummaryResponse,
    UpdateSessionRequest,
)
from app.schemas.spins import BulkSpinsRequest, BulkSpinsResponse, CreateSpinRequest, SpinResponse

router = APIRouter(
    prefix="/sessions", tags=["sessions"], dependencies=[RequireAccess, RequireGameAccess]
)

# El modulo que juegan este router y los de la mesa (§7.3).
MODULE = "discrete_outcome"


def get_owned_session(db: DbSession, user_id: UUID, session_id: UUID) -> GameSession:
    """Carga una sesion comprobando que pertenezca al usuario.

    Devuelve 404 (no 403) cuando la sesion es de otro: confirmar que existe pero
    es ajena filtraria informacion.

    Que el juego de la sesion siga incluido en el plan lo exige antes
    `RequireGameAccess`, en el router.
    """
    session = db.scalar(
        select(GameSession).where(
            GameSession.id == session_id, GameSession.user_id == user_id
        )
    )
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada")
    return session


def require_active(session: GameSession) -> GameSession:
    """Una sesion cerrada es historico: no admite giros ni cambios de configuracion."""
    if session.status != SessionStatus.active.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La sesión ya no está abierta",
        )
    return session


def _check_game_open(db: DbSession, user: User, game: Game) -> None:
    """Si se puede abrir una mesa nueva de este juego (§7.2 y §7.4).

    Un juego oculto no existe para un cliente (404); uno "proximamente" se ve
    en el menu pero no abre mesa (409). Un administrador abre mesa en los dos,
    para probarlos antes de publicarlos. Despues va el plan: `403
    game_not_in_plan` si no lo incluye.
    """
    es_admin = user.role == "admin"
    # Estos routers son los del modulo `discrete_outcome` (`api/game_modules.py`):
    # un juego de otro modulo no se juega aqui.
    if game.module != MODULE or (game.status == "hidden" and not es_admin):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Variante de juego no disponible"
        )
    if game.status == "coming_soon" and not es_admin:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este juego todavía no está disponible",
        )
    require_game_access(db, user, game)


# ---------- Sesiones ----------


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
def create_session(payload: CreateSessionRequest, db: DbSession, user: CurrentUser) -> GameSession:
    # `validate_bet_within_bankroll` es un metodo normal del schema, no un
    # validador de Pydantic: si no se llama aqui, nunca corre.
    try:
        payload.validate_bet_within_bankroll()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    variant = db.get(GameVariant, payload.game_variant_id)
    if variant is None or not variant.active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Variante de juego no disponible"
        )
    _check_game_open(db, user, variant.game)

    session = GameSession(
        user_id=user.id,
        game_variant_id=variant.id,
        name=payload.name,
        status=SessionStatus.active.value,
        window_size=payload.window_size,
        bankroll_start=payload.bankroll_start,
        bankroll_current=payload.bankroll_start,
        base_bet=payload.base_bet,
        table_limit=payload.table_limit,
        loss_limit=payload.loss_limit,
        # Los tres escalones arrancan en 0: la mesa muestra las tres progresiones
        # a la vez y el usuario sigue la que quiera (§2.10).
        stage_martingale=0,
        stage_two_sector=0,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.get("", response_model=list[SessionResponse])
def list_sessions(
    db: DbSession,
    user: CurrentUser,
    status_filter: SessionStatus | None = Query(
        default=None,
        alias="status",
        description="Filtra por estado. Sin el, devuelve todas las del usuario.",
    ),
    include_hidden: bool = Query(
        default=False, description="Incluye las que el usuario elimino de su lista (el historial)."
    ),
) -> list[GameSession]:
    stmt = (
        select(GameSession)
        # El slug y el modulo del juego de cada mesa salen de su variante.
        .options(selectinload(GameSession.variant).selectinload(GameVariant.game))
        .where(GameSession.user_id == user.id)
        .order_by(GameSession.started_at.desc())
    )
    if status_filter is not None:
        stmt = stmt.where(GameSession.status == status_filter.value)
    if not include_hidden:
        stmt = stmt.where(GameSession.hidden_at.is_(None))
    return list(db.scalars(stmt))


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(session_id: UUID, db: DbSession, user: CurrentUser) -> GameSession:
    return get_owned_session(db, user.id, session_id)


def _check_loss_limit_change(session: GameSession, nuevo: float | None) -> None:
    """Un limite de perdida se puede fijar o bajar, nunca subir ni quitar.

    Es la regla del documento verificado (§9): "no aumentes el limite para
    recuperar perdidas". Si se pudiera subir a mitad de sesion, el limite dejaria
    de ser una decision tomada antes de jugar.
    """
    actual = float(session.loss_limit) if session.loss_limit is not None else None
    if actual is not None and (nuevo is None or nuevo > actual):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "El límite de pérdida se puede bajar, pero no subir ni quitar con la "
                "sesión abierta: aumentarlo para recuperar es justo lo que el límite "
                "busca evitar. Si quieres otro límite, cierra esta sesión y abre una nueva."
            ),
        )
    if nuevo is not None and nuevo > float(session.bankroll_start):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El límite de pérdida no puede superar la banca inicial",
        )


@router.patch("/{session_id}", response_model=SessionResponse)
def update_session(
    session_id: UUID, payload: UpdateSessionRequest, db: DbSession, user: CurrentUser
) -> GameSession:
    session = require_active(get_owned_session(db, user.id, session_id))
    cambios = payload.model_dump(exclude_unset=True)

    if "loss_limit" in cambios:
        _check_loss_limit_change(session, cambios["loss_limit"])

    for campo, valor in cambios.items():
        setattr(session, campo, valor)

    db.commit()
    db.refresh(session)
    return session


@router.post("/{session_id}/close", response_model=SessionResponse)
def close_session(session_id: UUID, db: DbSession, user: CurrentUser) -> GameSession:
    """Cierra la sesion. Las apuestas pendientes quedan canceladas, no resueltas.

    Nunca llego el giro que las resolveria, asi que darlas por ganadas o perdidas
    seria inventar un resultado.
    """
    session = require_active(get_owned_session(db, user.id, session_id))
    _close(db, session)
    db.commit()
    db.refresh(session)
    return session


def _close(db: DbSession, session: GameSession) -> None:
    session.status = SessionStatus.closed.value
    session.closed_at = datetime.now(UTC)
    for pendiente in db.scalars(
        select(Bet).where(Bet.session_id == session.id, Bet.status == "pending")
    ):
        pendiente.status = "cancelled"


@router.post("/{session_id}/hide", status_code=status.HTTP_204_NO_CONTENT)
def hide_session(session_id: UUID, db: DbSession, user: CurrentUser) -> Response:
    """"Eliminar mesa": la quita de la lista de su juego. No borra nada: sus giros y sus
    apuestas siguen, y queda en el historial (`include_hidden`). Si estaba abierta, la
    cierra igual que `close`. Repetirlo no cambia nada."""
    session = get_owned_session(db, user.id, session_id)
    if session.status == SessionStatus.active.value:
        _close(db, session)
    if session.hidden_at is None:
        session.hidden_at = datetime.now(UTC)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{session_id}/summary", response_model=SessionSummaryResponse)
def session_summary(
    session_id: UUID, db: DbSession, user: CurrentUser
) -> SessionSummaryResponse:
    """Resumen de la sesion: cuanto se jugo y como termino la banca.

    Solo describe lo que ya paso. `win_rate` es la proporcion de apuestas
    resueltas que se ganaron en esta sesion — no es una tasa de acierto del
    motor ni dice nada sobre las proximas.

    Desde el 2026-10-15 trae tambien las cifras por giro de
    `engine/session_stats.py`, que son las que muestra la mesa: los giros con
    ganancia van con lo esperable por azar con esas mismas apuestas, y el mejor
    momento y la peor caida se miden giro a giro.
    """
    session = get_owned_session(db, user.id, session_id)

    total_giros = db.scalar(
        select(func.count()).select_from(Spin).where(Spin.session_id == session.id)
    )
    apuestas = list(
        db.scalars(
            select(Bet)
            .where(Bet.session_id == session.id, Bet.status == "resolved")
            .order_by(Bet.resolved_at)
        )
    )

    ganadas = sum(1 for b in apuestas if b.won)
    seguidas = sum(1 for b in apuestas if b.followed_suggestion)
    inicial = float(session.bankroll_start)
    actual = float(session.bankroll_current)

    variant = db.get(GameVariant, session.game_variant_id)
    stats = session_bet_stats(
        GameConfig.from_dict(variant.categories_json), _bet_rounds(db, variant, apuestas)
    )

    fin = session.closed_at or datetime.now(UTC)
    minutos = (fin - session.started_at).total_seconds() / 60

    return SessionSummaryResponse(
        session_id=session.id,
        duration_minutes=round(minutos, 1),
        total_spins=total_giros or 0,
        total_bets=len(apuestas),
        win_rate=ganadas / len(apuestas) if apuestas else 0.0,
        bankroll_start=inicial,
        bankroll_final=actual,
        net_change=round(actual - inicial, 2),
        max_drawdown=stats.max_drawdown,
        followed_suggestion_rate=seguidas / len(apuestas) if apuestas else 0.0,
        rounds_bet=stats.rounds,
        rounds_won=stats.rounds_won,
        rounds_won_expected_rate=stats.expected_win_rate,
        best_moment=stats.best_moment,
    )


def _bet_rounds(db: DbSession, variant: GameVariant, apuestas: list[Bet]) -> list[BetRound]:
    """Agrupa las apuestas resueltas por el giro que las resolvio, en orden.

    Una apuesta cuya casilla ya no existe en la variante (un administrador le
    quito el grupo despues de resolverla) se deja fuera: sin la casilla no hay
    con que calcular lo esperable.
    """
    config = GameConfig.from_dict(variant.categories_json)
    giros = {
        s.id: s
        for s in db.scalars(
            select(Spin).where(Spin.id.in_({b.spin_id for b in apuestas if b.spin_id}))
        )
    }
    por_giro: dict[UUID, list[PlacedBet]] = {}
    for b in apuestas:
        if b.spin_id is None or b.spin_id not in giros:
            continue
        categoria = config.category(b.category)
        grupo = (
            next(
                (g for g in categoria.groups if b.option_label in (g.label, g.id)),
                None,
            )
            if categoria is not None
            else None
        )
        if grupo is None:
            continue
        por_giro.setdefault(b.spin_id, []).append(
            PlacedBet(b.category, grupo.id, float(b.amount))
        )

    orden = sorted(por_giro, key=lambda spin_id: giros[spin_id].spin_index)
    return [BetRound(tuple(por_giro[i]), giros[i].result_value) for i in orden]


@router.post("/{session_id}/reset-strategy", response_model=SessionResponse)
def reset_strategy(session_id: UUID, db: DbSession, user: CurrentUser) -> GameSession:
    """Vuelve las progresiones al escalon inicial sin tocar la banca ni los giros.

    Se reinician las tres a la vez porque las tres estan corriendo a la vez: el
    usuario no tiene una elegida que reiniciar por separado (§2.10).
    """
    session = require_active(get_owned_session(db, user.id, session_id))
    session.stage_martingale = 0
    session.stage_two_sector = 0
    db.commit()
    db.refresh(session)
    return session


# ---------- Giros ----------


@router.get("/{session_id}/spins", response_model=list[SpinResponse])
def list_spins(session_id: UUID, db: DbSession, user: CurrentUser) -> list[Spin]:
    """Orden cronologico ascendente: `spin_index` creciente va del mas antiguo al
    mas reciente. La UI que quiera mostrar "mas reciente primero" invierte al
    pintar, no en la base."""
    session = get_owned_session(db, user.id, session_id)
    return list(
        db.scalars(
            select(Spin).where(Spin.session_id == session.id).order_by(Spin.spin_index)
        )
    )


@router.post(
    "/{session_id}/spins", response_model=SpinResponse, status_code=status.HTTP_201_CREATED
)
def create_spin(
    session_id: UUID, payload: CreateSpinRequest, db: DbSession, user: CurrentUser
) -> Spin:
    session = require_active(get_owned_session(db, user.id, session_id))
    variant = db.get(GameVariant, session.game_variant_id)
    config = GameVariantConfig.model_validate(variant.categories_json)

    if payload.result_value not in config.possible_outcomes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"'{payload.result_value}' no es un resultado posible de esta variante"
            ),
        )

    ultimo = db.scalar(
        select(func.max(Spin.spin_index)).where(Spin.session_id == session.id)
    )
    spin = Spin(
        session_id=session.id,
        spin_index=0 if ultimo is None else ultimo + 1,
        result_value=payload.result_value,
        source=payload.source.value,
        # Se guardan antes de resolver nada, para poder volver aqui si se deshace.
        stage_martingale_before=session.stage_martingale,
        stage_two_sector_before=session.stage_two_sector,
    )
    db.add(spin)
    db.flush()  # asigna el id del giro, que la resolucion necesita

    # Importados aqui y no arriba porque ambos modulos importan este: es una
    # dependencia circular.
    from app.api.v1.bets import resolve_pending_bets
    from app.api.v1.recommendations import (
        build_recommendation,
        persist_recommendation,
        resolve_pending_recommendation,
        stakes_for,
    )

    motor_config = GameConfig.from_dict(variant.categories_json)

    # Las apuestas reales se resuelven contra este giro y mueven la banca. Los
    # escalones los mueve el cierre de la recomendacion anterior, pero solo el de
    # las gestiones con las que se aposto en este giro: sin apuesta, la serie no
    # continua ni se cierra.
    resueltas = resolve_pending_bets(db, session, motor_config, spin)
    seguidas = frozenset(bk.Strategy(b.strategy) for b in resueltas if b.strategy)
    resolve_pending_recommendation(db, session, motor_config, spin, seguidas)

    # Con el giro ya dentro, se emite la recomendacion del giro siguiente. Es lo
    # que hace que la tarjeta se recalcule sola al ingresar cada numero.
    historial = list(
        db.scalars(
            select(Spin.result_value)
            .where(Spin.session_id == session.id)
            .order_by(Spin.spin_index.asc())
        )
    )
    siguiente = build_recommendation(db, motor_config, session, historial)
    montos = stakes_for(session, siguiente)
    # El monto que se guarda es el de la progresion que el mercado admite y que
    # mas se usa como referencia: la primera aplicable del menu.
    aplicable = next((m for m in montos if m.applicable), None)
    persist_recommendation(
        db, session, siguiente, spin, aplicable.total_bet if aplicable else None
    )

    db.commit()
    db.refresh(spin)
    return spin


@router.post(
    "/{session_id}/spins/bulk",
    response_model=BulkSpinsResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_spins_bulk(
    session_id: UUID, payload: BulkSpinsRequest, db: DbSession, user: CurrentUser
) -> BulkSpinsResponse:
    """Carga inicial: registra de una vez los numeros ya observados en la mesa.

    El usuario declara en que orden los escribio y el backend normaliza siempre a
    orden cronologico ascendente antes de guardar (§3.5). Adivinar el orden no es
    aceptable: el motor pondera por recencia, asi que invertirlo en silencio da
    un analisis equivocado sin ningun error visible.
    """
    session = require_active(get_owned_session(db, user.id, session_id))
    variant = db.get(GameVariant, session.game_variant_id)
    config = GameConfig.from_dict(variant.categories_json)

    try:
        resultado = prepare_bulk_entry(
            config, payload.values, EntryOrder(payload.order.value)
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    if not resultado.is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Hay valores que no pertenecen a esta variante",
                "errors": resultado.invalid_values,
            },
        )

    ultimo = db.scalar(
        select(func.max(Spin.spin_index)).where(Spin.session_id == session.id)
    )
    siguiente = 0 if ultimo is None else ultimo + 1

    giros = [
        Spin(
            session_id=session.id,
            spin_index=siguiente + i,
            result_value=valor,
            source="initial_batch",
        )
        for i, valor in enumerate(resultado.values)
    ]
    db.add_all(giros)
    db.flush()

    # Con el historial ya cargado se emite la primera recomendacion de la mesa,
    # para que la tarjeta tenga algo que decir antes del primer giro nuevo. La
    # carga inicial no resuelve nada: son numeros que ya habian salido cuando no
    # habia ninguna recomendacion emitida contra ellos.
    from app.api.v1.recommendations import (
        build_recommendation,
        persist_recommendation,
        stakes_for,
    )

    historial = list(
        db.scalars(
            select(Spin.result_value)
            .where(Spin.session_id == session.id)
            .order_by(Spin.spin_index.asc())
        )
    )
    siguiente = build_recommendation(db, config, session, historial)
    montos = stakes_for(session, siguiente)
    aplicable = next((m for m in montos if m.applicable), None)
    persist_recommendation(
        db, session, siguiente, giros[-1] if giros else None,
        aplicable.total_bet if aplicable else None,
    )

    db.commit()
    for g in giros:
        db.refresh(g)

    return BulkSpinsResponse(created=len(giros), spins=giros)


@router.delete("/{session_id}/spins/{spin_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_spin(
    session_id: UUID, spin_id: UUID, db: DbSession, user: CurrentUser
) -> Response:
    """Deshacer: solo se puede borrar el ultimo giro.

    Borrar uno del medio dejaria huecos en `spin_index`, y el decaimiento por
    recencia (§2.3) pesa cada observacion por su antiguedad — un hueco
    desplazaria en silencio el peso de todos los giros posteriores.

    Si el giro habia resuelto apuestas, deshacerlo tiene que deshacer tambien su
    efecto: las apuestas vuelven a estar pendientes, la banca recupera lo que
    movieron y el escalon vuelve al que habia antes. Lo que se deshace es el
    numero mal tecleado, no la apuesta — esa se hizo de verdad y sigue viva.
    """
    session = require_active(get_owned_session(db, user.id, session_id))
    spin = db.scalar(
        select(Spin).where(Spin.id == spin_id, Spin.session_id == session.id)
    )
    if spin is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Giro no encontrado")

    ultimo = db.scalar(
        select(func.max(Spin.spin_index)).where(Spin.session_id == session.id)
    )
    if spin.spin_index != ultimo:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo se puede deshacer el último giro registrado",
        )

    # Deshacer el efecto del giro antes de borrarlo.
    for bet in db.scalars(
        select(Bet).where(Bet.spin_id == spin.id, Bet.status == "resolved")
    ):
        session.bankroll_current = float(session.bankroll_current) - float(
            bet.net_change or 0
        )
        bet.status = "pending"
        bet.spin_id = None
        bet.won = None
        bet.payout = None
        bet.net_change = None
        bet.resolved_at = None

    if spin.stage_martingale_before is not None:
        session.stage_martingale = spin.stage_martingale_before
    if spin.stage_two_sector_before is not None:
        session.stage_two_sector = spin.stage_two_sector_before

    # Las recomendaciones tambien se deshacen, y en los dos sentidos:
    #
    # - la que este giro resolvio vuelve a quedar pendiente, porque el resultado
    #   contra el que se marco deja de existir;
    # - la que se emitio despues de este giro se borra, porque describia un
    #   historial que ya no es el que hay.
    #
    # Sin esto, deshacer un numero mal tecleado dejaria un HIT o un MISS falso en
    # el historico, que es justo lo que el backtest mide.
    for rec in db.scalars(
        select(StatisticalSuggestion).where(
            StatisticalSuggestion.resolved_spin_id == spin.id
        )
    ):
        rec.outcome = "PENDING"
        rec.resolved_spin_id = None
    for rec in db.scalars(
        select(StatisticalSuggestion).where(StatisticalSuggestion.spin_id == spin.id)
    ):
        db.delete(rec)

    db.delete(spin)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
