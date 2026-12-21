"""Aísla el motivo clínico quitando las frases administrativas de relleno.

El análisis descriptivo mostró que cada texto trae 1 frase clínica y entre 3 y 7
frases de relleno que se repiten en todo el corpus. Solo se quitan frases
CONOCIDAS: cualquier frase nueva se conserva, así un texto distinto no pierde información.
"""
from __future__ import annotations

import re
import unicodedata

RELLENO = [
    "Derivación desde atención primaria.",
    "Se entregaron indicaciones generales y se explicó el motivo de la derivación.",
    "Derivación emitida por el equipo de atención primaria tras la evaluación en consulta.",
    "Toma sus medicamentos habituales según indicación y asiste a sus controles.",
    "Vive con su familia y trabaja en jornada completa.",
    "No tiene alergias conocidas a medicamentos.",
    "Paciente en control en el centro de salud familiar desde hace varios años.",
    "Se adjuntan los exámenes de laboratorio recientes, sin otros hallazgos relevantes para esta consulta.",
    "Cuenta con red de apoyo familiar y puede asistir a una cita en horario de tarde.",
    "Se registran peso y talla en la ficha del centro.",
    "La persona prefiere ser contactada por el centro para coordinar la hora.",
    "Se conversó con la persona y acepta la derivación.",
    "Se solicita evaluación por el especialista según los criterios de la red.",
]


def norm(t: str) -> str:
    """Minúsculas, sin tildes y con espacios simples: para comparar y buscar palabras clave."""
    t = unicodedata.normalize("NFD", (t or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t).strip()


_RELLENO_N = {norm(s) for s in RELLENO}
_MARCADOR = re.compile(r"\[(?:CORREO|RUT|TELEFONO|NOMBRE)\]")


def frases(texto: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", texto or "") if s.strip()]


def motivo_clinico(texto_anon: str) -> str:
    """Quita relleno conocido y frases que solo traen datos de contacto ya ocultados."""
    utiles = []
    for s in frases(texto_anon):
        if norm(s) in _RELLENO_N:
            continue
        # «Contacto del paciente: [TELEFONO].» o «RUT [RUT].»: frases cortas solo de contacto
        if _MARCADOR.search(s) and len(_MARCADOR.sub("", s).split()) <= 4:
            continue
        utiles.append(s)
    return " ".join(utiles)
