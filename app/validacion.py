"""Validación determinística de los aportes del analista: cada número que usa en `calcular` tiene que salir de los
datos del investigador, de la instrucción o de un cálculo anterior. Si no, es un número inventado.

Un LLM puede "completar" un dato que falta (un precio, un costo) con un valor creíble; con un prompt no alcanza para
evitarlo del todo. Esto lo detecta con código y el supervisor manda a corregir.
"""

import json
import re

CONSTANTES = {0.0, 1.0, 2.0, 3.0, 4.0, 10.0, 12.0, 100.0, 1000.0}  # cuentas normales (porcentajes, promedios, meses)


def numeros(texto: str) -> set[float]:
    """Todos los números de un texto, entiendan el formato que entiendan: 7100, 7.100, 45.000, 14,52, 0.41, 41%."""
    encontrados = set()
    for crudo in re.findall(r"\d+(?:[.,]\d+)*", texto):
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", crudo):  # 7.100 / 319.500.000 → separador de miles
            encontrados.add(float(crudo.replace(".", "")))
        else:
            encontrados.add(float(crudo.replace(",", ".")) if crudo.count(",") <= 1 else float(crudo.replace(",", "")))
    return encontrados


def _variantes(n: float) -> set[float]:
    # un 41% puede aparecer como 0.41 en la cuenta (y al revés)
    return {round(n, 6), round(n / 100, 6), round(n * 100, 6)}


def numeros_sin_origen(expresiones: list[str], contexto: str, resultados_previos: list[float]) -> list[float]:
    permitidos = set()
    for n in numeros(contexto) | set(resultados_previos) | CONSTANTES:
        permitidos |= _variantes(n)
    sin_origen = []
    for expresion in expresiones:
        for n in numeros(expresion):
            if round(n, 6) not in permitidos and n not in sin_origen:
                sin_origen.append(n)
    return sin_origen


def resultados_de_calculos(contenidos_de_herramientas: list[str]) -> list[float]:
    """Los resultados que devolvió `calcular` (para permitir encadenar cuentas)."""
    resultados = []
    for contenido in contenidos_de_herramientas:
        try:
            datos = json.loads(contenido)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(datos, dict) and isinstance(datos.get("resultado"), (int, float)):
            resultados.append(float(datos["resultado"]))
    return resultados
