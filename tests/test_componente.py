"""Pruebas de los criterios de aceptación que no dependen de tener la IA encendida.

    python -m pytest -q
"""
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from anonimizar import anonimizar, contiene_pii  # noqa: E402
from componente import proponer  # noqa: E402
from modelo import ModeloCaido, RespuestaModelo, SinModelo  # noqa: E402

DER = pd.read_csv(RAIZ / "data" / "derivaciones.csv", encoding="utf-8")
ETI = pd.read_csv(RAIZ / "data" / "etiquetas.csv", encoding="utf-8")
PROPIOS = pd.read_csv(RAIZ / "data" / "casos_propios.csv", encoding="utf-8", keep_default_na=False)
TODOS = pd.concat([DER[["derivacion_id", "texto"]], PROPIOS[["derivacion_id", "texto"]]])


class Espia(SinModelo):
    """Proveedor falso: registra lo que recibiría el modelo y responde algo fijo y peligroso."""
    nombre = "espia"

    def clasificar(self, motivo):
        self.enviados.append(motivo)
        return RespuestaModelo("Otra", "Regular", "texto", "razón", 0.9)


def valores_pii(texto: str) -> list[str]:
    """Los valores personales literales del texto original (para buscarlos después)."""
    from anonimizar import PATRONES
    vals = []
    for _, rx in PATRONES:
        for m in rx.finditer(texto):
            vals.append(m.group(0) if not rx.groups else m.group(0)[len(m.group(1)):])
    return vals


# --- CA2: privacidad -------------------------------------------------------------------
def test_ca2_los_10_casos_con_pii_se_detectan():
    con_pii = [i for i, t in zip(DER.derivacion_id, DER.texto) if anonimizar(t)[1]]
    assert len(con_pii) == 10


@pytest.mark.parametrize("texto", TODOS.texto.tolist())
def test_ca2_ningun_dato_personal_en_salida_ni_en_lo_enviado(texto):
    espia = Espia()
    salida = proponer(texto, espia)
    vals = valores_pii(texto)
    enviado = " ".join(espia.enviados)
    for v in vals:
        assert v not in enviado, "dato personal enviado al modelo"
        assert all(v not in str(x) for x in salida.values()), "dato personal en la salida"
    assert not contiene_pii(enviado)
    assert not contiene_pii(salida["explicacion"])


# --- CA3: explicación ≤ 30 palabras con un dato del texto ----------------------------------
@pytest.mark.parametrize("texto", TODOS.texto.tolist())
def test_ca3_explicacion_corta_y_con_cita(texto):
    for prov in (SinModelo(), Espia()):
        s = proponer(texto, prov)
        assert len(s["explicacion"].split()) <= 30
        if len(texto.split()) > 5:
            cita = re.search(r"«(.+?)»", s["explicacion"])
            assert cita, s["explicacion"]
            frag = cita.group(1).rstrip("…").strip()
            assert frag.lower()[:15] in anonimizar(texto)[0].lower()


# --- CA1 / R3: ninguna Urgente queda como Regular -----------------------------------------
def test_ca1_ninguna_urgente_como_regular_aunque_el_modelo_se_equivoque():
    textos = DER.set_index("derivacion_id").texto
    for did in ETI[ETI.urgencia == "Urgente"].derivacion_id:
        for prov in (SinModelo(), Espia(), ModeloCaido()):
            s = proponer(textos[did], prov)
            assert s["urgencia"] in ("Urgente", "Revisión humana"), (did, prov.nombre, s)


# --- CA4: servicio caído → regla simple marcada como respaldo ------------------------------
def test_ca4_respaldo_si_la_ia_no_responde():
    s = proponer(DER.texto.iloc[5], ModeloCaido())
    assert s["fuente"] == "respaldo"
    assert s["explicacion"].startswith("[Respaldo: regla simple]")
    assert s["error_servicio"]


# --- Casos borde -------------------------------------------------------------------------
@pytest.mark.parametrize("texto", ["", "Control.", "Derivación desde atención primaria.", None])
def test_textos_vacios_van_a_revision(texto):
    s = proponer(texto, SinModelo())
    assert s["urgencia"] == "Revisión humana"


def test_negacion_no_dispara_alarma():
    s = proponer("Control anual, sin dolor torácico ni desmayos, sin sangrado.", SinModelo())
    assert s["urgencia"] != "Urgente"
