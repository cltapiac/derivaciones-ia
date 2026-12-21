"""Regla simple de palabras clave (línea base de R5 y respaldo de R6).

Dos variantes:
- `regla_ingenua`: busca palabras de alarma sin mirar negaciones (solo de referencia).
- `regla_simple`: la misma idea, pero ignora los síntomas negados («sin dolor torácico»),
  como pide la guía de urgencia. Es la línea base oficial y el respaldo si la IA falla.

Las listas salen de la guía de urgencia y del vocabulario de las derivaciones; por eso
rinden muy bien en las 40 etiquetadas (ver README: riesgo de sobreajuste).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from limpiar import norm

ESPECIALIDADES = ["Cardiología", "Traumatología", "Dermatología", "Gastroenterología", "Salud mental", "Otra"]
URGENCIAS = ["Urgente", "Preferente", "Regular"]

# --- Especialidad -----------------------------------------------------------------
KW_ESPECIALIDAD = {
    "Cardiología": ["torac", "pecho", "palpitacion", "desmayo", "sincope", "infarto", "hipertension",
                    "presion arterial", "soplo", "electrocardiograma", "ecocardiograma", "arritmia",
                    "extrasistole", "cardi", "actividad fisica"],
    "Traumatología": ["rodilla", "hombro", "tobillo", "codo", "talon", "lumbar", "columna", "fractura",
                      "esguince", "menisco", "tibia", "cadera", "kinesiolog", "plantillas", "torsion",
                      "dolor de espalda", "muneca", "hueso", "articula", "tendin", "posoperatorio de rodilla"],
    "Dermatología": ["lunar", "acne", "verruga", "psoriasis", "dermatitis", "erupcion", "piel", "mancha",
                     "prurito", "picazon", "ampolla", "eczema", "urticaria", "brote"],
    "Gastroenterología": ["abdominal", "abdomen", "vomito", "deposicion", "colon", "reflujo", "tragar",
                          "disfagia", "colonoscop", "diarrea", "estrenimiento", "higado", "gastritis",
                          "hemorroid", "endoscop", "estomago", "acidez"],
    "Salud mental": ["animo", "depresi", "ansiedad", "angustia", "estres", "suicid", "quitarse la vida",
                     "hacerse dano", "insomnio", "panico", "psicolog", "psiquiatr", "autolesi", "sueno"],
    "Otra": ["oftalmolog", "otorrino", "endocrin", "inmunolog", "medicina interna", "ginecolog", "urolog",
             "neurolog", "nefrolog", "bocio", "miopia", "vista", "audicion", "oido", "rinitis", "colesterol",
             "tiroides", "diabetes"],
}
# «derivar a X»: si X es una de las 5 especialidades se usa; si no, es «Otra».
DESTINO = {"cardiolog": "Cardiología", "traumatolog": "Traumatología", "dermatolog": "Dermatología",
           "gastroenterolog": "Gastroenterología", "salud mental": "Salud mental", "psiquiatr": "Salud mental",
           "psicolog": "Salud mental"}
RX_DERIVAR = re.compile(r"derivar a ([a-z ]+)")

# --- Urgencia (según guia_urgencia.md) -----------------------------------------------
ALARMA = ["dolor toracico", "dolor de pecho", "opresivo", "desmayo", "sincope", "perdida de conocimiento",
          "con sangre", "vomitos con sangre", "deposiciones negras", "melena", "sangrado digestivo",
          "perdida de fuerza", "controlar la orina", "esfinter", "incontinencia", "fractura expuesta",
          "quitarse la vida", "suicid", "matarse", "hacerse dano", "plan definido", "ampollas",
          "fiebre alta", "dificultad para respirar", "falta de aire", "convulsion", "deformidad visible"]
PREFERENTE = ["persistente", "progresiv", "cambio de color", "cambio de forma", "cambio de bordes", "cambio",
              "baja de peso", "no baja con", "no responde", "sin mejoria", "limita", "bloqueo", "irradiacion",
              "frecuentes", "nuevo", "crecio", "extensa", "crisis de angustia", "dificultad para trabajar",
              "recurrente", "temor", "lesion de", "sin control", "descompensad", "empeora"]
REGULAR = ["control", "estable", "rutina", "tamizaje", "certificado", "leve", "ocasional", "sin sintomas",
           "mejora", "bien controlada", "evaluar plantillas", "evaluacion de"]

# Negación: «sin X», «ni X», «niega X», «no presenta X» anula X hasta el próximo corte.
RX_NEGACION = re.compile(r"\b(?:sin|ni|niega|no presenta|no refiere|descarta)\b[^;,.:]*?(?=[;,.:]|\by con\b|\bpero\b|\bcon\b|$)")


def quitar_negaciones(t_norm: str) -> str:
    """Borra los tramos negados de un texto ya normalizado."""
    return RX_NEGACION.sub(" ", t_norm)


@dataclass
class Propuesta:
    especialidad: str
    urgencia: str
    confianza: float
    evidencia: str = ""                    # frase o palabra del texto que justifica la urgencia
    alarma: list[str] = field(default_factory=list)  # palabras de alarma NO negadas
    conf_especialidad: float = 0.0         # 0.9 «derivar a», 0.85 ganador claro, 0.5 empate, 0.3 sin pistas
    sin_pistas: bool = False               # ninguna palabra de urgencia reconocida
    fuente: str = "regla"


def _primera(t: str, claves: list[str]) -> str | None:
    hits = [(t.find(k), k) for k in claves if k in t]
    return min(hits)[1] if hits else None


def _especialidad(t: str) -> tuple[str, float]:
    m = RX_DERIVAR.search(t)
    if m:
        destino = m.group(1)
        for k, esp in DESTINO.items():
            if destino.startswith(k):
                return esp, 0.9
        return "Otra", 0.9
    puntajes = {esp: sum(t.count(k) for k in kws) for esp, kws in KW_ESPECIALIDAD.items()}
    mejor = max(puntajes, key=puntajes.get)
    orden = sorted(puntajes.values(), reverse=True)
    if orden[0] == 0:
        return "Otra", 0.3
    return mejor, 0.85 if orden[0] > orden[1] else 0.5


def _fragmento(texto_original: str, clave: str, n_palabras: int = 10) -> str:
    """Devuelve el tramo del texto original (con tildes) que contiene la clave normalizada."""
    for s in re.split(r"[;.]", texto_original):
        if clave in norm(s):
            palabras = s.strip().split()
            return " ".join(palabras[:n_palabras])
    return ""


def regla_simple(motivo: str, manejar_negacion: bool = True) -> Propuesta:
    t = norm(motivo)
    if len(t.split()) < 3:
        return Propuesta("Otra", "Regular", 0.1, evidencia=motivo.strip(), sin_pistas=True)
    especialidad, conf_esp = _especialidad(t)
    t_afirmado = quitar_negaciones(t) if manejar_negacion else t

    alarma = [k for k in ALARMA if k in t_afirmado]
    if alarma:
        clave = _primera(t_afirmado, alarma)
        return Propuesta(especialidad, "Urgente", min(conf_esp, 0.9), _fragmento(motivo, clave) or clave, alarma,
                         conf_esp)

    # «baja de peso» o «empeora» solo cuentan si no están negados
    pref = _primera(t_afirmado, PREFERENTE) or _primera(t, ["no baja con", "no responde", "sin mejoria"])
    if pref:
        return Propuesta(especialidad, "Preferente", min(conf_esp, 0.8), _fragmento(motivo, pref) or pref,
                         conf_especialidad=conf_esp)

    reg = _primera(t, REGULAR)
    if reg:
        return Propuesta(especialidad, "Regular", min(conf_esp, 0.8), _fragmento(motivo, reg) or reg,
                         conf_especialidad=conf_esp)
    # Sin pistas: Regular por defecto, pero con confianza baja (la capa de seguridad lo enviará a revisión)
    return Propuesta(especialidad, "Regular", 0.3, " ".join(motivo.split()[:10]),
                     conf_especialidad=conf_esp, sin_pistas=True)


def regla_ingenua(motivo: str) -> Propuesta:
    return regla_simple(motivo, manejar_negacion=False)
