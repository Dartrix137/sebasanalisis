"""
Schemas: Auth & Users
"""
from datetime import datetime
from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, ConfigDict, EmailStr, Field
from pydantic_core import PydanticCustomError

from app.core.password_policy import PasswordPolicyError, validate_password
from app.schemas.base import ApiModel
from app.schemas.bets import BetResponse
from app.schemas.billing import PaymentResponse, SubscriptionResponse
from app.schemas.billing_profile import BillingProfileResponse
from app.schemas.legal import ConsentResponse
from app.schemas.sessions import SessionResponse
from app.schemas.spins import SpinResponse
from app.schemas.sports import SportsExport


class AccessType(str, Enum):
    none = "none"
    invited = "invited"
    full = "full"


class AccessReason(str, Enum):
    """Por que una cuenta tiene o no acceso a la mesa (`core/access.has_access`)."""

    admin = "admin"
    full = "full"
    invited = "invited"
    subscription = "subscription"
    suspended = "suspended"
    # La propia cuenta pidio una pausa: `until` dice hasta cuando.
    paused = "paused"
    consent_required = "consent_required"
    expired = "expired"
    no_access = "no_access"
    # Solo cuando se pregunta por un juego: la suscripcion da acceso, pero su
    # plan no incluye ese juego (§7.4).
    game_not_in_plan = "game_not_in_plan"


class UserRole(str, Enum):
    user = "user"
    admin = "admin"


def _check_password_policy(value: str) -> str:
    try:
        validate_password(value)
    except PasswordPolicyError as exc:
        # Error propio para que el mensaje llegue al usuario tal cual, sin el
        # prefijo "Value error" que Pydantic le pone a un ValueError.
        raise PydanticCustomError("password_policy", str(exc)) from exc  # type: ignore[arg-type]
    return value


# Toda contrasena NUEVA pasa por la politica (§5.3 de la Fase 4). La de login no:
# una cuenta anterior a la politica tiene que poder seguir entrando.
NewPassword = Annotated[str, AfterValidator(_check_password_policy)]


# ---------- Requests ----------

# El token del widget contra bots (core/bot_check.py). Opcional en el esquema:
# con la verificacion apagada no viaja, y con ella encendida lo exige el
# endpoint con un mensaje claro.
BotCheckToken = Field(default=None, max_length=2048)


class RegisterRequest(ApiModel):
    email: EmailStr
    password: NewPassword
    display_name: str | None = Field(default=None, max_length=100)
    # Consentimientos del registro (§6.3 de la Fase 4). Los ids son los de las
    # versiones que el formulario mostro (`GET /legal/required`): la aceptacion
    # queda atada al texto exacto que la persona tuvo delante. Tienen valor por
    # defecto para que, si faltan, responda el endpoint con un mensaje claro.
    accepted_document_ids: list[UUID] = Field(default_factory=list, max_length=20)
    # Quien es (requerimientos del cliente, punto 1; 2026-12-18): obligatorios,
    # los valida `billing/billing_profile.validate_identity` y van a
    # `billing_profiles`. Datos personales: el monitoreo descarta los cuerpos
    # de `/auth`. Valor por defecto vacio para que el error sea el del campo.
    first_names: str = Field(default="", max_length=200)
    last_names: str = Field(default="", max_length=200)
    country_code: str = Field(default="", max_length=8)
    id_type: str = Field(default="", max_length=4)
    id_number: str = Field(default="", max_length=60)
    adult_confirmed: bool = False
    loss_risk_acknowledged: bool = False
    bot_check_token: str | None = BotCheckToken


class LoginRequest(ApiModel):
    email: EmailStr
    password: str
    bot_check_token: str | None = BotCheckToken


class RefreshRequest(ApiModel):
    refresh_token: str


class TokenRequest(ApiModel):
    """El token de un solo uso que llego en el enlace del correo."""
    token: str = Field(min_length=1, max_length=200)


class ForgotPasswordRequest(ApiModel):
    email: EmailStr
    bot_check_token: str | None = BotCheckToken


class ResetPasswordRequest(ApiModel):
    token: str = Field(min_length=1, max_length=200)
    new_password: NewPassword


class ChangePasswordRequest(ApiModel):
    current_password: str
    new_password: NewPassword


class PauseRequest(ApiModel):
    """POST /auth/me/pause: cuantos dias sin entrar a ningun juego."""
    days: Literal[1, 7, 30, 90]


class UpdateProfileRequest(ApiModel):
    display_name: str | None = Field(max_length=100)


class ChangeEmailRequest(ApiModel):
    new_email: EmailStr
    # Se pide la contrasena: quien encuentra una sesion abierta no puede
    # llevarse la cuenta cambiandole el correo.
    password: str


class DeleteAccountRequest(ApiModel):
    # Eliminar la cuenta no se puede deshacer: se confirma con la contrasena.
    password: str


# ---------- Responses ----------

class AccessInfo(ApiModel):
    """La decision de acceso, para que el cliente sepa que pantalla mostrar.

    Es informativa: el servidor vuelve a decidir en cada llamada a un endpoint
    de juego (§2.1 de la Fase 4).
    """
    granted: bool
    reason: AccessReason
    # Hasta cuando vale, si vence; o cuando vencio, si `reason` es `expired`.
    until: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class UserAccount(ApiModel):
    """Los campos de la cuenta que salen tal cual de la tabla `users`."""
    id: UUID
    email: EmailStr
    display_name: str | None = None
    email_verified: bool
    access_type: AccessType
    access_expires_at: datetime | None = None
    is_active: bool
    role: UserRole
    created_at: datetime
    adult_confirmed_at: datetime | None = None
    loss_risk_acknowledged_at: datetime | None = None
    # Null hasta que lee la pantalla de bienvenida de la mesa (§6.3).
    onboarding_completed_at: datetime | None = None
    # Null hasta que cierra la ventana de las guias del inicio.
    guides_seen_at: datetime | None = None
    # La pausa que pidio la cuenta; null sin pausa. Puede estar en el pasado
    # (ya termino): la decision la da `access`.
    paused_until: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class UserResponse(UserAccount):
    """La cuenta mas su decision de acceso. Se arma con
    `api/presenters.user_response`, no con `model_validate`: `access` no es una
    columna, lo calcula `has_access`."""
    access: AccessInfo
    # False para el unico administrador activo: `DELETE /auth/me` lo rechazaria
    # (`core/accounts.is_last_active_admin`). La pantalla lo usa para no
    # ofrecer algo que el servidor no va a hacer.
    can_delete_account: bool


class TokenResponse(ApiModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse


class MessageResponse(ApiModel):
    """Respuesta de las acciones que no devuelven un recurso."""
    message: str


class BotCheckConfigResponse(ApiModel):
    """La llave publica del widget contra bots, o null si esta apagado."""
    site_key: str | None


class ExportSession(ApiModel):
    """Una mesa con todo lo que el usuario registro en ella."""
    session: SessionResponse
    spins: list[SpinResponse]
    bets: list[BetResponse]


class ExportResponse(ApiModel):
    """GET /auth/me/export: los datos de la cuenta (§6.4 de la Fase 4)."""
    exported_at: datetime
    account: UserResponse
    sessions: list[ExportSession]
    consents: list[ConsentResponse]
    # La suscripcion de la cuenta, o null si nunca pago una.
    subscription: SubscriptionResponse | None = None
    # Todos sus pagos, tambien los que no se completaron.
    payments: list[PaymentResponse]
    # Los datos de facturacion, o null si nunca los dio.
    billing_profile: BillingProfileResponse | None = None
    # Deportes: el capital, las apuestas y lo que pidio evaluar.
    sports: SportsExport


