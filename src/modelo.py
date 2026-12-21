"""Proveedores de IA para clasificar una derivación YA ANONIMIZADA.

- `OllamaLocal`: modelo local vía Ollama (por defecto llama3:8b). Gratis y los datos no
  salen del equipo.
- `SinModelo`: no llama a nada (modo «solo regla»).
- `ModeloCaido`: simula un servicio que no responde (para probar CA4).

Cada proveedor guarda en `self.enviados` exactamente lo que se envió, para poder
demostrar que ningún dato personal salió (CA2).
"""
from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from regla import ESPECIALIDADES, URGENCIAS

GUIA = """Guía de urgencia (ejemplo del desafío, no es norma clínica):
- Urgente: signo de riesgo vital o daño grave en horas o días: dolor de pecho opresivo con síntomas, desmayo con palpitaciones, sangrado digestivo (vómitos con sangre, deposiciones negras), pérdida de fuerza con compromiso de esfínteres, fractura expuesta, ideas de suicidio con plan, erupción extensa con fiebre y ampollas en mucosas.
- Preferente: síntomas que limitan la vida diaria o cambian con rapidez, sin riesgo inmediato: dolor persistente que no mejora con tratamiento, lunar que cambia, baja de peso sin causa, dificultad progresiva para tragar, hipertensión sin control.
- Regular: control de una condición estable, tamizaje o certificado, molestias leves o consulta sin síntomas de alarma.
- Un síntoma negado («sin dolor de pecho») NO cuenta como alarma.
- Si el destino es otra especialidad (oftalmología, otorrino, endocrinología, inmunología, medicina interna, etc.) la especialidad es «Otra»."""

SISTEMA = f"""Eres un asistente que propone la especialidad y la urgencia de derivaciones médicas ficticias escritas en español. Una persona revisa siempre tu propuesta.
{GUIA}
Especialidades permitidas: {", ".join(ESPECIALIDADES)}.
Urgencias permitidas: {", ".join(URGENCIAS)}.
Responde SOLO con JSON con estas claves:
- especialidad: una de las permitidas.
- urgencia: una de las permitidas.
- cita: un fragmento LITERAL y breve (3 a 10 palabras) copiado del texto que justifica la urgencia.
- razon: una frase de máximo 15 palabras.
- confianza: número entre 0 y 1 (baja si el texto es ambiguo, incompleto o vacío).
Los marcadores como [TELEFONO] o [NOMBRE] son datos ocultos: no los repitas."""

# Ejemplos inventados (no son de las 40 etiquetadas, para no filtrar la evaluación)
EJEMPLOS = [
    ("Dolor de cadera al caminar hace un año, sin cambios y sin limitación; control anual.",
     {"especialidad": "Traumatología", "urgencia": "Regular", "cita": "sin cambios y sin limitación",
      "razon": "Molestia estable sin alarma.", "confianza": 0.85}),
    ("Diarrea con sangre abundante y mareo al ponerse de pie desde hoy.",
     {"especialidad": "Gastroenterología", "urgencia": "Urgente", "cita": "Diarrea con sangre abundante",
      "razon": "Sangrado digestivo con síntomas.", "confianza": 0.9}),
    ("Mancha en la espalda que creció y sangra al roce en el último mes.",
     {"especialidad": "Dermatología", "urgencia": "Preferente", "cita": "creció y sangra al roce",
      "razon": "Lesión de piel que cambia rápido.", "confianza": 0.8}),
]

ESQUEMA = {
    "type": "object",
    "properties": {
        "especialidad": {"type": "string", "enum": ESPECIALIDADES},
        "urgencia": {"type": "string", "enum": URGENCIAS},
        "cita": {"type": "string"},
        "razon": {"type": "string"},
        "confianza": {"type": "number"},
    },
    "required": ["especialidad", "urgencia", "cita", "razon", "confianza"],
}


class ServicioNoDisponible(Exception):
    pass


@dataclass
class RespuestaModelo:
    especialidad: str
    urgencia: str
    cita: str
    razon: str
    confianza: float


def _validar(d: dict) -> RespuestaModelo:
    if d.get("especialidad") not in ESPECIALIDADES or d.get("urgencia") not in URGENCIAS:
        raise ServicioNoDisponible(f"respuesta fuera de la lista cerrada: {d}")
    conf = float(d.get("confianza", 0.5))
    return RespuestaModelo(d["especialidad"], d["urgencia"], str(d.get("cita", "")), str(d.get("razon", "")),
                           max(0.0, min(1.0, conf)))


class SinModelo:
    nombre = "regla"
    costo_por_derivacion_usd = 0.0

    def __init__(self):
        self.enviados: list[str] = []

    def clasificar(self, motivo: str) -> RespuestaModelo | None:
        return None


class ModeloCaido(SinModelo):
    nombre = "caido"

    def clasificar(self, motivo: str) -> RespuestaModelo | None:
        self.enviados.append(motivo)
        raise ServicioNoDisponible("timeout simulado")


class OllamaLocal:
    nombre = "ollama"
    costo_por_derivacion_usd = 0.0  # se ejecuta en el equipo

    def __init__(self, modelo: str = "llama3:8b", url: str = "http://127.0.0.1:11434",
                 timeout: float = 60, cache: Path | None = None):
        self.modelo, self.url, self.timeout = modelo, url.rstrip("/"), timeout
        self.cache_path = cache
        self.cache: dict = json.loads(cache.read_text(encoding="utf-8")) if cache and cache.exists() else {}
        self.enviados: list[str] = []
        self.tokens_entrada = self.tokens_salida = 0

    def _mensajes(self, motivo: str) -> list[dict]:
        msgs = [{"role": "system", "content": SISTEMA}]
        for texto, resp in EJEMPLOS:
            msgs += [{"role": "user", "content": f"Derivación: {texto}"},
                     {"role": "assistant", "content": json.dumps(resp, ensure_ascii=False)}]
        msgs.append({"role": "user", "content": f"Derivación: {motivo}"})
        return msgs

    def clasificar(self, motivo: str) -> RespuestaModelo | None:
        clave = hashlib.sha256(f"{self.modelo}|{motivo}".encode()).hexdigest()
        if clave in self.cache:
            return _validar(self.cache[clave])
        body = {"model": self.modelo, "stream": False, "format": ESQUEMA,
                "options": {"temperature": 0, "seed": 7}, "messages": self._mensajes(motivo)}
        self.enviados.append(json.dumps(body, ensure_ascii=False))
        try:
            req = urllib.request.Request(f"{self.url}/api/chat", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read())
            d = json.loads(data["message"]["content"])
        except (urllib.error.URLError, TimeoutError, OSError, KeyError, json.JSONDecodeError) as e:
            raise ServicioNoDisponible(str(e)) from e
        self.tokens_entrada += data.get("prompt_eval_count", 0)
        self.tokens_salida += data.get("eval_count", 0)
        resp = _validar(d)
        self.cache[clave] = d
        if self.cache_path:
            self.cache_path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        return resp
