"""Componente de propuesta de especialidad y urgencia para derivaciones.

Uso:
    python src/componente.py --entrada data/derivaciones.csv --salida resultados/salida.csv
    python src/componente.py --proveedor regla      # sin IA
    python src/componente.py --proveedor caido      # simula IA caída (CA4)

El componente PROPONE; la decisión final siempre la toma una persona (R7).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))

from anonimizar import anonimizar, contiene_pii  # noqa: E402
from limpiar import motivo_clinico  # noqa: E402
from modelo import ModeloCaido, OllamaLocal, ServicioNoDisponible, SinModelo  # noqa: E402
from regla import regla_simple  # noqa: E402
from seguridad import combinar, explicacion  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


def crear_proveedor(nombre: str, modelo: str = "llama3:8b"):
    if nombre == "ollama":
        return OllamaLocal(modelo=modelo, cache=RAIZ / "resultados" / f"cache_{modelo.replace(':', '_')}.json")
    if nombre == "caido":
        return ModeloCaido()
    return SinModelo()


def proponer(texto: str, proveedor) -> dict:
    """Propuesta para una derivación. Todo lo que sigue a `anonimizar` ve solo el texto anonimizado."""
    texto_anon, tipos_pii = anonimizar(texto)
    motivo = motivo_clinico(texto_anon)  # vacío si el texto solo traía relleno
    regla = regla_simple(motivo)

    respaldo, error, modelo = False, "", None
    try:
        if len(motivo.split()) >= 3:  # no se gasta una llamada en textos vacíos
            modelo = proveedor.clasificar(motivo)
    except ServicioNoDisponible as e:
        modelo, respaldo, error = None, True, str(e)[:80]

    d = combinar(regla, modelo, motivo, respaldo)
    expl = explicacion(d, motivo)
    if respaldo:
        expl = " ".join(("[Respaldo: regla simple] " + expl).split()[:30])
    # Verificación final de privacidad: si algo se coló, se anonimiza de nuevo.
    if contiene_pii(expl):
        expl = anonimizar(expl)[0]

    return {
        "especialidad": d.especialidad,
        "urgencia": d.urgencia,
        "explicacion": expl,
        "confianza": round(d.confianza, 2),
        "fuente": d.fuente,
        "motivo_revision": d.motivo_revision,
        "regla_especialidad": regla.especialidad,
        "regla_urgencia": regla.urgencia,
        "modelo_especialidad": modelo.especialidad if modelo else "",
        "modelo_urgencia": modelo.urgencia if modelo else "",
        "pii_ocultos": ",".join(tipos_pii),
        "error_servicio": error,
    }


def procesar(df: pd.DataFrame, proveedor, verbose: bool = True) -> pd.DataFrame:
    filas = []
    t0 = time.time()
    for i, r in enumerate(df.itertuples(), 1):
        filas.append({"derivacion_id": r.derivacion_id, **proponer(r.texto, proveedor)})
        if verbose and i % 20 == 0:
            print(f"  {i}/{len(df)} ({time.time() - t0:.0f} s)", flush=True)
    return pd.DataFrame(filas)


COLUMNAS_OFICIALES = ["derivacion_id", "especialidad", "urgencia", "explicacion", "confianza"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entrada", default=str(RAIZ / "data" / "derivaciones.csv"))
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "salida.csv"))
    ap.add_argument("--proveedor", choices=["ollama", "regla", "caido"], default="ollama")
    ap.add_argument("--modelo", default="llama3:8b")
    a = ap.parse_args()

    df = pd.read_csv(a.entrada, encoding="utf-8", keep_default_na=False)
    prov = crear_proveedor(a.proveedor, a.modelo)
    res = procesar(df, prov)
    salida = Path(a.salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    res[COLUMNAS_OFICIALES].to_csv(salida, index=False, encoding="utf-8")
    res.to_csv(salida.with_name(salida.stem + "_detalle.csv"), index=False, encoding="utf-8")
    print(f"Listo: {len(res)} propuestas → {salida}")
    print(res.urgencia.value_counts().to_string())
    print("Respaldo usado:", int((res.fuente == "respaldo").sum()))


if __name__ == "__main__":
    main()
