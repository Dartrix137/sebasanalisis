"""Gestion de capital de deportes (Fase 6, tarea 9; §8.4 n.º 7). Python puro.

El capital y el monto son **opcionales** (requerimientos del cliente, p. 10;
2026-12-26). El motor no sugiere montos: sin apuesta fija ni proporcional, sin
martingala, sin dos sectores y sin Kelly. Una apuesta sin monto cuenta para la
efectividad y no para el saldo, el resultado ni el ROI.

El estado de parar se deriva del saldo, como en la ruleta
(`engine/bankroll.stop_reason`):

- **capital agotado**: lo disponible (saldo menos lo que esta en juego) no
  cubre la apuesta;
- **limite de perdida**: lo perdido en las apuestas de la etapa, mas lo que
  esta en juego y la apuesta nueva, si todo se perdiera, pasaria el limite. Es
  el peor caso: con el limite configurado, una etapa no puede perder mas;
- **exposicion maxima**: lo que esta en juego mas la apuesta nueva pasa el
  maximo.

Ninguna gestion cambia el margen de la casa.

El capital va por **etapas** (2026-12-22): cada una con su capital inicial, sus
apuestas y sus movimientos. Todo en centavos enteros; el saldo es el capital
inicial de la etapa, mas la ganancia neta de sus apuestas liquidadas
(`profit_cents`), mas las recargas, menos los retiros. **Un movimiento no es una
perdida ni una ganancia**: cambia el saldo, nunca el resultado, el rendimiento
ni lo que queda del limite de perdida.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Literal

#: Desde que fraccion del limite de perdida se avisa (80 %).
NEAR_LOSS_LIMIT = Decimal("0.8")


class StopReason(str, Enum):
    bankroll_exhausted = "bankroll_exhausted"
    loss_limit = "loss_limit"
    max_exposure = "max_exposure"


class MovementKind(str, Enum):
    deposit = "deposit"
    withdrawal = "withdrawal"


@dataclass(frozen=True)
class Movement:
    """Una recarga o un retiro que anota el usuario. `amount_cents` es positivo."""

    kind: MovementKind
    amount_cents: int
    at: datetime

    @property
    def signed_cents(self) -> int:
        return self.amount_cents if self.kind is MovementKind.deposit else -self.amount_cents


def _loss_room(profit_cents: int, loss_limit_cents: int, open_exposure_cents: int) -> int:
    """Cuanto mas se puede arriesgar sin pasar el limite si todo lo abierto se pierde."""
    return loss_limit_cents + profit_cents - open_exposure_cents


def max_stake_cents(
    balance_cents: int,
    profit_cents: int,
    loss_limit_cents: int | None,
    open_exposure_cents: int,
    max_exposure_cents: int | None,
) -> int:
    """El monto mas alto que dejan los limites configurados (nunca negativo).
    `profit_cents` es el resultado de las apuestas de la etapa."""
    bounds = [balance_cents - open_exposure_cents]
    if loss_limit_cents is not None:
        bounds.append(_loss_room(profit_cents, loss_limit_cents, open_exposure_cents))
    if max_exposure_cents is not None:
        bounds.append(max_exposure_cents - open_exposure_cents)
    return max(0, min(bounds))


def stop_reason(
    balance_cents: int,
    profit_cents: int,
    loss_limit_cents: int | None,
    open_exposure_cents: int,
    max_exposure_cents: int | None,
    stake_cents: int,
) -> StopReason | None:
    """Por que no se puede hacer una apuesta de `stake_cents`, o None."""
    if stake_cents <= 0 or stake_cents > balance_cents - open_exposure_cents:
        return StopReason.bankroll_exhausted
    if loss_limit_cents is not None and stake_cents > _loss_room(
        profit_cents, loss_limit_cents, open_exposure_cents
    ):
        return StopReason.loss_limit
    if max_exposure_cents is not None and open_exposure_cents + stake_cents > max_exposure_cents:
        return StopReason.max_exposure
    return None


def near_loss_limit(profit_cents: int, loss_limit_cents: int | None) -> bool:
    """La perdida de la etapa llego al 80 % del limite, sin alcanzarlo."""
    if loss_limit_cents is None:
        return False
    return NEAR_LOSS_LIMIT * loss_limit_cents <= -profit_cents < loss_limit_cents


# ---------- Estadisticas ----------


@dataclass(frozen=True)
class BetRecord:
    """Lo que las estadisticas leen de una apuesta registrada."""

    sport: str
    market_key: str
    #: pending | won | lost | void | half_won | half_lost. En la efectividad una media cuenta
    #: como media apuesta, que es la parte que se decidio; el dinero, por lo que dejo.
    status: str
    #: Null: el usuario no indico el monto.
    stake_cents: int | None
    odds: Decimal
    profit_cents: int | None
    settled_at: datetime | None


@dataclass(frozen=True)
class BetTotals:
    bets: int
    #: Con decimales por las medias: una ganada y una media ganada son 1,5.
    won: float
    lost: float
    void: int
    pending: int
    #: La efectividad: ganadas entre ganadas y perdidas, con monto o sin el. None sin ninguna.
    hit_rate: float | None
    #: Cuantas ganadas y perdidas tienen monto: sobre ellas se calcula el ROI.
    staked_bets: int
    #: Lo apostado en ellas (las devueltas no cuentan).
    staked_cents: int
    profit_cents: int
    #: Ganancia neta sobre lo apostado; None si no hay ganadas ni perdidas.
    roi: float | None
    #: Las ganadas que se esperarian por las cuotas (suma de 1/cuota de las ganadas y
    #: perdidas, y la mitad de las medias): las ganadas siempre viajan con su referencia.
    #: Con ese peso las dos cuentas miden lo mismo; contando la media entera, a -0,75
    #: saldrian 57 ganadas por cada 53 esperables sin ningun merito.
    won_expected_by_odds: float


@dataclass(frozen=True)
class MarketTotals(BetTotals):
    sport: str = ""
    market_key: str = ""


@dataclass(frozen=True)
class BalancePoint:
    at: datetime
    balance_cents: int
    #: Que movio el saldo: una apuesta liquidada, una recarga o un retiro.
    kind: Literal["bet", "deposit", "withdrawal"]


@dataclass(frozen=True)
class Summary:
    total: BetTotals
    by_market: tuple[MarketTotals, ...]
    balance_cents: int
    open_exposure_cents: int
    #: Recargas menos retiros.
    movements_cents: int
    evolution: tuple[BalancePoint, ...]


#: La parte de la apuesta que se decidio.
_WEIGHTS = {"won": 1.0, "lost": 1.0, "half_won": 0.5, "half_lost": 0.5}


def _totals(bets: Iterable[BetRecord]) -> BetTotals:
    rows = list(bets)
    decided = [b for b in rows if b.status in _WEIGHTS]
    won = sum(_WEIGHTS[b.status] for b in decided if b.status in ("won", "half_won"))
    lost = sum(_WEIGHTS[b.status] for b in decided if b.status in ("lost", "half_lost"))
    staked = sum(b.stake_cents or 0 for b in decided)
    profit = sum(b.profit_cents or 0 for b in rows if b.status != "pending")
    return BetTotals(
        bets=len(rows),
        won=won,
        lost=lost,
        void=sum(1 for b in rows if b.status == "void"),
        pending=sum(1 for b in rows if b.status == "pending"),
        hit_rate=won / (won + lost) if decided else None,
        staked_bets=sum(1 for b in decided if b.stake_cents is not None),
        staked_cents=staked,
        profit_cents=profit,
        roi=None if staked == 0 else profit / staked,
        won_expected_by_odds=float(sum((Decimal(_WEIGHTS[b.status]) / b.odds for b in decided), Decimal(0))),
    )


def summarize(bets: Sequence[BetRecord], *, initial_cents: int, movements: Sequence[Movement] = ()) -> Summary:
    """Resumen de un conjunto de apuestas (todas reales o todas simuladas: el
    llamador nunca las mezcla) con los movimientos de su etapa, sin los anulados."""
    groups: dict[tuple[str, str], list[BetRecord]] = {}
    for b in bets:
        groups.setdefault((b.sport, b.market_key), []).append(b)
    by_market = tuple(
        MarketTotals(**_totals(rows).__dict__, sport=sport, market_key=key)
        for (sport, key), rows in sorted(groups.items())
    )
    # A igual hora, el movimiento va antes que la apuesta (el orden es estable).
    changes: list[tuple[datetime, int, Literal["bet", "deposit", "withdrawal"]]] = [
        (m.at, m.signed_cents, m.kind.value) for m in movements
    ]
    changes += [
        (b.settled_at, b.profit_cents or 0, "bet")
        for b in bets
        if b.status != "pending" and b.settled_at is not None and b.stake_cents is not None
    ]
    changes.sort(key=lambda c: c[0])
    balance = initial_cents
    evolution: list[BalancePoint] = []
    for at, change, kind in changes:
        balance += change
        evolution.append(BalancePoint(at=at, balance_cents=balance, kind=kind))
    total = _totals(bets)
    movements_cents = sum(m.signed_cents for m in movements)
    return Summary(
        total=total,
        by_market=by_market,
        balance_cents=initial_cents + total.profit_cents + movements_cents,
        open_exposure_cents=sum(b.stake_cents or 0 for b in bets if b.status == "pending"),
        movements_cents=movements_cents,
        evolution=tuple(evolution),
    )
