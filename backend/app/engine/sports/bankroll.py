"""Gestion de capital de deportes (Fase 6, tarea 9; §8.4 n.º 7). Python puro.

Apuesta **fija** (un monto) o **proporcional** (un porcentaje del saldo). Sin
martingala, sin dos sectores y sin Kelly, que supone una ventaja que no se
puede afirmar. El monto nunca depende de la ultima perdida: el proporcional
baja con el saldo, nunca sube para recuperar.

El estado de parar se deriva del saldo, como en la ruleta
(`engine/bankroll.stop_reason`):

- **capital agotado**: lo disponible (saldo menos lo que esta en juego) no
  cubre la apuesta;
- **limite de perdida**: la perdida desde el capital inicial, mas lo que esta
  en juego y la apuesta nueva, si todo se perdiera, pasaria el limite. Es el
  peor caso: con el limite configurado, nunca se puede llegar a perder mas;
- **exposicion maxima**: lo que esta en juego mas la apuesta nueva pasa el
  maximo.

Ninguna gestion cambia el margen de la casa.

Todo en centavos enteros; el saldo es el capital inicial mas la ganancia neta
de las apuestas liquidadas (`profit_cents`).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_FLOOR, Decimal
from enum import Enum

#: Desde que fraccion del limite de perdida se avisa (80 %).
NEAR_LOSS_LIMIT = Decimal("0.8")


class StopReason(str, Enum):
    bankroll_exhausted = "bankroll_exhausted"
    loss_limit = "loss_limit"
    max_exposure = "max_exposure"


def stake_cents(mode: str, value: Decimal, balance_cents: int) -> int:
    """El monto de la siguiente apuesta. `fixed`: `value` en centavos.
    `proportional`: `value` es el porcentaje del saldo (2.5 = 2,5 %), hacia
    abajo al centavo. Sin saldo, 0."""
    if mode == "fixed":
        return int(value.to_integral_value(rounding=ROUND_FLOOR))
    if mode == "proportional":
        if balance_cents <= 0:
            return 0
        return int((Decimal(balance_cents) * value / Decimal(100)).to_integral_value(rounding=ROUND_FLOOR))
    raise ValueError(f"modo de apuesta desconocido: {mode}")


def _loss_room(balance_cents: int, initial_cents: int, loss_limit_cents: int, open_exposure_cents: int) -> int:
    """Cuanto mas se puede arriesgar sin pasar el limite si todo lo abierto se pierde."""
    return loss_limit_cents - (initial_cents - balance_cents) - open_exposure_cents


def max_stake_cents(
    balance_cents: int,
    initial_cents: int,
    loss_limit_cents: int | None,
    open_exposure_cents: int,
    max_exposure_cents: int | None,
) -> int:
    """El monto mas alto que dejan los limites configurados (nunca negativo)."""
    bounds = [balance_cents - open_exposure_cents]
    if loss_limit_cents is not None:
        bounds.append(_loss_room(balance_cents, initial_cents, loss_limit_cents, open_exposure_cents))
    if max_exposure_cents is not None:
        bounds.append(max_exposure_cents - open_exposure_cents)
    return max(0, min(bounds))


def stop_reason(
    balance_cents: int,
    initial_cents: int,
    loss_limit_cents: int | None,
    open_exposure_cents: int,
    max_exposure_cents: int | None,
    next_stake_cents: int,
) -> StopReason | None:
    """Por que no se puede hacer una apuesta de `next_stake_cents`, o None."""
    if next_stake_cents <= 0 or next_stake_cents > balance_cents - open_exposure_cents:
        return StopReason.bankroll_exhausted
    if loss_limit_cents is not None and next_stake_cents > _loss_room(
        balance_cents, initial_cents, loss_limit_cents, open_exposure_cents
    ):
        return StopReason.loss_limit
    if max_exposure_cents is not None and open_exposure_cents + next_stake_cents > max_exposure_cents:
        return StopReason.max_exposure
    return None


def near_loss_limit(balance_cents: int, initial_cents: int, loss_limit_cents: int | None) -> bool:
    """La perdida desde el capital inicial llego al 80 % del limite, sin alcanzarlo."""
    if loss_limit_cents is None:
        return False
    loss = initial_cents - balance_cents
    return NEAR_LOSS_LIMIT * loss_limit_cents <= loss < loss_limit_cents


# ---------- Estadisticas ----------


@dataclass(frozen=True)
class BetRecord:
    """Lo que las estadisticas leen de una apuesta registrada."""

    sport: str
    market_key: str
    #: pending | won | lost | void
    status: str
    stake_cents: int
    odds: Decimal
    profit_cents: int | None
    settled_at: datetime | None


@dataclass(frozen=True)
class BetTotals:
    bets: int
    won: int
    lost: int
    void: int
    pending: int
    #: Lo apostado en las ganadas y las perdidas (las devueltas no cuentan).
    staked_cents: int
    profit_cents: int
    #: Ganancia neta sobre lo apostado; None si no hay ganadas ni perdidas.
    roi: float | None
    #: Las ganadas que se esperarian por las cuotas (suma de 1/cuota de las
    #: ganadas y perdidas): las ganadas siempre viajan con su referencia.
    won_expected_by_odds: float


@dataclass(frozen=True)
class MarketTotals(BetTotals):
    sport: str = ""
    market_key: str = ""


@dataclass(frozen=True)
class BalancePoint:
    at: datetime
    balance_cents: int


@dataclass(frozen=True)
class Summary:
    total: BetTotals
    by_market: tuple[MarketTotals, ...]
    balance_cents: int
    open_exposure_cents: int
    evolution: tuple[BalancePoint, ...]


def _totals(bets: Iterable[BetRecord]) -> BetTotals:
    rows = list(bets)
    decided = [b for b in rows if b.status in ("won", "lost")]
    staked = sum(b.stake_cents for b in decided)
    profit = sum(b.profit_cents or 0 for b in rows if b.status != "pending")
    return BetTotals(
        bets=len(rows),
        won=sum(1 for b in rows if b.status == "won"),
        lost=sum(1 for b in rows if b.status == "lost"),
        void=sum(1 for b in rows if b.status == "void"),
        pending=sum(1 for b in rows if b.status == "pending"),
        staked_cents=staked,
        profit_cents=profit,
        roi=None if staked == 0 else profit / staked,
        won_expected_by_odds=float(sum((Decimal(1) / b.odds for b in decided), Decimal(0))),
    )


def summarize(bets: Sequence[BetRecord], *, initial_cents: int) -> Summary:
    """Resumen de un conjunto de apuestas (todas reales o todas simuladas: el
    llamador nunca las mezcla)."""
    groups: dict[tuple[str, str], list[BetRecord]] = {}
    for b in bets:
        groups.setdefault((b.sport, b.market_key), []).append(b)
    by_market = tuple(
        MarketTotals(**_totals(rows).__dict__, sport=sport, market_key=key)
        for (sport, key), rows in sorted(groups.items())
    )
    settled = sorted(
        (b for b in bets if b.status != "pending" and b.settled_at is not None),
        key=lambda b: b.settled_at or datetime.min,
    )
    balance = initial_cents
    evolution: list[BalancePoint] = []
    for b in settled:
        balance += b.profit_cents or 0
        assert b.settled_at is not None
        evolution.append(BalancePoint(at=b.settled_at, balance_cents=balance))
    return Summary(
        total=_totals(bets),
        by_market=by_market,
        balance_cents=initial_cents + sum(b.profit_cents or 0 for b in bets if b.status != "pending"),
        open_exposure_cents=sum(b.stake_cents for b in bets if b.status == "pending"),
        evolution=tuple(evolution),
    )
