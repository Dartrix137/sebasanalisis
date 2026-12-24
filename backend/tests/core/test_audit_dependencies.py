"""La excepcion de un aviso vale solo para ese aviso, sin correccion y hasta su fecha."""

from datetime import date

from scripts.audit_dependencies import review

ANTES = date(2027, 1, 14)


def _informe(aviso: str = "CVE-2026-137940", fix: tuple[str, ...] = (), paquete: str = "pillow") -> dict:
    vuln = {"id": "GHSA-rr9w-vmjp-9cg9", "aliases": [aviso], "fix_versions": list(fix)}
    return {
        "dependencies": [
            {"name": "fastapi", "version": "1", "vulns": []},
            {"name": paquete, "version": "13.0.0", "vulns": [vuln]},
        ]
    }


def test_el_aviso_exceptuado_no_hace_fallar_hasta_su_fecha() -> None:
    falla, exceptuado = review(_informe(), ANTES)
    assert falla == [] and len(exceptuado) == 1


def test_desde_la_fecha_de_revision_vuelve_a_fallar() -> None:
    falla, _ = review(_informe(), date(2027, 1, 15))
    assert len(falla) == 1 and "vencio" in falla[0]


def test_con_una_version_corregida_la_excepcion_no_vale() -> None:
    falla, _ = review(_informe(fix=("13.0.1",)), ANTES)
    assert len(falla) == 1 and "13.0.1" in falla[0]


def test_otro_aviso_u_otro_paquete_hacen_fallar() -> None:
    assert len(review(_informe(aviso="CVE-2026-1"), ANTES)[0]) == 1
    assert len(review(_informe(paquete="numpy"), ANTES)[0]) == 1
