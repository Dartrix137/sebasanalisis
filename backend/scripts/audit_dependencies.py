"""Auditoria de las dependencias del backend: `pip-audit`, con excepciones que vencen.

La corren el CI y la auditoria semanal (.github/workflows). Falla con cualquier
aviso, salvo los de EXCEPCIONES mientras no venzan. Es el par de
`frontend/scripts/npm-audit.mjs`, con la misma regla:

Una excepcion es para un aviso que no tiene correccion publicada y que no
alcanza a la aplicacion en ejecucion. Lleva su motivo y una fecha de revision:
desde esa fecha el aviso vuelve a hacer fallar el CI. Si sale una version
corregida, la excepcion deja de valer ese mismo dia: se actualiza el paquete.

Uso, desde backend/: python scripts/audit_dependencies.py (pide `pip install pip-audit`)
"""

import json
import subprocess
import sys
from datetime import UTC, date, datetime
from typing import Any

#: Avisos exceptuados, por su CVE: el paquete y desde que dia hay que revisarlo.
EXCEPCIONES: dict[str, tuple[str, date]] = {
    # Division por -1 en `ImageMath` con pixeles de una imagen preparada (modo I,
    # por ejemplo un TIFF). No usamos `ImageMath`, y `app/sports_data/images.py`
    # solo abre PNG, JPEG, WEBP y GIF de dos servidores fijos. Al 2026-12-24 no
    # hay version corregida. Decidido por el usuario el 2026-12-24.
    "CVE-2026-137940": ("pillow", date(2027, 1, 15)),
}


def review(report: dict[str, Any], today: date) -> tuple[list[str], list[str]]:
    """Los avisos que hacen fallar y los exceptuados, como lineas de texto."""
    blocking: list[str] = []
    allowed: list[str] = []
    for dep in report["dependencies"]:
        for vuln in dep.get("vulns", []):
            ids = {vuln["id"], *vuln.get("aliases", [])}
            fixes = vuln.get("fix_versions") or []
            line = f"{dep['name']} {dep['version']}: {', '.join(sorted(ids))}"
            line += f" (corregido en {', '.join(fixes)})" if fixes else " (sin version corregida)"
            review_on = next(
                (day for cve, (name, day) in EXCEPCIONES.items() if cve in ids and name == dep["name"]),
                None,
            )
            if review_on is None:
                blocking.append(line)
            elif fixes:
                blocking.append(f"{line}: ya tiene correccion, la excepcion no vale")
            elif today >= review_on:
                blocking.append(f"{line}: la excepcion vencio el {review_on}, hay que revisarla")
            else:
                allowed.append(f"{line}: exceptuado hasta el {review_on}")
    return blocking, allowed


def main() -> int:
    done = subprocess.run(
        [sys.executable, "-m", "pip_audit", "-r", "requirements.txt", "--format", "json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    try:
        report = json.loads(done.stdout)
        blocking, allowed = review(report, datetime.now(UTC).date())
    except (ValueError, KeyError, TypeError):
        print("pip-audit no devolvio un informe:", done.stderr or done.stdout, sep="\n")
        return 1
    for line in allowed:
        print(f"[exceptuado] {line}")
    for line in blocking:
        print(f"[falla] {line}")
    print(f"{len(report['dependencies'])} paquetes revisados, {len(blocking)} avisos que hacen fallar")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
