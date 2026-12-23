# Derivaciones: clasificar y priorizar con IA (Problema 6)

Componente que lee derivaciones de atención primaria (ficticias) y **propone** especialidad, urgencia, una explicación de 30 palabras o menos y una confianza. Ante la duda deriva a **Revisión humana**. La decisión final siempre la toma una persona (R7).

- Funciona **sin servicios pagados**: usa un modelo local (`llama3:8b` vía [Ollama](https://ollama.com)) y, si no está disponible, una regla de palabras clave.
- **Ningún dato personal** sale del equipo ni aparece en la salida (CA2).
- **Ninguna Urgente queda como Regular** en ningún conjunto evaluado (CA1).

## Cómo ejecutarlo

```bash
pip install -r requirements.txt

# Propuestas para las 120 derivaciones → resultados/salida.csv (formato de formato_salida.md)
python src/componente.py                        # modelo local + regla + capa de seguridad
python src/componente.py --proveedor regla      # sin IA (solo regla simple)
python src/componente.py --proveedor caido      # simula la IA caída: devuelve el respaldo (CA4)

python -m pytest -q                             # 288 pruebas de CA1–CA4 y casos borde
jupyter notebook notebooks/                     # 01 análisis descriptivo · 02 evaluación
```

Para usar el modelo local: instalar Ollama y ejecutar `ollama pull llama3:8b`. Las respuestas del modelo quedan en caché (`resultados/cache_llama3_8b.json`), así que la evaluación se reproduce **sin volver a llamar al modelo**, incluso sin tener Ollama instalado.

| Archivo | Contenido |
|---|---|
| `resultados/salida.csv` | Salida oficial: `derivacion_id,especialidad,urgencia,explicacion,confianza`. |
| `resultados/salida_detalle.csv` | Lo mismo más la fuente, el motivo de la revisión, lo que propusieron la regla y el modelo, y los tipos de dato oculto. |
| `resultados/salida_propios.csv` | Propuestas para los 20 casos propios. |

## Arquitectura

```
texto ─► 1. anonimizar ─► 2. aislar motivo ─► 3a. regla simple ────────┐
                                           └► 3b. modelo local (JSON) ─┤
                                                                       ▼
                  5. explicación ≤ 30 palabras con cita literal ◄── 4. capa de seguridad
```

| Paso | Archivo | Qué hace y por qué |
|---|---|---|
| 1 | `src/anonimizar.py` | Reemplaza correos, RUT, teléfonos y nombres (tras «Paciente», «Sra.», «Don»…) por `[CORREO]`, `[RUT]`, `[TELEFONO]`, `[NOMBRE]`. Se basa en el **formato**, no en la validez: los RUT del paquete tienen dígito verificador inválido. Después de este paso, nada ve el texto original. |
| 2 | `src/limpiar.py` | El análisis mostró que cada texto es 1 frase clínica más 3 a 7 frases de relleno repetidas (alrededor del 80 % de las palabras). Se quitan las 13 frases de relleno **conocidas** y las frases que solo traían datos de contacto. Una frase nueva se conserva. |
| 3a | `src/regla.py` | Regla de palabras clave basada en la guía de urgencia. **Ignora síntomas negados** («sin dolor torácico») y reconoce «derivar a X» → Otra. Es la línea base (R5) y el respaldo (R6). |
| 3b | `src/modelo.py` | `llama3:8b` local con temperatura 0, la guía completa en el prompt, 3 ejemplos **inventados** (no se usaron las etiquetadas, para no filtrar la evaluación) y salida JSON con un esquema de lista cerrada. Si no responde o la respuesta es inválida, se lanza `ServicioNoDisponible` y se usa el respaldo. |
| 4 | `src/seguridad.py` | Combina regla y modelo con reglas explícitas (ver abajo). |
| 5 | `src/seguridad.py` | Explicación con un fragmento **literal** del texto entre «», verificado por código. Si el modelo inventa una cita, se usa la evidencia de la regla. Se trunca a 30 palabras. |

### Capa de seguridad (R3)

| Situación | Resultado |
|---|---|
| Texto vacío o de menos de 3 palabras útiles | Revisión humana |
| La regla ve una alarma no negada y el modelo no dice Urgente | Revisión humana |
| El modelo dice Urgente y la regla no ve alarma | Revisión humana |
| Confianza del modelo < 0,5, o texto sin pistas para la regla y modelo < 0,8 | Revisión humana |
| Regla y modelo difieren entre Preferente y Regular | Se toma la **más conservadora** |
| Especialidad | Si la regla tiene evidencia clara («derivar a X» o una especialidad ganadora clara) manda la regla; si no, el modelo. |

Invariante: **si hay una alarma no negada, el resultado nunca es Regular ni Preferente.**

## Evaluación (`notebooks/02_evaluacion.ipynb`)

**Métrica principal:** como el costo del error es asimétrico, primero se mide **Urgente→Regular (meta 0)** y el **recall seguro de Urgentes** (Urgente o Revisión humana cuentan como acierto). Para que «mandar todo a revisión» no gane, se reportan también la **tasa de revisión humana** y la **exactitud en lo que no va a revisión**.

### 40 derivaciones etiquetadas

| | Regla ingenua (sin negación) | **Regla simple** (línea base) | Modelo solo | **Componente** |
|---|---|---|---|---|
| Urgente→Regular | 0 | 0 | 0 | **0** |
| Recall seguro de Urgentes | 100 % | 100 % | 100 % | **100 %** |
| Falsas Urgentes | 6 | 0 | 2 | **0** |
| Tasa de revisión humana | 0 % | 0 % | 0 % | 8 % (3) |
| Exactitud de urgencia (no revisadas) | 80 % | 100 % | 95 % | **100 %** |
| F1 macro de urgencia (no revisadas) | 79 % | 100 % | 94 % | **100 %** |
| Exactitud de especialidad | 100 % | 100 % | 85 % | **100 %** |

Con las 120 derivaciones (etiqueta propagada desde su plantilla, similitud ≥ 0,95) los porcentajes son los mismos: el componente es **consistente** ante las variaciones menores de las copias.

> ⚠️ **Lectura honesta:** la regla simple saca 100 % porque sus listas se armaron leyendo la guía y **estas mismas** 40 derivaciones. Además, las 80 sin etiqueta son copias casi idénticas de las 40 (ver notebook 01). Por eso el 100 % no prueba que generalice. Para eso están los casos propios.

### 20 casos propios nuevos (`data/casos_propios.csv`)

Incluyen paráfrasis sin la palabra típica («le aprieta el pecho», «heces color alquitrán»), negaciones, textos ambiguos, textos vacíos, datos personales en formatos nuevos y casos con varios motivos.

| | Regla simple | Modelo solo | **Componente** |
|---|---|---|---|
| Urgentes protegidas (de 6) | 2 | 6 | **6** |
| Urgente→Regular | **4** ❌ | 0 | **0** |
| Ambiguos o vacíos enviados a revisión (de 5) | 0 | 0 | **5** |
| Urgencia exacta en el resto (de 9) | 6 | 9 | 7 (2 a revisión) |
| Especialidad exacta (de 17 no vacíos) | 12 | 15 | **16** |

**Conclusión:** la regla simple es perfecta en lo que ya conoce, pero frente a textos nuevos deja pasar **4 Urgentes como Regular**: es el error más grave. El modelo reconoce las paráfrasis, pero se equivoca en especialidades obvias (dolor lumbar → Cardiología en 6 de las 120) y nunca manda nada a revisión. El componente combina ambos: **0 Urgentes perdidas en los tres conjuntos**, a cambio de enviar a revisión humana un 8 % de las derivaciones del paquete.

### Errores explicados

1. **PRO-07: negación en lista** — «Niega dolor torácico, desmayos o palpitaciones…» (Regular). La regla corta la negación en la primera coma, así que «desmayos» queda como alarma no negada. El modelo dice Regular, la capa ve el desacuerdo y la manda a **revisión humana**. Es un resultado seguro, pero ocupa tiempo de un médico. *Qué cambiaría:* extender el alcance de «niega / no presenta» hasta el `;` o el punto, y probar con más listas negadas. Lo dejé sin corregir a propósito, para no seguir ajustando con los casos propios (ya hubo una iteración, ver Límites).
2. **DER-046: soplo cardíaco nuevo** (real: Preferente). El modelo propone **Urgente**, probablemente por «nuevo» y «cardíaco», aunque el texto dice «sin síntomas». Como la regla no ve alarma, va a **revisión humana**. Lo mismo pasa con DER-038 (mareos con pérdida de audición). *Qué cambiaría:* agregar al prompt un ejemplo de hallazgo nuevo sin síntomas → Preferente, y medir si baja la sobre-urgencia sin perder Urgentes.
3. **DER-089 / DER-096: dolor lumbar → Cardiología** (solo el modelo). El modelo de 8B confunde especialidades en textos de columna, quizá por «pérdida de fuerza». La capa lo corrige porque la regla tiene evidencia clara («lumbar» → Traumatología). *Qué cambiaría:* probar un modelo más capaz y dar la especialidad como lista con descripciones en el prompt.
4. **Extra · PRO-09: «le impide trabajar»** (Preferente). La regla no conoce esa expresión, el modelo acierta pero con confianza media, y va a revisión. Es un ejemplo de que la regla necesita sinónimos («impide» ≈ «limita»).

## Privacidad (R4, CA2)

- La anonimización es lo **primero** que ocurre. La regla, el modelo y la explicación solo ven el texto con marcadores.
- El modelo corre **localmente**: nada sale del equipo. Aun así, se prueba que lo enviado al modelo no tenga datos personales: `tests/` usa un proveedor espía que registra cada envío, para las 140 derivaciones.
- Verificación final: si la explicación tuviera algo con formato de dato personal, se vuelve a anonimizar.
- Resultado: 10 de 10 derivaciones del paquete con datos personales detectadas, 0 falsos positivos, 0 datos personales en la salida ni en lo enviado. También detecta los formatos nuevos de los casos propios: fijo `+56 2`, `9.876.543-K`, «Sra.», «Don».
- Límite: un nombre sin palabra disparadora («…llamó Juan Pérez») no se detecta. Haría falta un reconocedor de entidades (NER) local.

## Costo y rendimiento (R6)

- **Costo: $0.** El modelo corre en el equipo (CPU, sin GPU): unos 4 s por derivación la primera vez (120 en 7,5 min) y 0 s con caché.
- Tokens por derivación: unos **800 de entrada** (el prompt con la guía y los 3 ejemplos es la mayor parte; el motivo limpio aporta unos 20) y unos **60 de salida**. Con una API pagada, el costo por derivación sería `800 × precio de entrada + 60 × precio de salida`, según la tarifa vigente del proveedor. Limpiar el relleno reduce el texto de la derivación en alrededor de un 80 %.
- Si el servicio no responde (timeout de 60 s, error de conexión o JSON inválido), se devuelve la regla simple con `[Respaldo: regla simple]` en la explicación (CA4, probado con `--proveedor caido`).

## Límites

- **Pocos datos:** 40 etiquetadas (8 Urgentes); cada Urgente vale 12,5 puntos de recall. Los porcentajes tienen mucha incertidumbre.
- **Sobreajuste de la regla** a este paquete (ver arriba). Los casos propios son 20 y los redactó el asistente de IA que también escribió el código: son una prueba de humo, no una validación independiente.
- **Confianza del modelo poco calibrada:** `llama3:8b` responde casi siempre 0,6, 0,7, 0,9 o 0,95. Se usa como señal gruesa, no como probabilidad.
- **Ajustes posteriores a mirar los casos propios:** hice una iteración que (a) hace que la regla mande en la especialidad cuando tiene evidencia clara, (b) envía a revisión los textos sin motivo clínico y (c) cambia «espalda» por «dolor de espalda». Los resultados de los casos propios ya incluyen esos ajustes.
- La guía de urgencia es un ejemplo del desafío, **no un criterio clínico**. El componente no reemplaza a la gestora ni al médico revisor.

## Uso de IA en este trabajo

Lo desarrollé con ayuda de un asistente de IA (Claude Code).

- **Qué hizo la IA:** el análisis descriptivo, la propuesta de plan, el código, las pruebas, los 20 casos propios y la redacción de este README.
- **Qué hice yo:** elegí el problema y dirigí el trabajo; revisé el plan, el README, el código y las decisiones de diseño (capa de seguridad, métrica, modelo local por privacidad); ejecuté el componente y comprobé los resultados.

Los números salen de los notebooks y las pruebas incluidos.

**Horas aproximadas:** 4.
