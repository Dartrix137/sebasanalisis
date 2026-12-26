"""Recargas, retiros y etapas del capital de deportes (diseño del 2026-12-22).

Todo se llama con el capital ya bloqueado (`get_bankroll(..., lock=True)`) y sin
hacer commit: lo hace la ruta. Un `StageError` lleva el codigo y el mensaje de
la respuesta 409.

- Un movimiento es una anotacion: la plataforma no mueve dinero. No se edita ni
  se borra, se anula.
- **Una etapa nueva se abre de inmediato**, tambien con el limite de perdida
  alcanzado (decidido por el usuario el 2026-12-22, que descarto una espera de
  24 horas). La anterior queda guardada con su resultado.
- Una etapa sin usar no se cierra: cambia su capital inicial. Es la forma de
  corregir un monto mal escrito.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.sports_bets import Account, load_account
from app.engine.sports.bankroll import MovementKind
from app.models import (
    SportsBankroll,
    SportsBankrollMovement,
    SportsBankrollStage,
    SportsBet,
    SportsParlay,
)


class StageError(Exception):
    def __init__(self, code: str, message: str, **extra: object) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


def available_cents(account: Account) -> int:
    """El saldo de la etapa abierta menos lo que esta en juego. Una correccion lo
    puede dejar negativo."""
    s = account.summary(account.current)
    return s.balance_cents - s.open_exposure_cents


def stage_unused(account: Account) -> bool:
    """La etapa abierta no tiene apuestas con monto ni movimientos, tampoco anulados."""
    ledger = account.current
    return not ledger.movements and all(
        x.stage_id != ledger.stage.id or x.stake_cents is None for x in [*(b for b, _ in account.bets), *account.parlays]
    )


def add_movement(
    db: Session,
    bankroll: SportsBankroll,
    simulated: bool,
    kind: MovementKind,
    amount_cents: int,
    now: datetime,
) -> SportsBankrollMovement:
    account = load_account(db, bankroll.user_id, simulated)
    if kind is MovementKind.withdrawal:
        available = available_cents(account)
        if amount_cents > available:
            raise StageError(
                "exceeds_available",
                "No puedes retirar más de lo disponible: tu saldo menos lo que tienes en juego",
                available_cents=max(0, available),
            )
    movement = SportsBankrollMovement(
        stage_id=account.current.stage.id, kind=kind.value, amount_cents=amount_cents, created_at=now
    )
    db.add(movement)
    db.flush()
    return movement


def void_movement(db: Session, bankroll: SportsBankroll, movement_id: uuid.UUID, now: datetime) -> bool:
    """Anula un movimiento de la etapa abierta. False si no es de esta cuenta."""
    found = db.execute(
        select(SportsBankrollMovement, SportsBankrollStage)
        .join(SportsBankrollStage, SportsBankrollStage.id == SportsBankrollMovement.stage_id)
        .where(SportsBankrollMovement.id == movement_id, SportsBankrollStage.user_id == bankroll.user_id)
    ).one_or_none()
    if found is None:
        return False
    movement, stage = found
    if stage.closed_at is not None:
        raise StageError("stage_closed", "Ese movimiento es de una etapa cerrada")
    if movement.voided_at is not None:
        raise StageError("already_voided", "Ese movimiento ya está anulado")
    if movement.kind == MovementKind.deposit.value:
        available = available_cents(load_account(db, bankroll.user_id, stage.simulated))
        if movement.amount_cents > available:
            raise StageError(
                "exceeds_available",
                "No puedes anular esa recarga: ya usaste parte de ese dinero",
                available_cents=max(0, available),
            )
    movement.voided_at = now
    db.flush()
    return True


def start_stage(
    db: Session,
    bankroll: SportsBankroll,
    simulated: bool,
    closing_number: int,
    seen_unused: bool,
    initial_cents: int,
    now: datetime,
) -> SportsBankrollStage:
    """Cierra la etapa abierta y abre otra, o cambia el monto de una sin usar.

    `closing_number` y `seen_unused` son lo que el usuario ve en pantalla: la
    etapa, y si esta sin usar. Si algo cambio (un doble clic, una apuesta desde
    otra pestaña), no se toca nada: cerrar una etapa no se deshace, y quien solo
    queria corregir el monto no vio el aviso.
    """
    account = load_account(db, bankroll.user_id, simulated)
    current = account.current.stage
    unused = stage_unused(account)
    if current.number != closing_number or unused != seen_unused:
        raise StageError("stage_changed", "Tu etapa ya cambió: revisa el capital de nuevo")
    exposure = account.summary(account.current).open_exposure_cents
    if initial_cents < exposure:
        raise StageError(
            "initial_below_exposure",
            "La etapa nueva no puede empezar con menos de lo que tienes en juego",
            open_exposure_cents=exposure,
        )
    if unused:
        current.initial_cents = initial_cents
        db.flush()
        return current
    current.closed_at = now
    db.flush()  # antes de abrir la otra: solo puede haber una abierta (indice unico)
    stage = SportsBankrollStage(
        user_id=bankroll.user_id,
        simulated=simulated,
        number=current.number + 1,
        initial_cents=initial_cents,
        started_at=now,
    )
    db.add(stage)
    db.flush()
    # Si la liquidacion programada esta cerrando una, este UPDATE la espera y
    # vuelve a mirar el estado: ya liquidada, se queda en la etapa anterior.
    for model in (SportsBet, SportsParlay):
        db.execute(
            update(model)
            .where(model.stage_id == current.id, model.status == "pending")
            .values(stage_id=stage.id)
        )
    return stage
