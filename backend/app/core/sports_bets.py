"""Capital y registro de apuestas de deportes (Fase 6, tarea 9; §8.4 n.º 7).

El calculo es de `engine/sports/bankroll.py` (puro); aqui se lee la base.

- **Reales y simuladas nunca se mezclan**: cada una lleva su propia cuenta, con
  sus etapas y sus movimientos. La simulacion es para probar sin dinero real,
  con las mismas reglas y los mismos limites.
- El capital va por **etapas** (`SportsBankrollStage`), con una sola abierta por
  cuenta. Una apuesta cuenta en su `stage_id`, nunca por su fecha. El saldo es el
  capital inicial de la etapa mas la ganancia neta de sus liquidadas y sus
  movimientos; lo que esta en juego son los montos de las pendientes.
- **El capital y el monto son opcionales** (2026-12-26). Una apuesta sin monto va
  en su etapa y no mueve su dinero; una registrada sin capital no va en ninguna,
  ni entra despues al configurarlo.
- **Una sola moneda por cuenta**: la del capital o, sin el, la de las apuestas con
  monto. Con dos, el ROI sumaria cosas distintas.
- **Estado de parar**: `stop_reason` solo cuando ya no cabe ningun monto
  (`max_stake_cents` en 0), asi coincide con lo que acepta el registro.
- El capital se bloquea (`FOR UPDATE`) mientras se registra o corrige una
  apuesta, se anota un movimiento o se abre una etapa: dos registros a la vez no
  pueden pasar juntos un limite. Sin capital, el candado es la cuenta
  (`lock_account`). **Siempre antes que las filas de apuestas**: al
  reves, abrir una etapa y corregir una apuesta se podrian bloquear entre si.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.sports.bankroll import (
    BetRecord,
    Movement,
    MovementKind,
    StopReason,
    Summary,
    max_stake_cents,
    near_loss_limit,
    stop_reason,
    summarize,
)
from app.engine.sports.parlay import PARLAY
from app.engine.sports.settlement import Settlement, profit_cents
from app.models import (
    SportsBankroll,
    SportsBankrollMovement,
    SportsBankrollStage,
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsParlay,
    User,
)


@dataclass(frozen=True)
class StageLedger:
    """Una etapa con todos sus movimientos, tambien los anulados, por hora."""

    stage: SportsBankrollStage
    movements: list[SportsBankrollMovement]

    @property
    def active(self) -> list[Movement]:
        return [
            Movement(kind=MovementKind(m.kind), amount_cents=m.amount_cents, at=m.created_at)
            for m in self.movements
            if m.voided_at is None
        ]


@dataclass(frozen=True)
class Account:
    """La cuenta real o la simulada: sus etapas, por numero, y todas sus apuestas."""

    ledgers: list[StageLedger]
    bets: list[tuple[SportsBet, str]]
    parlays: list[SportsParlay]

    @property
    def current(self) -> StageLedger:
        """La etapa abierta: es la ultima. Solo con el capital configurado."""
        return self.ledgers[-1]

    @property
    def has_unstaged(self) -> bool:
        """Hay apuestas registradas sin capital."""
        return any(b.stage_id is None for b, _ in self.bets) or any(p.stage_id is None for p in self.parlays)

    def number_of(self, bet: SportsBet | SportsParlay) -> int | None:
        if bet.stage_id is None:
            return None
        return next(x.stage.number for x in self.ledgers if x.stage.id == bet.stage_id)

    def only(self, number: int) -> Account | None:
        """La cuenta con una sola etapa y lo que cuenta en ella; None si no existe."""
        ledger = next((x for x in self.ledgers if x.stage.number == number), None)
        if ledger is None:
            return None
        return Account(
            ledgers=[ledger],
            bets=[(b, s) for b, s in self.bets if b.stage_id == ledger.stage.id],
            parlays=[p for p in self.parlays if p.stage_id == ledger.stage.id],
        )

    def all_stages_summary(self) -> Summary:
        """Los totales de todas las etapas. El saldo y la evolucion no se usan:
        solo tienen sentido dentro de una etapa."""
        records = [record(b, s) for b, s in self.bets] + [parlay_record(p) for p in self.parlays]
        return summarize(records, initial_cents=0)

    def summary(self, ledger: StageLedger) -> Summary:
        """El resumen de una etapa: solo sus apuestas y sus movimientos."""
        sid = ledger.stage.id
        records = [record(b, s) for b, s in self.bets if b.stage_id == sid]
        records += [parlay_record(p) for p in self.parlays if p.stage_id == sid]
        return summarize(records, initial_cents=ledger.stage.initial_cents, movements=ledger.active)


@dataclass(frozen=True)
class AccountState:
    balance_cents: int
    #: El resultado de las apuestas liquidadas.
    profit_cents: int
    open_exposure_cents: int
    max_stake_cents: int
    #: Por que no cabe ningun monto (ni de un centavo), o None.
    stop_reason: StopReason | None
    #: Sin lo que esta en juego si cabria: lo que frena no es lo ya perdido.
    stop_by_open_bets: bool
    near_loss_limit: bool


def get_bankroll(db: Session, user_id: uuid.UUID, *, lock: bool = False) -> SportsBankroll | None:
    query = select(SportsBankroll).where(SportsBankroll.user_id == user_id)
    if lock:
        query = query.with_for_update()
    return db.scalar(query)


def lock_account(db: Session, user_id: uuid.UUID) -> SportsBankroll | None:
    """El capital, bloqueado; sin capital, None con la cuenta bloqueada. Si otra
    pestaña lo esta configurando a la vez, se la espera y se sigue sobre lo que creo."""
    bankroll = get_bankroll(db, user_id, lock=True)
    if bankroll is None:
        db.execute(select(User.id).where(User.id == user_id).with_for_update())
        bankroll = get_bankroll(db, user_id, lock=True)
    return bankroll


def used_currency(db: Session, user_id: uuid.UUID) -> str | None:
    """La moneda de las apuestas con monto de la cuenta, reales o simuladas."""
    for model in (SportsBet, SportsParlay):
        found = db.scalar(select(model.currency).where(model.user_id == user_id, model.currency.is_not(None)).limit(1))
        if found is not None:
            return found
    return None


def bet_profit(stake_cents: int | None, odds: Decimal, outcome: Settlement) -> int | None:
    """La ganancia neta; None si la apuesta no tiene monto."""
    return None if stake_cents is None else profit_cents(stake_cents, odds, outcome)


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


def user_parlays(db: Session, user_id: uuid.UUID, simulated: bool) -> list[SportsParlay]:
    """Las combinadas de la cuenta (reales o simuladas), por `created_at` y luego `id`."""
    return list(
        db.scalars(
            select(SportsParlay)
            .where(SportsParlay.user_id == user_id, SportsParlay.simulated.is_(simulated))
            .order_by(SportsParlay.created_at, SportsParlay.id)
        )
    )


def parlay_record(p: SportsParlay) -> BetRecord:
    """Una combinada como una apuesta mas para el capital y las estadisticas: con la
    cuota con la que se pago, o la total mientras no se liquida."""
    return BetRecord(
        sport=PARLAY,
        market_key=PARLAY,
        status=p.status,
        stake_cents=p.stake_cents,
        odds=p.effective_odds or p.total_odds,
        profit_cents=p.profit_cents,
        settled_at=p.settled_at,
    )


def open_stage(db: Session, user_id: uuid.UUID, simulated: bool) -> SportsBankrollStage:
    """La etapa abierta de una cuenta con el capital configurado."""
    return db.scalars(
        select(SportsBankrollStage).where(
            SportsBankrollStage.user_id == user_id,
            SportsBankrollStage.simulated.is_(simulated),
            SportsBankrollStage.closed_at.is_(None),
        )
    ).one()


def stage_ledgers(db: Session, user_id: uuid.UUID, simulated: bool) -> list[StageLedger]:
    stages = db.scalars(
        select(SportsBankrollStage)
        .where(SportsBankrollStage.user_id == user_id, SportsBankrollStage.simulated.is_(simulated))
        .order_by(SportsBankrollStage.number)
    ).all()
    movements: dict[uuid.UUID, list[SportsBankrollMovement]] = {s.id: [] for s in stages}
    for m in db.scalars(
        select(SportsBankrollMovement)
        .where(SportsBankrollMovement.stage_id.in_(movements))
        .order_by(SportsBankrollMovement.created_at, SportsBankrollMovement.id)
    ):
        movements[m.stage_id].append(m)
    return [StageLedger(stage=s, movements=movements[s.id]) for s in stages]


def load_account(db: Session, user_id: uuid.UUID, simulated: bool) -> Account:
    # Las etapas van al final: leidas sin candado, si se abre una mientras tanto,
    # toda apuesta leida tiene ya su etapa en la lista.
    bets = user_bets(db, user_id, simulated)
    parlays = user_parlays(db, user_id, simulated)
    return Account(ledgers=stage_ledgers(db, user_id, simulated), bets=bets, parlays=parlays)


def account_state(
    bankroll: SportsBankroll, account: Account, *, exclude: uuid.UUID | None = None
) -> AccountState:
    """El estado de la cuenta en su etapa abierta. `exclude` deja fuera de lo que esta en juego una
    apuesta o combinada pendiente que se esta corrigiendo (los ids son unicos
    entre las dos tablas)."""
    s = account.summary(account.current)
    excluded = sum(
        b.stake_cents or 0 for b, _ in account.bets if b.id == exclude and b.status == "pending"
    ) + sum(
        p.stake_cents or 0 for p in account.parlays if p.id == exclude and p.status == "pending"
    )
    open_exposure = s.open_exposure_cents - excluded
    args = (s.balance_cents, s.total.profit_cents, bankroll.loss_limit_cents)
    reason = stop_reason(*args, open_exposure, bankroll.max_exposure_cents, 1)
    return AccountState(
        balance_cents=s.balance_cents,
        profit_cents=s.total.profit_cents,
        open_exposure_cents=open_exposure,
        max_stake_cents=max_stake_cents(*args, open_exposure, bankroll.max_exposure_cents),
        stop_reason=reason,
        stop_by_open_bets=reason is not None
        and stop_reason(*args, 0, bankroll.max_exposure_cents, 1) is None,
        near_loss_limit=near_loss_limit(s.total.profit_cents, bankroll.loss_limit_cents),
    )


def check_stake(state: AccountState, bankroll: SportsBankroll, stake: int) -> StopReason | None:
    """Por que los limites no dejan una apuesta de `stake`, o None."""
    return stop_reason(
        state.balance_cents,
        state.profit_cents,
        bankroll.loss_limit_cents,
        state.open_exposure_cents,
        bankroll.max_exposure_cents,
        stake,
    )


def balances_after(account: Account) -> dict[uuid.UUID, int]:
    """El saldo despues de cada liquidada con monto (apuestas y combinadas juntas), en orden
    de liquidacion y dentro de su propia etapa, con los movimientos de por medio."""
    out: dict[uuid.UUID, int] = {}
    for ledger in account.ledgers:
        settled: list[SportsBet | SportsParlay] = [
            x
            for x in [*(b for b, _ in account.bets), *account.parlays]
            if x.stage_id == ledger.stage.id and x.status != "pending"
            and x.settled_at is not None and x.stake_cents is not None
        ]
        settled.sort(key=lambda x: (x.settled_at, x.created_at, x.id))
        movements = ledger.active
        balance = ledger.stage.initial_cents
        for x in settled:
            # A igual hora, el movimiento va antes, como en la evolucion del saldo.
            while movements and x.settled_at is not None and movements[0].at <= x.settled_at:
                balance += movements.pop(0).signed_cents
            balance += x.profit_cents or 0
            out[x.id] = balance
    return out
