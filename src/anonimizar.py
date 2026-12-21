"""Ocultamiento de datos personales (R4, CA2).

Se aplica ANTES de cualquier otro paso: la regla, el modelo y la explicación solo
ven el texto anonimizado. Los patrones se basan en el FORMATO del dato, no en su
validez (los RUT del paquete tienen dígito verificador inválido a propósito).
"""
from __future__ import annotations

import re

MAY = "A-ZÁÉÍÓÚÑÜ"
MIN = "a-záéíóúñü"
_NOMBRE = rf"[{MAY}][{MIN}]+(?:[ -][{MAY}][{MIN}]+){{1,3}}"

# El orden importa: correo y RUT antes que teléfono para no partirlos.
PATRONES: list[tuple[str, re.Pattern]] = [
    ("CORREO", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("RUT", re.compile(r"\b\d{1,2}(?:\.?\d{3}){2}\s?-\s?[\dkK]\b")),
    # Celulares y fijos chilenos: +56 9 1234 5678, 9 1234 5678, +56 2 2345 6789, 912345678
    ("TELEFONO", re.compile(r"(?:\+?\s?56[\s.-]*)?\(?\d{1,2}\)?[\s.-]*\d{3,4}[\s.-]*\d{4}\b")),
    # Nombres propios tras un disparador típico («Paciente Ana Pérez», «Sra. María José Soto»)
    # El grupo 1 es el disparador (se conserva); solo se reemplaza el nombre.
    ("NOMBRE", re.compile(
        rf"(\b(?:Paciente|paciente|Sr\.|Sra\.|Srta\.|Don|Doña|don|doña|Nombre:|nombre:|llamada|llamado)\s){_NOMBRE}")),
]


def anonimizar(texto: str) -> tuple[str, list[str]]:
    """Devuelve (texto con marcadores, tipos de dato encontrados). Nunca devuelve los valores."""
    if not isinstance(texto, str):
        return "", []
    tipos: list[str] = []
    for tipo, rx in PATRONES:
        repl = (lambda m, t=tipo: f"{m.group(1)}[{t}]") if rx.groups else f"[{tipo}]"
        texto, n = rx.subn(repl, texto)
        tipos += [tipo] * n
    return texto, tipos


def contiene_pii(texto: str) -> bool:
    """True si queda algún dato con formato personal (se usa como verificación final)."""
    return any(rx.search(texto or "") for _, rx in PATRONES)
