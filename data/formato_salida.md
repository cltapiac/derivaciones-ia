# Formato de salida para la evaluación automática
Un CSV `salida.csv` con una fila por derivación y estas columnas:
`derivacion_id,especialidad,urgencia,explicacion,confianza`
- `especialidad`: una de las seis de la lista cerrada.
- `urgencia`: `Urgente`, `Preferente`, `Regular` o `Revisión humana`.
- `explicacion`: hasta 30 palabras, con al menos un dato del texto.
- `confianza`: número entre 0 y 1 (o alta/media/baja).
Si tu solución usa otro formato, entrega un script que lo convierta a este. La revisión humana mira además tu README.
