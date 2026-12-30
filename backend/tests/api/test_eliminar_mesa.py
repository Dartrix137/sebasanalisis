""""Eliminar mesa" (revision final del cliente): la quita de la lista de su juego sin
borrar nada. Sus giros, sus apuestas y su recomendacion siguen, y la mesa queda en el
historial de la cuenta."""

import uuid

from fastapi.testclient import TestClient

from tests.api.conftest import auth
from tests.api.test_spins import _crear_sesion, variant_id  # noqa: F401


def _listadas(client: TestClient, token: str, **params: object) -> list[str]:
    r = client.get("/sessions", params=params, headers=auth(token))  # type: ignore[arg-type]
    assert r.status_code == 200, r.text
    return [s["id"] for s in r.json()]


def test_eliminar_una_mesa_abierta_la_cierra_y_la_quita_de_la_lista(
    client: TestClient,
    user_token: str,
    variant_id: str,  # noqa: F811
) -> None:
    mesa = _crear_sesion(client, user_token, variant_id).json()["id"]
    otra = _crear_sesion(client, user_token, variant_id).json()["id"]
    client.post(
        f"/sessions/{mesa}/spins/bulk",
        json={"values": ["1", "2", "3"] * 4, "order": "most_recent_last"},
        headers=auth(user_token),
    )
    apuesta = client.post(
        f"/sessions/{mesa}/bets",
        json={"category": "color", "option_label": "red", "amount": 1000},
        headers=auth(user_token),
    )
    assert apuesta.status_code == 201

    assert client.post(f"/sessions/{mesa}/hide", headers=auth(user_token)).status_code == 204

    assert _listadas(client, user_token) == [otra]
    assert _listadas(client, user_token, status="closed") == []
    assert _listadas(client, user_token, status="closed", include_hidden=True) == [mesa]
    # Cerrada como con "Cerrar mesa": la apuesta sin resolver queda cancelada.
    detalle = client.get(f"/sessions/{mesa}", headers=auth(user_token)).json()
    assert detalle["status"] == "closed"
    assert detalle["closed_at"] is not None
    apuestas = client.get(f"/sessions/{mesa}/bets", headers=auth(user_token)).json()
    assert [a["status"] for a in apuestas] == ["cancelled"]
    assert len(client.get(f"/sessions/{mesa}/spins", headers=auth(user_token)).json()) == 12


def test_eliminar_una_mesa_cerrada_no_cambia_cuando_se_cerro_y_repetirlo_no_falla(
    client: TestClient,
    user_token: str,
    variant_id: str,  # noqa: F811
) -> None:
    mesa = _crear_sesion(client, user_token, variant_id).json()["id"]
    cierre = client.post(f"/sessions/{mesa}/close", headers=auth(user_token)).json()["closed_at"]
    for _ in range(2):
        assert client.post(f"/sessions/{mesa}/hide", headers=auth(user_token)).status_code == 204
    assert client.get(f"/sessions/{mesa}", headers=auth(user_token)).json()["closed_at"] == cierre
    assert _listadas(client, user_token) == []


def test_eliminar_una_mesa_que_no_existe_es_404(client: TestClient, user_token: str) -> None:
    assert client.post(f"/sessions/{uuid.uuid4()}/hide", headers=auth(user_token)).status_code == 404
