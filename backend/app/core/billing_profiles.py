"""Guardar y leer los datos de facturacion de una cuenta
(docs/PLATAFORMA_COMPLETA.md §3.17, "Paso 5.4", punto 8).

Las reglas son de `billing/billing_profile.py` (puro). Aqui solo se guardan.

Desde el 2026-12-18 la fila nace al registrarse, con la identidad (nombres,
documento y pais), y se completa al pagar con la direccion y la ciudad. Solo una
fila completa sirve para facturar: quien factura usa `get_complete`.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.billing.billing_profile import BillingProfileData, IdentityData
from app.models import BillingProfile


def get(db: Session, user_id: UUID) -> BillingProfile | None:
    return db.scalar(select(BillingProfile).where(BillingProfile.user_id == user_id))


def is_complete(profile: BillingProfile | None) -> bool:
    """Si la fila tiene todo lo que pide la factura: tambien direccion y ciudad."""
    return (
        profile is not None
        and profile.address is not None
        and profile.state_code is not None
        and profile.city_code is not None
    )


def get_complete(db: Session, user_id: UUID) -> BillingProfile | None:
    """Los datos de la cuenta si sirven para facturar; si no, None."""
    profile = get(db, user_id)
    return profile if is_complete(profile) else None


def has_identity(db: Session, user_id: UUID) -> bool:
    """Si la cuenta ya dio sus nombres, su documento y su pais."""
    return db.scalar(select(BillingProfile.id).where(BillingProfile.user_id == user_id)) is not None


def save_identity(db: Session, user_id: UUID, data: IdentityData) -> BillingProfile:
    """Crea o cambia la identidad de la cuenta sin tocar la direccion. NO hace
    commit. Si cambia el pais, la ciudad y la direccion ya no le corresponden y
    se borran: se vuelven a pedir al pagar."""
    profile = get(db, user_id)
    if profile is None:
        profile = BillingProfile(user_id=user_id)
        db.add(profile)
    elif profile.country_code != data.country_code:
        profile.state_code = None
        profile.city_code = None
        profile.address = None
    profile.first_names = data.first_names
    profile.last_names = data.last_names
    profile.id_type = data.id_type
    profile.id_number = data.id_number
    profile.country_code = data.country_code
    db.flush()
    return profile


def save(db: Session, user_id: UUID, data: BillingProfileData) -> BillingProfile:
    """Crea o reemplaza los datos de la cuenta. NO hace commit."""
    profile = get(db, user_id)
    if profile is None:
        profile = BillingProfile(user_id=user_id)
        db.add(profile)
    profile.first_names = data.first_names
    profile.last_names = data.last_names
    profile.id_type = data.id_type
    profile.id_number = data.id_number
    profile.country_code = data.country_code
    profile.state_code = data.state_code
    profile.city_code = data.city_code
    profile.address = data.address
    db.flush()
    return profile
