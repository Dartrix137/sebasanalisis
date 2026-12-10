"""Capital y registro de apuestas de deportes (Fase 6, tarea 9; §8.4 n.º 7).

El calculo es de `engine/sports/bankroll.py` (puro); aqui se lee la base.

- **Reales y simuladas nunca se mezclan**: cada una lleva su propia cuenta con
  el mismo capital configurado. La simulacion es para probar sin dinero real,
  con las mismas reglas y los mismos limites.
- El saldo es el capital inicial mas la ganancia neta de las liquidadas; lo
  que esta en juego son los montos de las pendientes.
- **Estado de parar**: `stop_reason` solo cuando ya no cabe ninguna apuesta
  (`max_stake_cents` en 0), asi coincide con lo que acepta el registro. Si la
  apuesta configurada no cabe pero una menor si, `next_stake_fits` es falso.
- El capital se bloquea (`FOR UPDATE`) mientras se registra o corrige una
  apuesta: dos registros a la vez no pueden pasar juntos un limite.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.sports.bankroll import (
    BetRecord,
    StopReason,
    Summary,
    max_stake_cents,
    near_loss_limit,
    stake_cents,
    stop_reason,
    summarize,
)
from app.models import SportsBankroll, SportsBet, SportsCompetition, SportsEvent


@dataclass(frozen=True)
class AccountState:
    balance_cents: int
    open_exposure_cents: int
    next_stake_cents: int
    max_stake_cents: int
    #: Por que no cabe ninguna apuesta (ni de un centavo), o None.
    stop_reason: StopReason | None
    #: La apuesta configurada cabe en los limites.
    next_stake_fits: bool
    near_loss_limit: bool


def get_bankroll(db: Session, user_id: uuid.UUID, *, lock: bool = False) -> SportsBankroll | None:
    query = select(SportsBankroll).where(SportsBankroll.user_id == user_id)
    if lock:
        query = query.with_for_update()
    return db.scalar(query)


def user_bets(db: Session, user_id: uuid.UUID, simulated: bool) -> list[tuple[SportsBet, str]]:
    """Las apuestas de la cuenta (reales o simuladas) con el deporte de cada una."""
    rows = db.execute(
        select(SportsBet, SportsCompetition.sport)
        .join(SportsEvent, SportsEvent.id == SportsBet.event_id)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(SportsBet.user_id == user_id, SportsBet.simulated.is_(simulated))
        .order_by(SportsBet.created_at, SportsBet.id)
    ).tuples()
    return [(bet, sport) for bet, sport in rows]


def record(bet: SportsBet, sport: str) -> BetRecord:
    return BetRecord(
        sport=sport,
        market_key=bet.market_key,
        status=bet.status,
        stake_cents=bet.stake_cents,
        odds=bet.odds,
        profit_cents=bet.profit_cents,
        settled_at=bet.settled_at,
    )


def summary(bankroll: SportsBankroll, bets: list[tuple[SportsBet, str]]) -> Summary:
    return summarize([record(b, s) for b, s in bets], initial_cents=bankroll.initial_cents)


def account_state(
    bankroll: SportsBankroll, bets: list[tuple[SportsBet, str]], *, exclude: uuid.UUID | None = None
) -> AccountState:
    """El estado de la cuenta. `exclude` deja fuera de lo que esta en juego una
    apuesta pendiente que se esta corrigiendo."""
    s = summary(bankroll, bets)
    open_exposure = s.open_exposure_cents - sum(
        b.stake_cents for b, _ in bets if b.id == exclude and b.status == "pending"
    )
    nxt = stake_cents(bankroll.stake_mode, bankroll.stake_value, s.balance_cents)
    args = (s.balance_cents, bankroll.initial_cents, bankroll.loss_limit_cents)
    return AccountState(
        balance_cents=s.balance_cents,
        open_exposure_cents=open_exposure,
        next_stake_cents=nxt,
        max_stake_cents=max_stake_cents(*args, open_exposure, bankroll.max_exposure_cents),
        stop_reason=stop_reason(*args, open_exposure, bankroll.max_exposure_cents, 1),
        next_stake_fits=stop_reason(*args, open_exposure, bankroll.max_exposure_cents, nxt) is None,
        near_loss_limit=near_loss_limit(*args),
    )


def check_stake(state: AccountState, bankroll: SportsBankroll, stake: int) -> StopReason | None:
    """Por que los limites no dejan una apuesta de `stake`, o None."""
    return stop_reason(
        state.balance_cents,
        bankroll.initial_cents,
        bankroll.loss_limit_cents,
        state.open_exposure_cents,
        bankroll.max_exposure_cents,
        stake,
    )


def balances_after(bankroll: SportsBankroll, bets: list[tuple[SportsBet, str]]) -> dict[uuid.UUID, int]:
    """El saldo despues de cada liquidada, en orden de liquidacion."""
    settled = sorted(
        (b for b, _ in bets if b.status != "pending" and b.settled_at is not None),
        key=lambda b: (b.settled_at, b.created_at, b.id),
    )
    out: dict[uuid.UUID, int] = {}
    balance = bankroll.initial_cents
    for b in settled:
        balance += b.profit_cents or 0
        out[b.id] = balance
    return out
