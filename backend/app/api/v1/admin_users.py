"""Admin: usuarios, acceso manual, contrasena, verificacion y bitacora
(docs/PLATAFORMA_COMPLETA.md §4.2 y §4.6).

Dos reglas:

- Toda accion que cambia el acceso o el estado de una cuenta pide un motivo y
  escribe su fila en `admin_audit_log` en la misma transaccion que el cambio.
- Aqui no se decide quien tiene acceso: se cambian los datos de la cuenta
  (`access_type`, `access_expires_at`, `is_active`) y la decision que se muestra
  es la de `core/access.has_access`.
"""

import secrets
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, status
from sqlalchemy import String, and_, exists, func, or_, select

from app.api.deps import AdminUser, DbSession
from app.api.presenters import admin_payment_responses, subscription_response, user_response
from app.api.v1.billing import EmailSenderDep
from app.api.v1.billing_profile import profile_response
from app.api.v1.legal import client_ip, list_consents
from app.core import audit, billing_emails, billing_profiles, rate_limit, subscriptions
from app.core.config import get_settings
from app.core.email import send_safely
from app.core.security import hash_password
from app.core.user_tokens import TOKEN_TTL, issue_token, revoke_pending
from app.emails import build_email
from app.models import AdminAuditLog, GameSession, Payment, Subscription, User
from app.schemas.admin import (
    AdminUserDetailResponse,
    AdminUserListResponse,
    AuditLogEntry,
    AuditLogListResponse,
    ForcePasswordResetRequest,
    GenericPlaceResponse,
    LiftPauseRequest,
    SubscriptionFilter,
    UpdateUserAccessRequest,
    UpdateUserRoleRequest,
    UpdateUserStatusRequest,
)
from app.schemas.auth import AccessType, MessageResponse, UserResponse, UserRole

router = APIRouter(prefix="/admin", tags=["admin"])

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]

ADMIN_ACCESS_MESSAGE = (
    "Un administrador siempre tiene acceso a la mesa por su rol: el acceso manual no le aplica"
)

# Cuantas filas de bitacora, y cuantos pagos, trae el detalle de una cuenta.
_DETAIL_AUDIT_ROWS = 20
_DETAIL_PAYMENT_ROWS = 20

# Estados en los que la suscripcion tiene un periodo pagado (vigente o no).
_PAID_STATUSES = ("active", "canceled", "past_due")


def _subscription_filter(which: SubscriptionFilter, now: datetime):  # type: ignore[no-untyped-def]
    """La condicion SQL de cada valor del filtro por suscripcion.

    Es un filtro de lista, no una decision de acceso: esa sigue siendo de
    `core/access.has_access`, y es la que se muestra en cada fila.
    """
    own = Subscription.user_id == User.id
    paid = exists().where(
        own,
        Subscription.status.in_(_PAID_STATUSES),
        Subscription.current_period_end.is_not(None),
    )
    in_force = exists().where(
        own,
        Subscription.status.in_(_PAID_STATUSES),
        Subscription.current_period_end > now,
    )
    if which is SubscriptionFilter.in_force:
        return in_force
    if which is SubscriptionFilter.lapsed:
        return paid & ~in_force
    if which is SubscriptionFilter.pending:
        return ~paid & exists().where(own, Subscription.status == "pending")
    return ~exists().where(own)


def _get_or_404(db: DbSession, user_id: UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    return user


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


@router.get("/users", response_model=AdminUserListResponse)
def list_users(
    db: DbSession,
    admin: AdminUser,
    query: Annotated[str | None, Query(max_length=255)] = None,
    access_type: AccessType | None = None,
    role: UserRole | None = None,
    email_verified: bool | None = None,
    is_active: bool | None = None,
    subscription: SubscriptionFilter | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> AdminUserListResponse:
    """Cuentas por pagina, las mas recientes primero. Busca por correo o nombre."""
    filters = []
    text = (query or "").strip()
    if text:
        # Los comodines que escriba el admin se buscan literales.
        pattern = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        filters.append(
            or_(
                User.email.ilike(pattern, escape="\\"),
                User.display_name.ilike(pattern, escape="\\"),
            )
        )
    if access_type is not None:
        filters.append(User.access_type == access_type.value)
    if role is not None:
        filters.append(User.role == role.value)
    if email_verified is not None:
        filters.append(User.email_verified.is_(email_verified))
    if is_active is not None:
        filters.append(User.is_active.is_(is_active))

    now = datetime.now(UTC)
    if subscription is not None:
        filters.append(_subscription_filter(subscription, now))

    total = db.scalar(select(func.count()).select_from(User).where(*filters)) or 0
    users = db.scalars(
        select(User)
        .where(*filters)
        .order_by(User.created_at.desc(), User.id)
        .limit(limit)
        .offset(offset)
    )
    return AdminUserListResponse(
        items=[user_response(db, u, now) for u in users],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/users/{user_id}", response_model=AdminUserDetailResponse)
def get_user(user_id: UUID, db: DbSession, admin: AdminUser) -> AdminUserDetailResponse:
    user = _get_or_404(db, user_id)
    sessions_count = (
        db.scalar(select(func.count()).select_from(GameSession).where(GameSession.user_id == user.id))
        or 0
    )
    # Las acciones sobre la cuenta y sobre su suscripcion y sus pagos (§4.3).
    own_subscriptions = select(func.cast(Subscription.id, String)).where(
        Subscription.user_id == user.id
    )
    own_payments = select(func.cast(Payment.id, String)).where(Payment.user_id == user.id)
    rows = db.scalars(
        select(AdminAuditLog)
        .where(
            or_(
                and_(AdminAuditLog.target_type == "user", AdminAuditLog.target_id == str(user.id)),
                and_(
                    AdminAuditLog.target_type == "subscription",
                    AdminAuditLog.target_id.in_(own_subscriptions),
                ),
                and_(
                    AdminAuditLog.target_type == "payment",
                    AdminAuditLog.target_id.in_(own_payments),
                ),
            )
        )
        .order_by(AdminAuditLog.created_at.desc())
        .limit(_DETAIL_AUDIT_ROWS)
    )
    now = datetime.now(UTC)
    subscription = subscriptions.current_subscription(db, user.id)
    payments = db.scalars(
        select(Payment)
        .where(Payment.user_id == user.id)
        .order_by(Payment.created_at.desc(), Payment.id)
        .limit(_DETAIL_PAYMENT_ROWS)
    )
    profile = billing_profiles.get(db, user.id)
    generic = billing_profiles.generic_place(profile) if profile is not None else None
    return AdminUserDetailResponse(
        user=user_response(db, user, now),
        subscription=(
            subscription_response(db, subscription, now) if subscription is not None else None
        ),
        payments=admin_payment_responses(db, payments),
        consents=list_consents(db, user.id),
        billing_profile=profile_response(profile) if profile is not None else None,
        generic_address=(
            GenericPlaceResponse(
                city=f"{generic.city.city} ({generic.city.state})", address=generic.address
            )
            if generic is not None
            else None
        ),
        sessions_count=sessions_count,
        audit=[AuditLogEntry.model_validate(r) for r in rows],
    )


@router.patch("/users/{user_id}/access", response_model=UserResponse)
def update_user_access(
    user_id: UUID,
    payload: UpdateUserAccessRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> UserResponse:
    """Otorga acceso manual (`invited` con vencimiento opcional, o `full`) o lo
    retira (`none`)."""
    user = _get_or_404(db, user_id)
    # Un administrador entra por su rol (§2.2), no por el acceso manual: el
    # cambio se guardaria sin tener ningun efecto, y eso confunde a quien lo hace.
    if user.role == "admin":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ADMIN_ACCESS_MESSAGE)
    now = datetime.now(UTC)
    expires_at = payload.access_expires_at
    if expires_at is not None:
        if payload.access_type is not AccessType.invited:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="El vencimiento solo aplica al acceso invitado",
            )
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= now:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="El vencimiento debe ser una fecha futura",
            )

    # Un cambio que no cambia nada no se guarda: dejaria en la bitacora una
    # fila que no dice nada.
    if user.access_type == payload.access_type.value and user.access_expires_at == expires_at:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La cuenta ya tiene ese acceso: no hay nada que cambiar",
        )

    before = {
        "access_type": user.access_type,
        "access_expires_at": _iso(user.access_expires_at),
    }
    user.access_type = payload.access_type.value
    user.access_expires_at = expires_at
    audit.record(
        db,
        admin,
        action="user.access.update",
        target_type="user",
        target_id=user.id,
        before=before,
        after={"access_type": user.access_type, "access_expires_at": _iso(expires_at)},
        reason=payload.reason.strip(),
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return user_response(db, user)


@router.patch("/users/{user_id}/status", response_model=UserResponse)
def update_user_status(
    user_id: UUID,
    payload: UpdateUserStatusRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> UserResponse:
    """Suspende o reactiva una cuenta. Suspendida, entra a su cuenta pero no a la mesa."""
    user = _get_or_404(db, user_id)
    # Sin esto un administrador podria dejar la plataforma sin nadie que la opere.
    if user.id == admin.id and not payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="No puedes suspender tu propia cuenta"
        )
    if user.is_active == payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La cuenta ya está activa" if user.is_active else "La cuenta ya está suspendida",
        )
    before = {"is_active": user.is_active}
    user.is_active = payload.is_active
    audit.record(
        db,
        admin,
        action="user.status.update",
        target_type="user",
        target_id=user.id,
        before=before,
        after={"is_active": user.is_active},
        reason=payload.reason.strip(),
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return user_response(db, user)


@router.post("/users/{user_id}/lift-pause", response_model=UserResponse)
def lift_pause(
    user_id: UUID,
    payload: LiftPauseRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> UserResponse:
    """Levanta antes de tiempo la pausa que pidio la cuenta (por ejemplo, si
    la pidio por error y lo escribe a soporte). Pide motivo y queda en la
    bitacora: toca el acceso."""
    user = _get_or_404(db, user_id)
    now = datetime.now(UTC)
    if user.paused_until is None or user.paused_until <= now:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La cuenta no tiene una pausa vigente")
    before = {"paused_until": user.paused_until.isoformat()}
    user.paused_until = None
    audit.record(
        db,
        admin,
        action="user.pause.lift",
        target_type="user",
        target_id=user.id,
        before=before,
        after={"paused_until": None},
        reason=payload.reason.strip(),
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return user_response(db, user)


@router.patch("/users/{user_id}/role", response_model=UserResponse)
def update_user_role(
    user_id: UUID,
    payload: UpdateUserRoleRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> UserResponse:
    """Nombra administrador a una cuenta o le quita el rol.

    Es la unica forma de tener mas de un administrador: el seed solo crea el
    primero. Al quitar el rol, la cuenta vuelve a depender de su acceso manual
    (`access_type`), que no se toca aqui.
    """
    user = _get_or_404(db, user_id)
    # Quien llama es un administrador activo y no puede cambiarse a si mismo:
    # asi, pase lo que pase, siempre queda al menos uno (§4.2).
    if user.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="No puedes cambiar tu propio rol"
        )
    if user.role == payload.role.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La cuenta ya tiene ese rol: no hay nada que cambiar",
        )
    if payload.role is UserRole.admin and not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La cuenta está suspendida: reactívala antes de nombrarla administradora",
        )
    before = {"role": user.role}
    user.role = payload.role.value
    audit.record(
        db,
        admin,
        action="user.role.update",
        target_type="user",
        target_id=user.id,
        before=before,
        after={"role": user.role},
        reason=payload.reason.strip(),
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return user_response(db, user)


@router.post("/users/{user_id}/force-password-reset", response_model=MessageResponse)
def force_password_reset(
    user_id: UUID,
    payload: ForcePasswordResetRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
    background: BackgroundTasks,
    sender: EmailSenderDep,
) -> MessageResponse:
    """Cierra todas las sesiones de la cuenta, deja sin efecto su contrasena y
    le envia el enlace para elegir una nueva (§5.3; decidido el 2026-10-14).

    Sirve cuando la cuenta pudo quedar en manos de otro: por eso la contrasena
    anterior deja de funcionar y no solo las sesiones.
    """
    user = _get_or_404(db, user_id)
    # Cerraria la sesion de quien lo pide; para su propia cuenta esta /cuenta.
    if user.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No puedes forzar el restablecimiento de tu propia contraseña: cámbiala desde Mi cuenta",
        )
    now = datetime.now(UTC)
    before = {"token_version": user.token_version}
    # Un hash de un secreto que nadie conoce: ninguna contrasena coincide con el.
    user.password_hash = hash_password(secrets.token_urlsafe(32))
    user.token_version += 1
    # Un cambio de correo pendiente lo pudo pedir quien tomo la cuenta.
    revoke_pending(db, user, ("change_email",), now=now)
    raw_token = issue_token(db, user, "reset_password", now=now)
    audit.record(
        db,
        admin,
        action="user.password.force_reset",
        target_type="user",
        target_id=user.id,
        before=before,
        after={"token_version": user.token_version},
        reason=payload.reason.strip(),
        ip=client_ip(request),
    )
    db.commit()
    message = build_email(
        "password_reset_forced",
        to=user.email,
        display_name=user.display_name,
        url=billing_emails.frontend_url(f"/restablecer-contrasena?token={raw_token}"),
        minutes=int(TOKEN_TTL["reset_password"].total_seconds() // 60),
        forgot_url=billing_emails.frontend_url("/olvide-contrasena"),
    )
    background.add_task(send_safely, sender, message)
    return MessageResponse(
        message="Listo: sus sesiones se cerraron y le enviamos el enlace para elegir una contraseña nueva"
    )


@router.post("/users/{user_id}/resend-verification", response_model=MessageResponse)
def resend_verification(
    user_id: UUID,
    db: DbSession,
    admin: AdminUser,
    request: Request,
    background: BackgroundTasks,
    sender: EmailSenderDep,
) -> MessageResponse:
    """Le reenvia a la cuenta el correo para confirmar su direccion: el mismo
    correo y el mismo enlace que pide ella desde su cuenta.

    No toca acceso ni dinero: no pide motivo, pero deja su fila en la bitacora
    (decidido el 2026-10-14).
    """
    user = _get_or_404(db, user_id)
    if user.email_verified:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Esta cuenta ya confirmó su correo"
        )
    # Un clic repetido no manda dos correos. Va aparte del limite que tiene la
    # cuenta para reenviarlo ella misma, para no gastarle sus cupos.
    if get_settings().rate_limit_enabled and not rate_limit.hit(
        f"admin-resend-verification:{user.id}", limit=1, window=60
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Ya se envió hace menos de un minuto. Espera un momento.",
        )
    raw_token = issue_token(db, user, "verify_email", now=datetime.now(UTC))
    audit.record(
        db,
        admin,
        action="user.verification.resend",
        target_type="user",
        target_id=user.id,
        after={"email": user.email},
        ip=client_ip(request),
    )
    db.commit()
    message = build_email(
        "verify_email",
        to=user.email,
        display_name=user.display_name,
        url=billing_emails.frontend_url(f"/verificar-correo?token={raw_token}"),
        hours=int(TOKEN_TTL["verify_email"].total_seconds() // 3600),
    )
    background.add_task(send_safely, sender, message)
    return MessageResponse(message=f"Le enviamos el correo de confirmación a {user.email}")


@router.get("/audit-log", response_model=AuditLogListResponse)
def list_audit_log(
    db: DbSession, admin: AdminUser, limit: Limit = 50, offset: Offset = 0
) -> AuditLogListResponse:
    """La bitacora, lo mas reciente primero. Solo lectura: no hay como borrarla."""
    total = db.scalar(select(func.count()).select_from(AdminAuditLog)) or 0
    rows = db.scalars(
        select(AdminAuditLog)
        .order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id)
        .limit(limit)
        .offset(offset)
    )
    return AuditLogListResponse(
        items=[AuditLogEntry.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
