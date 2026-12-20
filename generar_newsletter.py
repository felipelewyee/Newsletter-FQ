#!/usr/bin/env python3
"""
Script para generar un newsletter mensual con artículos de la Facultad de Química UNAM
en formato HTML optimizado para envío por correo electrónico.

Este script automatiza la creación de newsletters a partir de los archivos CSV
generados por buscar_articulos_fq_unam.py. Permite filtrar por revistas específicas
o usar todos los artículos sin filtrar si no se especifica ninguna revista.

SOPORTE PARA GRAPHICAL ABSTRACTS:
    Si el archivo CSV contiene una columna 'graphical_abstract_url' con URLs de imágenes,
    el script incluirá automáticamente las imágenes en el newsletter.

--- USO ---
    python generar_newsletter.py [opciones]

--- OPCIONES ---
    --csv FILE        Especificar un archivo CSV concreto para procesar
    --revistas LIST   Lista de revistas a filtrar, separadas por coma
                      Ejemplo: "Journal of Chemical Theory,Angewandte Chemie"
                      Si no se especifica, NO se aplica filtro (se usan TODOS los artículos)
    --fecha FECHA     Fecha en formato YYYY-MM o 'YYYY MM' (ej: 2026-12 o '2026 12')
                      Si no se especifica, usa el mes anterior al actual
    --salida FILE     Archivo de salida. Si no se especifica, se genera automáticamente
                      con el nombre: newsletter_YYYY_MM.html

--- EJEMPLOS ---
    # Usar el mes anterior con TODOS los artículos (sin filtrar)
    python generar_newsletter.py

    # Especificar fecha y usar TODOS los artículos
    python generar_newsletter.py --fecha "2026 12"

    # Filtrar por revistas específicas
    python generar_newsletter.py --fecha "2026 12" --revistas "Journal of Chemical Theory,Angewandte Chemie"

    # Especificar archivo CSV
    python generar_newsletter.py --csv resultados/articulos_FQ_UNAM_2026_12.csv
"""

import argparse
import csv
import glob
import html
import os
import sys
from collections import defaultdict
from datetime import datetime
from typing import List, Dict, Tuple


# ============================================================================
# CONSTANTES
# ============================================================================

DIRECTORIO_RESULTADOS = "resultados"

# Colores - Usando códigos HEX para consistencia
COLOR_PRIMARIO = "#004D9F"  # Azul UNAM
COLOR_SECUNDARIO = "#e74c3c"  # Rojo para links
COLOR_FONDO = "#ffffff"  # Blanco
COLOR_FONDO_ARTICULO = "#f9f9f9"  # Gris muy claro
COLOR_TEXTO = "#333333"  # Gris oscuro
COLOR_TEXTO_CLARO = "#666666"  # Gris medio
COLOR_BORDE = "#e0e0e0"  # Gris claro

# Ancho estándar para newsletters por email
ANCHO_EMAIL = 600

# Nombres de meses en español
MESES_ESPANOL = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre"
}


# ============================================================================
# FUNCIONES DE FECHA
# ============================================================================

def obtener_mes_anterior() -> Tuple[int, int]:
    """Obtiene el año y mes del mes anterior al actual."""
    hoy = datetime.now()
    if hoy.month == 1:
        return hoy.year - 1, 12
    else:
        return hoy.year, hoy.month - 1


def parsear_fecha(fecha_str: str) -> Tuple[int, int]:
    """
    Parsea una cadena de fecha en formato 'YYYY-MM' o 'YYYY MM'.
    
    Args:
        fecha_str: Cadena como "2026-12" o "2026 12"
        
    Returns:
        Tuple[int, int]: (año, mes)
    """
    fecha_str = fecha_str.strip().replace(" ", "-")
    partes = fecha_str.split("-")
    
    if len(partes) == 2:
        try:
            año = int(partes[0])
            mes = int(partes[1])
            if 1 <= mes <= 12:
                return año, mes
            raise ValueError(f"Mes inválido: {mes}")
        except ValueError:
            raise ValueError(f"Formato de fecha inválido: {fecha_str}. Usa YYYY-MM o YYYY MM")
    elif len(partes) == 1:
        año = int(partes[0])
        _, mes = obtener_mes_anterior()
        return año, mes
    else:
        raise ValueError(f"Formato de fecha inválido: {fecha_str}")


def formatear_fecha_legible(año: int, mes: int) -> str:
    """
    Formatea año y mes en formato legible en español (ej: "Marzo 2026").
    
    Args:
        año: Año
        mes: Mes (1-12)
        
    Returns:
        str: Fecha en formato "NombreDelMes Año" en español
    """
    return f"{MESES_ESPANOL[mes]} {año}"


# ============================================================================
# FUNCIONES DE ARCHIVOS CSV
# ============================================================================

def obtener_archivos_csv_mes(año: int, mes: int) -> List[str]:
    """Busca archivos CSV para un mes y año específicos."""
    patron = f"{DIRECTORIO_RESULTADOS}/articulos_FQ_UNAM_{año}_{mes:02d}.csv"
    return glob.glob(patron)


def leer_articulos_desde_csv(ruta: str) -> List[Dict]:
    """Lee artículos desde un archivo CSV."""
    articulos = []
    try:
        with open(ruta, mode='r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                articulos.append(row)
        return articulos
    except Exception as e:
        print(f"❌ Error al leer {ruta}: {e}")
        return []


# ============================================================================
# FUNCIONES DE FILTRADO Y AGRUPACIÓN
# ============================================================================

def filtrar_por_revistas(articulos: List[Dict], revistas: List[str]) -> List[Dict]:
    """Filtra artículos por lista de revistas."""
    articulos_filtrados = []
    revistas_normalizadas = [r.strip().lower() for r in revistas]
    
    for articulo in articulos:
        revista_articulo = articulo.get("revista", "").strip().lower()
        if any(rev_buscada in revista_articulo for rev_buscada in revistas_normalizadas):
            articulos_filtrados.append(articulo)
    
    return articulos_filtrados


def agrupar_por_revista(articulos: List[Dict]) -> Dict[str, List[Dict]]:
    """Agrupa artículos por nombre de revista."""
    grupos = defaultdict(list)
    for articulo in articulos:
        revista = articulo.get("revista", "Sin revista")
        grupos[revista].append(articulo)
    return dict(grupos)


# ============================================================================
# FUNCIONES DE UTILIDAD
# ============================================================================

def formatear_doi_url(doi: str) -> str:
    """Convierte un DOI a URL completa."""
    if not doi:
        return ""
    if doi.startswith("http"):
        return doi
    return f"https://doi.org/{doi}"


# ============================================================================
# GENERADOR DE HTML PARA EMAIL
# ============================================================================

def obtener_url_imagen_articulo(articulo: Dict) -> str:
    """
    Obtiene la URL de la imagen de graphical abstract de un artículo.
    
    Args:
        articulo: Diccionario con los datos del artículo
        
    Returns:
        str: URL de la imagen, o cadena vacía si no hay
    """
    # Verificar si el artículo tiene URL de graphical abstract
    url = articulo.get("graphical_abstract_url", "")
    if url:
        return url.strip()
    return ""


def generar_html(articulos: List[Dict], año: int, mes: int) -> str:
    """
    Genera un newsletter en formato HTML optimizado para envío por correo electrónico.
    
    Args:
        articulos: Lista de artículos a incluir en el newsletter
        año: Año de los artículos
        mes: Mes de los artículos
        
    Returns:
        str: Código HTML completo del newsletter
    """
    grupos = agrupar_por_revista(articulos)
    fecha_legible = formatear_fecha_legible(año, mes)
    
    html_lines = []
    
    # DOCTYPE para email
    html_lines.append('<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">')
    html_lines.append('<html xmlns="http://www.w3.org/1999/xhtml">')
    html_lines.append('<head>')
    html_lines.append('<meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />')
    html_lines.append('<meta name="viewport" content="width=device-width, initial-scale=1.0" />')
    html_lines.append('<meta http-equiv="X-UA-Compatible" content="IE=edge" />')
    html_lines.append('<title>Newsletter - Facultad de Química UNAM</title>')
    html_lines.append('</head>')
    
    # Cuerpo
    html_lines.append(f'<body style="margin: 0; padding: 0; font-family: Arial, sans-serif; line-height: 1.5; color: {COLOR_TEXTO}; background-color: {COLOR_FONDO};">')
    
    # Tabla contenedora principal
    html_lines.append(f'<table width="100%" border="0" cellspacing="0" cellpadding="0" bgcolor="{COLOR_FONDO}" style="border-collapse: collapse;">')
    html_lines.append('  <tr>')
    html_lines.append('    <td align="center" valign="top">')
    html_lines.append(f'      <table width="{ANCHO_EMAIL}" border="0" cellspacing="0" cellpadding="0" style="border-collapse: collapse;">')
    
    # ENCABEZADO
    html_lines.append('        <tr>')
    html_lines.append(f'          <td bgcolor="{COLOR_PRIMARIO}" style="padding: 20px; text-align: center;">')
    html_lines.append(f'            <h1 style="margin: 0; color: white; font-size: 24px; font-family: Arial, sans-serif;">📰 Newsletter - Facultad de Química UNAM</h1>')
    html_lines.append(f'            <p style="margin: 10px 0 0 0; color: white; font-size: 16px; font-family: Arial, sans-serif;">Artículos publicados en {html.escape(fecha_legible)}</p>')
    html_lines.append('          </td>')
    html_lines.append('        </tr>')
    
    # CONTENIDO PRINCIPAL
    for revista, art_revista in grupos.items():
        # Encabezado de revista
        html_lines.append('        <tr>')
        html_lines.append('          <td style="padding: 30px 0 0 0;">')
        html_lines.append(f'            <h2 style="margin: 0; color: {COLOR_PRIMARIO}; font-size: 20px; font-family: Arial, sans-serif; border-bottom: 2px solid {COLOR_PRIMARIO}; padding-bottom: 10px;">{html.escape(revista)}</h2>')
        html_lines.append('          </td>')
        html_lines.append('        </tr>')
        
        # Tabla para artículos en 2 columnas
        html_lines.append('        <tr>')
        html_lines.append('          <td style="padding: 10px 0;">')
        html_lines.append(f'            <table width="100%" border="0" cellspacing="0" cellpadding="0">')
        
        # Filas con 2 artículos cada una
        for i in range(0, len(art_revista), 2):
            html_lines.append('              <tr>')
            
            # ARTÍCULO 1 (izquierda)
            if i < len(art_revista):
                articulo = art_revista[i]
                titulo = articulo.get("titulo", "Sin título")
                autores = articulo.get("autores", "")
                doi = articulo.get("doi", "")
                doi_url = formatear_doi_url(doi)
                imagen_url = obtener_url_imagen_articulo(articulo)
                
                html_lines.append('                <td width="50%" valign="top" style="padding: 10px;">')
                html_lines.append(f'                  <table width="100%" border="0" cellspacing="0" cellpadding="0" bgcolor="{COLOR_FONDO_ARTICULO}" style="border: 1px solid {COLOR_BORDE}; border-collapse: collapse;">')
                html_lines.append('                    <tr><td style="padding: 15px;">')
                html_lines.append(f'                      <h3 style="margin: 0 0 10px 0; color: {COLOR_TEXTO}; font-size: 16px;">{html.escape(titulo)}</h3>')
                
                # Incluir imagen de graphical abstract si está disponible
                if imagen_url:
                    html_lines.append(f'                      <p style="margin: 5px 0; text-align: center;"><img src="{imagen_url}" alt="Graphical Abstract" style="max-width: 100%; height: auto; display: block; margin: 0 auto;" /></p>')
                
                html_lines.append(f'                      <p style="margin: 5px 0; font-size: 14px; color: {COLOR_TEXTO_CLARO};"><strong>Revista:</strong> <font color="{COLOR_PRIMARIO}"><i><b>{html.escape(revista)}</b></i></font></p>')
                if autores:
                    html_lines.append(f'                      <p style="margin: 5px 0; font-size: 14px; color: {COLOR_TEXTO_CLARO};"><strong>Autores:</strong> {html.escape(autores)}</p>')
                if doi_url:
                    html_lines.append(f'                      <p style="margin: 5px 0; font-size: 14px; color: {COLOR_TEXTO_CLARO};"><strong>DOI:</strong> <a href="{doi_url}" target="_blank"><font color="{COLOR_SECUNDARIO}" style="text-decoration: none; font-weight: bold;">{html.escape(doi)}</font></a></p>')
                html_lines.append('                    </td></tr>')
                html_lines.append('                  </table>')
                html_lines.append('                </td>')
            else:
                html_lines.append('                <td width="50%" style="padding: 10px;"></td>')
            
            # ARTÍCULO 2 (derecha)
            if i + 1 < len(art_revista):
                articulo = art_revista[i + 1]
                titulo = articulo.get("titulo", "Sin título")
                autores = articulo.get("autores", "")
                doi = articulo.get("doi", "")
                doi_url = formatear_doi_url(doi)
                imagen_url = obtener_url_imagen_articulo(articulo)
                
                html_lines.append('                <td width="50%" valign="top" style="padding: 10px;">')
                html_lines.append(f'                  <table width="100%" border="0" cellspacing="0" cellpadding="0" bgcolor="{COLOR_FONDO_ARTICULO}" style="border: 1px solid {COLOR_BORDE}; border-collapse: collapse;">')
                html_lines.append('                    <tr><td style="padding: 15px;">')
                html_lines.append(f'                      <h3 style="margin: 0 0 10px 0; color: {COLOR_TEXTO}; font-size: 16px;">{html.escape(titulo)}</h3>')
                
                # Incluir imagen de graphical abstract si está disponible
                if imagen_url:
                    html_lines.append(f'                      <p style="margin: 5px 0; text-align: center;"><img src="{imagen_url}" alt="Graphical Abstract" style="max-width: 100%; height: auto; display: block; margin: 0 auto;" /></p>')
                
                html_lines.append(f'                      <p style="margin: 5px 0; font-size: 14px; color: {COLOR_TEXTO_CLARO};"><strong>Revista:</strong> <font color="{COLOR_PRIMARIO}"><i><b>{html.escape(revista)}</b></i></font></p>')
                if autores:
                    html_lines.append(f'                      <p style="margin: 5px 0; font-size: 14px; color: {COLOR_TEXTO_CLARO};"><strong>Autores:</strong> {html.escape(autores)}</p>')
                if doi_url:
                    html_lines.append(f'                      <p style="margin: 5px 0; font-size: 14px; color: {COLOR_TEXTO_CLARO};"><strong>DOI:</strong> <a href="{doi_url}" target="_blank"><font color="{COLOR_SECUNDARIO}" style="text-decoration: none; font-weight: bold;">{html.escape(doi)}</font></a></p>')
                html_lines.append('                    </td></tr>')
                html_lines.append('                  </table>')
                html_lines.append('                </td>')
            else:
                html_lines.append('                <td width="50%" style="padding: 10px;"></td>')
            
            html_lines.append('              </tr>')
        
        # Cierre de tabla de artículos
        html_lines.append('            </table>')
        html_lines.append('          </td>')
        html_lines.append('        </tr>')
    
    # PIE DE PÁGINA
    html_lines.append('        <tr>')
    html_lines.append(f'          <td bgcolor="{COLOR_FONDO}" style="padding: 20px; text-align: center; font-size: 12px; color: {COLOR_TEXTO_CLARO}; border-top: 1px solid {COLOR_BORDE};">')
    html_lines.append('            Newsletter compilado por Dr. Juan Felipe Huan Lew Yee y QuART group')
    html_lines.append('          </td>')
    html_lines.append('        </tr>')
    
    # Cierre de tablas
    html_lines.append('      </table>')
    html_lines.append('    </td>')
    html_lines.append('  </tr>')
    html_lines.append('</table>')
    html_lines.append('</body>')
    html_lines.append('</html>')
    
    return "\n".join(html_lines)


# ============================================================================
# FUNCIÓN PRINCIPAL
# ============================================================================

def main():
    """Función principal: procesa argumentos y genera el newsletter."""
    parser = argparse.ArgumentParser(
        description="Generar newsletter en HTML para email a partir de artículos de la FQ UNAM."
    )
    
    parser.add_argument(
        "--csv",
        type=str,
        default=None,
        help="Archivo CSV específico a procesar"
    )
    
    parser.add_argument(
        "--revistas",
        type=str,
        default=None,
        help="Lista de revistas a filtrar, separadas por coma. "
             "Si no se especifica, NO se aplica filtro (se usan TODOS los artículos)"
    )
    
    parser.add_argument(
        "--fecha",
        type=str,
        default=None,
        help="Fecha en formato YYYY-MM o 'YYYY MM'. Si no se especifica, usa el mes anterior"
    )
    
    parser.add_argument(
        "--salida",
        type=str,
        default=None,
        help="Archivo de salida (default: newsletter_YYYY_MM.html)"
    )
    
    args = parser.parse_args()
    
    # ========================================================================
    # 1. DETERMINAR FECHA
    # ========================================================================
    if args.fecha:
        try:
            año, mes = parsear_fecha(args.fecha)
            print(f"📅 Buscando artículos para: {año}-{mes:02d}")
        except ValueError as e:
            print(f"❌ {e}")
            sys.exit(1)
    else:
        año, mes = obtener_mes_anterior()
        print(f"📅 No se especificó fecha, usando el mes anterior: {año}-{mes:02d}")
    
    # ========================================================================
    # 2. OBTENER ARCHIVOS CSV
    # ========================================================================
    if args.csv:
        archivos_csv = [args.csv]
        print(f"📁 Procesando archivo: {args.csv}")
    else:
        archivos_csv = obtener_archivos_csv_mes(año, mes)
        if archivos_csv:
            print(f"📁 Procesando archivo: {archivos_csv[0]}")
        else:
            print(f"❌ No se encontró archivo para {año}-{mes:02d}")
            sys.exit(1)
    
    # ========================================================================
    # 3. LEER ARTÍCULOS
    # ========================================================================
    todos_articulos = []
    for archivo in archivos_csv:
        articulos = leer_articulos_desde_csv(archivo)
        todos_articulos.extend(articulos)
        print(f"   ✓ {len(articulos)} artículos de {os.path.basename(archivo)}")
    
    if not todos_articulos:
        print("❌ No se encontraron artículos.")
        sys.exit(1)
    
    # ========================================================================
    # 4. FILTRAR ARTÍCULOS (solo si se especificaron revistas)
    # ========================================================================
    if args.revistas:
        # Usar revistas especificadas y filtrar
        revistas = [r.strip() for r in args.revistas.split(",") if r.strip()]
        print(f"🔍 Filtrando por revistas: {', '.join(revistas)}")
        articulos_filtrados = filtrar_por_revistas(todos_articulos, revistas)
        print(f"✅ Artículos filtrados: {len(articulos_filtrados)}")
        
        if not articulos_filtrados:
            print("⚠️  No se encontraron artículos en las revistas especificadas.")
            sys.exit(1)
    else:
        # NO filtrar, usar todos los artículos
        articulos_filtrados = todos_articulos
        print(f"✅ Total de artículos: {len(articulos_filtrados)} (sin filtro por revista)")
    
    # ========================================================================
    # 5. GENERAR HTML
    # ========================================================================
    contenido = generar_html(articulos_filtrados, año, mes)
    
    # ========================================================================
    # 6. GUARDAR RESULTADO
    # ========================================================================
    if args.salida:
        nombre_archivo = args.salida
    else:
        nombre_archivo = f"newsletter_{año}_{mes:02d}.html"
    
    try:
        with open(nombre_archivo, 'w', encoding='utf-8') as f:
            f.write(contenido)
        print(f"✅ Newsletter generado: {os.path.abspath(nombre_archivo)}")
        print("💡 Este archivo HTML está optimizado para envío por correo electrónico.")
        print("   - Usa tablas para layout (100% compatible con Gmail, Outlook, etc.)")
        print("   - Colores aplicados con atributos HTML + CSS inline")
        print("   - Copia su contenido y pégalo directamente en tu cliente de correo.")
    except Exception as e:
        print(f"❌ Error al guardar el archivo: {e}")
        sys.exit(1)
    
    # ========================================================================
    # 7. MOSTRAR PREVIEW
    # ========================================================================
    preview = contenido[:1500] + "..." if len(contenido) > 1500 else contenido
    print(f"\n--- Preview ---\n{preview}")


if __name__ == "__main__":
    main()
