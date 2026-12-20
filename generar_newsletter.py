#!/usr/bin/env python3
"""Genera un newsletter mensual en HTML (1 columna, apto para email) desde un CSV.

Ejemplos:
    python generar_newsletter.py
    python generar_newsletter.py --fecha 2026-12
    python generar_newsletter.py --fecha 2026-12 --revistas "JCTC,Accounts of chemical research"
    python generar_newsletter.py --csv resultados/articulos_FQ_UNAM_2026_12.csv
"""

import argparse
import csv
import html
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta

DIRECTORIO_RESULTADOS = "resultados"

COLOR_PRIMARIO = "#002E6C"      # Azul UNAM
COLOR_SECUNDARIO = "#e74c3c"    # Rojo para enlaces
COLOR_FONDO = "#ffffff"
COLOR_FONDO_CARD = "#f9f9f9"
COLOR_TEXTO = "#333333"
COLOR_TEXTO_CLARO = "#666666"
COLOR_BORDE = "#e0e0e0"

ANCHO_EMAIL = 600
# 600px - padding exterior (10px * 2) - borde (1px * 2) - padding interno (15px * 2)
ANCHO_IMAGEN = ANCHO_EMAIL - 52

MESES = {
    1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril",
    5: "Mayo", 6: "Junio", 7: "Julio", 8: "Agosto",
    9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre",
}


def obtener_mes_anterior():
    ultimo_dia = datetime.now().replace(day=1) - timedelta(days=1)
    return ultimo_dia.year, ultimo_dia.month


def parsear_fecha(texto):
    """Acepta 'YYYY-MM', 'YYYY MM' o 'YYYY' (usa el mes anterior)."""
    partes = texto.strip().replace(" ", "-").split("-")
    if len(partes) == 1 and partes[0].isdigit():
        return int(partes[0]), obtener_mes_anterior()[1]
    if len(partes) == 2 and all(p.isdigit() for p in partes):
        año, mes = int(partes[0]), int(partes[1])
        if 1 <= mes <= 12:
            return año, mes
    raise ValueError(f"Formato de fecha inválido: {texto}. Usa YYYY-MM o YYYY MM")


def leer_csv(ruta):
    with open(ruta, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def filtrar_por_revistas(articulos, revistas):
    patrones = [r.strip().lower() for r in revistas if r.strip()]
    return [
        art for art in articulos
        if any(p in art.get("revista", "").lower() for p in patrones)
    ]


def renderizar_tarjeta(articulo, revista):
    titulo = html.escape(articulo.get("titulo", "Sin título"))
    autores = html.escape(articulo.get("autores", "").strip())
    doi = articulo.get("doi", "").strip()
    doi_url = doi if doi.startswith("http") else (f"https://doi.org/{doi}" if doi else "")
    imagen_url = articulo.get("graphical_abstract_url", "").strip()

    bloque_img = ""
    if imagen_url:
        bloque_img = (
            f'\n                      <p style="margin: 5px 0; text-align: center;">'
            f'<img src="{imagen_url}" alt="Graphical Abstract" width="{ANCHO_IMAGEN}" '
            f'style="max-width: 100%; width: auto; height: auto; display: block; margin: 0 auto; border: 0;" /></p>'
        )
    bloque_autores = (
        f'\n                      <p style="margin: 5px 0; font-size: 14px; color: {COLOR_TEXTO_CLARO};">'
        f'<strong>Autores:</strong> {autores}</p>'
        if autores else ""
    )
    bloque_doi = (
        f'\n                      <p style="margin: 5px 0; font-size: 14px; color: {COLOR_TEXTO_CLARO};">'
        f'<strong>DOI:</strong> <a href="{doi_url}" target="_blank">'
        f'<font color="{COLOR_SECUNDARIO}" style="text-decoration: none; font-weight: bold;">{html.escape(doi)}</font></a></p>'
        if doi_url else ""
    )

    return f"""              <tr>
                <td width="100%" valign="top" style="padding: 10px;">
                  <table width="100%" border="0" cellspacing="0" cellpadding="0" bgcolor="{COLOR_FONDO_CARD}" style="border: 1px solid {COLOR_BORDE}; border-collapse: collapse;">
                    <tr><td style="padding: 15px; word-wrap: break-word; overflow-wrap: break-word;">
                      <h3 style="margin: 0 0 10px 0; color: {COLOR_TEXTO}; font-size: 16px;">{titulo}</h3>{bloque_img}
                      <p style="margin: 5px 0; font-size: 14px; color: {COLOR_TEXTO_CLARO};"><strong>Revista:</strong> <font color="{COLOR_PRIMARIO}"><i><b>{html.escape(revista)}</b></i></font></p>{bloque_autores}{bloque_doi}
                    </td></tr>
                  </table>
                </td>
              </tr>"""


def generar_html(articulos, año, mes):
    """Genera el HTML completo agrupado por revista en una columna."""
    grupos = defaultdict(list)
    for art in articulos:
        grupos[art.get("revista", "Sin revista")].append(art)

    secciones = []
    for revista, arts in grupos.items():
        tarjetas = "\n".join(renderizar_tarjeta(a, revista) for a in arts)
        secciones.append(f"""        <tr>
          <td style="padding: 30px 0 0 0;">
            <h2 style="margin: 0; color: {COLOR_PRIMARIO}; font-size: 20px; font-family: Arial, sans-serif; border-bottom: 2px solid {COLOR_PRIMARIO}; padding-bottom: 10px;">{html.escape(revista)}</h2>
          </td>
        </tr>
        <tr>
          <td style="padding: 10px 0;">
            <table width="100%" border="0" cellspacing="0" cellpadding="0" style="border-collapse: collapse; table-layout: fixed;">
{tarjetas}
            </table>
          </td>
        </tr>""")

    fecha_legible = html.escape(f"{MESES[mes]} {año}")
    cuerpo = "\n".join(secciones)

    return f"""<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta http-equiv="X-UA-Compatible" content="IE=edge" />
<title>Newsletter - Facultad de Química UNAM</title>
</head>
<body style="margin: 0; padding: 0; font-family: Arial, sans-serif; line-height: 1.5; color: {COLOR_TEXTO}; background-color: {COLOR_FONDO};">
<table width="100%" border="0" cellspacing="0" cellpadding="0" bgcolor="{COLOR_FONDO}" style="border-collapse: collapse;">
  <tr>
    <td align="center" valign="top">
      <table width="{ANCHO_EMAIL}" border="0" cellspacing="0" cellpadding="0" style="border-collapse: collapse; table-layout: fixed;">
        <tr>
          <td bgcolor="{COLOR_PRIMARIO}" style="padding: 20px; text-align: center;">
            <h1 style="margin: 0; color: white; font-size: 24px; font-family: Arial, sans-serif;">📰 Newsletter - Facultad de Química UNAM</h1>
            <p style="margin: 10px 0 0 0; color: white; font-size: 16px; font-family: Arial, sans-serif;">Artículos publicados en {fecha_legible}</p>
          </td>
        </tr>
{cuerpo}
        <tr>
          <td bgcolor="{COLOR_FONDO}" style="padding: 20px; text-align: center; font-size: 12px; color: {COLOR_TEXTO_CLARO}; border-top: 1px solid {COLOR_BORDE};">
            Newsletter compilado por Dr. Juan Felipe Huan Lew Yee y QuART group
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
</body>
</html>"""


def main():
    parser = argparse.ArgumentParser(description="Generar newsletter HTML desde artículos de la FQ UNAM.")
    parser.add_argument("--csv", help="Archivo CSV específico a procesar")
    parser.add_argument("--revistas", help="Revistas a filtrar, separadas por coma")
    parser.add_argument("--fecha", help="Fecha en formato YYYY-MM o 'YYYY MM' (default: mes anterior)")
    parser.add_argument("--salida", help="Archivo de salida (default: newsletter_YYYY_MM.html)")
    args = parser.parse_args()

    try:
        año, mes = parsear_fecha(args.fecha) if args.fecha else obtener_mes_anterior()
    except ValueError as error:
        print(f"❌ {error}")
        sys.exit(1)

    ruta_csv = args.csv or os.path.join(DIRECTORIO_RESULTADOS, f"articulos_FQ_UNAM_{año}_{mes:02d}.csv")
    if not os.path.exists(ruta_csv):
        print(f"❌ No se encontró el archivo: {ruta_csv}")
        sys.exit(1)

    articulos = leer_csv(ruta_csv)
    if args.revistas:
        articulos = filtrar_por_revistas(articulos, args.revistas.split(","))
    if not articulos:
        print("⚠️  No se encontraron artículos para generar el newsletter.")
        sys.exit(1)

    contenido = generar_html(articulos, año, mes)
    salida = args.salida or f"newsletter_{año}_{mes:02d}.html"
    with open(salida, "w", encoding="utf-8") as f:
        f.write(contenido)

    print(f"✅ Newsletter generado ({len(articulos)} artículos): {os.path.abspath(salida)}")


if __name__ == "__main__":
    main()
