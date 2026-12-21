"""Capa de seguridad (R3, CA1) y explicación verificable (CA3).

Principio: el error más grave es Urgente → Regular. Ante la duda, «Revisión humana».
Invariante: NUNCA se emite Regular ni Preferente si la regla vio una alarma no negada.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from limpiar import norm
from modelo import RespuestaModelo
from regla import Propuesta

REVISION = "Revisión humana"
NIVEL = {"Regular": 0, "Preferente": 1, "Urgente": 2}
UMBRAL_CONFIANZA = 0.5
MAX_PALABRAS = 30


@dataclass
class Decision:
    especialidad: str
    urgencia: str
    confianza: float
    cita: str
    motivo_revision: str
    fuente: str  # modelo+regla | regla | respaldo
    razon: str = ""  # razón breve del modelo (se agrega a la explicación si cabe)


def combinar(regla: Propuesta, modelo: RespuestaModelo | None, motivo: str, respaldo: bool) -> Decision:
    fuente = "respaldo" if respaldo else ("modelo+regla" if modelo else "regla")

    if len(norm(motivo).split()) < 3:
        return Decision("Otra", REVISION, 0.1, motivo.strip(), "texto vacío o demasiado corto", fuente)

    if modelo is None:  # solo regla (o respaldo porque la IA no respondió)
        if regla.confianza < UMBRAL_CONFIANZA and regla.urgencia != "Urgente":
            return Decision(regla.especialidad, REVISION, regla.confianza, regla.evidencia,
                            "regla sin pistas claras", fuente)
        return Decision(regla.especialidad, regla.urgencia, regla.confianza, regla.evidencia, "", fuente)

    # Especialidad: si la regla tiene evidencia clara («derivar a X» o ganador claro) manda la regla;
    # si no (paráfrasis, vocabulario nuevo), manda el modelo.
    esp = regla.especialidad if regla.conf_especialidad >= 0.85 else modelo.especialidad
    conf = modelo.confianza if modelo.especialidad == regla.especialidad else min(modelo.confianza, 0.6)
    cita = modelo.cita if cita_valida(modelo.cita, motivo) else regla.evidencia

    # 1) Alarma no negada: el modelo debe coincidir en Urgente; si no, revisión humana.
    if regla.alarma and modelo.urgencia != "Urgente":
        return Decision(esp, REVISION, conf, regla.evidencia,
                        f"regla ve alarma ({regla.alarma[0]}), modelo propone {modelo.urgencia}", fuente)
    # 2) El modelo ve urgencia que la regla no encuentra: duda razonable → revisión humana.
    if modelo.urgencia == "Urgente" and not regla.alarma:
        return Decision(esp, REVISION, conf, cita,
                        "el modelo propone Urgente sin palabra de alarma reconocida", fuente)
    # 3) Confianza baja del modelo.
    if modelo.confianza < UMBRAL_CONFIANZA:
        return Decision(esp, REVISION, conf, cita, f"confianza baja del modelo ({modelo.confianza:.2f})", fuente)
    # 4) Texto sin ninguna pista de urgencia y modelo no muy seguro: no se adivina.
    if regla.sin_pistas and modelo.confianza < 0.8:
        return Decision(esp, REVISION, conf, cita, "texto sin pistas claras y modelo poco seguro", fuente)
    # 5) Acuerdo o diferencia Preferente/Regular: se toma la más conservadora.
    urg = max(modelo.urgencia, regla.urgencia, key=NIVEL.get)
    if modelo.urgencia != regla.urgencia:
        conf = min(conf, 0.6)
        if urg == regla.urgencia:
            cita = regla.evidencia
    return Decision(esp, urg, round(conf, 2), cita, "", fuente, razon=modelo.razon)


def cita_valida(cita: str, motivo: str) -> bool:
    c = norm(cita).strip(" .,;«»\"'")
    return len(c.split()) >= 2 and c in norm(motivo)


def explicacion(d: Decision, motivo: str) -> str:
    """≤ 30 palabras y siempre con un fragmento literal del texto entre comillas."""
    cita = d.cita if cita_valida(d.cita, motivo) else " ".join(motivo.split()[:8])
    cita = " ".join(cita.strip(" .,;").split()[:12])
    if d.urgencia == REVISION:
        texto = f"Revisión humana: {d.motivo_revision}. Texto: «{cita}»."
    else:
        texto = f"{d.urgencia} para {d.especialidad}: «{cita}»."
        razon = " ".join(d.razon.replace("«", "").replace("»", "").split())
        if razon and len((texto + " " + razon).split()) <= MAX_PALABRAS:
            texto += " " + razon.rstrip(".") + "."
    palabras = texto.split()
    if len(palabras) > MAX_PALABRAS:
        texto = " ".join(palabras[:MAX_PALABRAS - 1]) + "…»"
    return re.sub(r"\s+", " ", texto)
