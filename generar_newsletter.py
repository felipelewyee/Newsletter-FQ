#!/usr/bin/env python3
"""Genera un newsletter mensual en HTML (1 columna, apto para email) desde un CSV.

Este script toma un archivo CSV generado por buscar_articulos_fq_unam.py y
produce un newsletter en formato HTML apto para correo electrónico.

Características:
    - Diseño de 1 columna (600px) compatible con la mayoría de clientes de email
    - Agrupación automática de artículos por revista
    - Inclusión de graphical abstracts (imágenes) cuando están disponibles
    - Estilo visual consistente con la identidad de la UNAM
    - Filtro opcional por revistas específicas

Uso:
    python generar_newsletter.py                              # Mes anterior, todas las revistas
    python generar_newsletter.py --fecha 2026-12             # Diciembre 2026
    python generar_newsletter.py --fecha 2026-12 --revistas "JCTC,Accounts of chemical research"
    python generar_newsletter.py --csv resultados/articulos_FQ_UNAM_2026_12.csv

Estructura del CSV esperado:
    fuente, titulo, autores, revista, fecha, doi, pmid, resumen, openalex_id, graphical_abstract_url

Requisitos:
    - Archivo CSV generado por buscar_articulos_fq_unam.py
"""

import argparse
import csv
import html
import logging
import os
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional


# =============================================================================
# CONFIGURACIÓN
# =============================================================================

@dataclass
class Config:
    """Configuración centralizada para el generador de newsletter."""
    
    # --- Directorios ---
    DIRECTORIO_RESULTADOS = "resultados"
    
    # --- Colores (identidad visual UNAM) ---
    COLOR_PRIMARIO = "#002E6C"      # Azul UNAM
    COLOR_SECUNDARIO = "#e74c3c"    # Rojo para enlaces y acentos
    COLOR_FONDO = "#ffffff"         # Blanco
    COLOR_FONDO_CARD = "#f9f9f9"    # Gris muy claro para tarjetas
    COLOR_TEXTO = "#333333"         # Negro
    COLOR_TEXTO_CLARO = "#666666"   # Gris para texto secundario
    COLOR_BORDE = "#e0e0e0"         # Gris claro para bordes
    
    # --- Dimensiones ---
    ANCHO_EMAIL = 600              # Ancho estándar para emails
    # Cálculo: 600px - padding exterior (10px * 2) - borde (1px * 2) - padding interno (15px * 2)
    ANCHO_IMAGEN = ANCHO_EMAIL - 52
    
    # --- Nombres de meses ---
    MESES = {
        1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril",
        5: "Mayo", 6: "Junio", 7: "Julio", 8: "Agosto",
        9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre",
    }
    
    # --- Configuración de logging ---
    LOG_FORMAT = "%(asctime)s - %(levelname)s - %(message)s"
    LOG_LEVEL = logging.INFO


# Inicializar configuración
config = Config()

# Configurar logging
logging.basicConfig(
    level=config.LOG_LEVEL,
    format=config.LOG_FORMAT,
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


# =============================================================================
# ESTRUCTURAS DE DATOS
# =============================================================================

@dataclass
class Articulo:
    """Representa un artículo para el newsletter.
    
    Atributos:
        fuente: Origen de los datos (PubMed, OpenAlex, CrossRef)
        titulo: Título del artículo
        autores: Lista de autores
        revista: Nombre de la revista
        fecha: Fecha de publicación
        doi: Identificador Digital de Objeto
        pmid: ID de PubMed (opcional)
        resumen: Resumen del artículo
        openalex_id: ID de OpenAlex (opcional)
        graphical_abstract_url: URL de la imagen del graphical abstract (opcional)
    """
    fuente: str
    titulo: str
    autores: str
    revista: str
    fecha: str
    doi: str
    pmid: str = ""
    resumen: str = ""
    openalex_id: str = ""
    graphical_abstract_url: str = ""


# =============================================================================
# FUNCIONES DE UTILIDAD
# =============================================================================

def obtener_mes_anterior() -> tuple:
    """Devuelve una tupla (año, mes) del mes anterior al actual.
    
    Returns:
        tuple: (año, mes) del mes anterior
    """
    ultimo_dia = datetime.now().replace(day=1) - timedelta(days=1)
    return ultimo_dia.year, ultimo_dia.month


def parsear_fecha(texto: str) -> tuple:
    """Parsea una fecha en formato 'YYYY-MM', 'YYYY MM' o 'YYYY'.
    
    Args:
        texto: Texto de la fecha a parsear
        
    Returns:
        tuple: (año, mes)
        
    Raises:
        ValueError: Si el formato es inválido
    """
    partes = texto.strip().replace(" ", "-").split("-")
    
    # Solo año
    if len(partes) == 1 and partes[0].isdigit():
        return int(partes[0]), obtener_mes_anterior()[1]
    
    # Año y mes
    if len(partes) == 2 and all(p.isdigit() for p in partes):
        año = int(partes[0])
        mes = int(partes[1])
        if 1 <= mes <= 12:
            return año, mes
    
    raise ValueError(
        f"Formato de fecha inválido: {texto}. "
        f"Usa YYYY-MM, YYYY MM o YYYY"
    )


def normalizar_doi(doi: str) -> str:
    """Normaliza un DOI a formato URL completo.
    
    Args:
        doi: DOI en cualquier formato
        
    Returns:
        str: DOI normalizado como URL completa
    """
    if not doi:
        return ""
    doi = doi.strip()
    if doi.startswith("http"):
        return doi
    return f"https://doi.org/{doi}"


# =============================================================================
# LECTURA Y FILTRADO DE DATOS
# =============================================================================

def leer_csv(ruta: str) -> List[Articulo]:
    """Lee artículos desde un archivo CSV.
    
    Args:
        ruta: Ruta al archivo CSV
        
    Returns:
        List[Articulo]: Lista de artículos
        
    Raises:
        FileNotFoundError: Si el archivo no existe
    """
    if not os.path.exists(ruta):
        raise FileNotFoundError(f"Archivo no encontrado: {ruta}")
    
    articulos = []
    with open(ruta, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for fila in reader:
            articulo = Articulo(
                fuente=fila.get("fuente", ""),
                titulo=fila.get("titulo", "Sin título"),
                autores=fila.get("autores", "Sin autores"),
                revista=fila.get("revista", "Sin revista"),
                fecha=fila.get("fecha", "Sin fecha"),
                doi=normalizar_doi(fila.get("doi", "")),
                pmid=fila.get("pmid", ""),
                resumen=fila.get("resumen", ""),
                openalex_id=fila.get("openalex_id", ""),
                graphical_abstract_url=fila.get("graphical_abstract_url", ""),
            )
            articulos.append(articulo)
    
    logger.info(f"Leídos {len(articulos)} artículos desde {ruta}")
    return articulos


def filtrar_por_revistas(articulos: List[Articulo], revistas: List[str]) -> List[Articulo]:
    """Filtra artículos por nombre de revista.
    
    Args:
        articulos: Lista de artículos a filtrar
        revistas: Lista de nombres de revistas (separados por coma en el input)
        
    Returns:
        List[Articulo]: Lista de artículos filtrados
    """
    # Normalizar patrones de revista a minúsculas
    patrones = [r.strip().lower() for r in revistas if r.strip()]
    
    if not patrones:
        return articulos
    
    articulos_filtrados = [
        art for art in articulos
        if any(p in art.revista.lower() for p in patrones)
    ]
    
    logger.info(
        f"Filtrados {len(articulos_filtrados)} artículos "
        f"de {len(articulos)} (revistas: {', '.join(patrones)})"
    )
    return articulos_filtrados


# =============================================================================
# GENERACIÓN DE HTML
# =============================================================================

class GeneradorHTML:
    """Genera el HTML del newsletter.
    
    Proporciona métodos para renderizar tarjetas de artículos,
    secciones por revista y el documento HTML completo.
    """
    
    def __init__(self):
        """Inicializa el generador HTML."""
        self.config = config
    
    def _escape(self, texto: str) -> str:
        """Escapa texto para HTML.
        
        Args:
            texto: Texto a escapar
            
        Returns:
            str: Texto escapado
        """
        return html.escape(texto) if texto else ""
    
    def renderizar_tarjeta(self, articulo: Articulo, revista: str) -> str:
        """Genera el HTML de una tarjeta de artículo.
        
        Args:
            articulo: Artículo a renderizar
            revista: Nombre de la revista (para contexto)
            
        Returns:
            str: HTML de la tarjeta
        """
        # Escapar datos
        titulo = self._escape(articulo.titulo)
        autores = self._escape(articulo.autores)
        revista_esc = self._escape(revista)
        
        # Normalizar DOI
        doi_url = articulo.doi if articulo.doi.startswith("http") else articulo.doi
        doi_display = self._escape(articulo.doi)
        
        # URL de imagen (graphical abstract)
        imagen_url = articulo.graphical_abstract_url.strip()
        
        # Bloque de imagen (opcional)
        bloque_img = ""
        if imagen_url:
            bloque_img = (
                f'\n                      <p style="margin: 5px 0; text-align: center;">'
                f'<img src="{imagen_url}" alt="Graphical Abstract" '
                f'width="{self.config.ANCHO_IMAGEN}" '
                f'style="max-width: 100%; width: auto; height: auto; '
                f'display: block; margin: 0 auto; border: 0;" /></p>'
            )
        
        # Bloque de autores (opcional)
        bloque_autores = ""
        if autores:
            bloque_autores = (
                f'\n                      <p style="margin: 5px 0; font-size: 14px; '
                f'color: {self.config.COLOR_TEXTO_CLARO};">'
                f'<strong>Autores:</strong> {autores}</p>'
            )
        
        # Bloque de DOI (opcional)
        bloque_doi = ""
        if doi_url:
            bloque_doi = (
                f'\n                      <p style="margin: 5px 0; font-size: 14px; '
                f'color: {self.config.COLOR_TEXTO_CLARO};">'
                f'<strong>DOI:</strong> <a href="{doi_url}" target="_blank">'
                f'<font color="{self.config.COLOR_SECUNDARIO}" '
                f'style="text-decoration: none; font-weight: bold;">'
                f'{doi_display}</font></a></p>'
            )
        
        # Renderizar tarjeta completa
        return f"""              <tr>
                <td width="100%" valign="top" style="padding: 10px;">
                  <table width="100%" border="0" cellspacing="0" cellpadding="0" 
                         bgcolor="{self.config.COLOR_FONDO_CARD}" 
                         style="border: 1px solid {self.config.COLOR_BORDE}; border-collapse: collapse;">
                    <tr><td style="padding: 15px; word-wrap: break-word; overflow-wrap: break-word;">
                      <h3 style="margin: 0 0 10px 0; color: {self.config.COLOR_TEXTO}; font-size: 16px;">{titulo}</h3>{bloque_img}
                      <p style="margin: 5px 0; font-size: 14px; color: {self.config.COLOR_TEXTO_CLARO};">
                        <strong>Revista:</strong> 
                        <font color="{self.config.COLOR_PRIMARIO}"><i><b>{revista_esc}</b></i></font>
                      </p>{bloque_autores}{bloque_doi}
                    </td></tr>
                  </table>
                </td>
              </tr>"""
    
    def renderizar_seccion_revista(self, revista: str, articulos: List[Articulo]) -> str:
        """Genera el HTML de una sección por revista.
        
        Args:
            revista: Nombre de la revista
            articulos: Lista de artículos de esta revista
            
        Returns:
            str: HTML de la sección
        """
        # Renderizar todas las tarjetas de artículos
        tarjetas = "\n".join(
            self.renderizar_tarjeta(art, revista) 
            for art in articulos
        )
        
        revista_esc = self._escape(revista)
        
        return f"""        <tr>
          <td style="padding: 30px 0 0 0;">
            <h2 style="margin: 0; color: {self.config.COLOR_PRIMARIO}; 
                       font-size: 20px; font-family: Arial, sans-serif; 
                       border-bottom: 2px solid {self.config.COLOR_PRIMARIO}; 
                       padding-bottom: 10px;">{revista_esc}</h2>
          </td>
        </tr>
        <tr>
          <td style="padding: 10px 0;">
            <table width="100%" border="0" cellspacing="0" cellpadding="0" 
                   style="border-collapse: collapse; table-layout: fixed;">
{tarjetas}
            </table>
          </td>
        </tr>"""
    
    def generar_html_completo(
        self, 
        articulos: List[Articulo], 
        año: int, 
        mes: int
    ) -> str:
        """Genera el HTML completo del newsletter.
        
        Args:
            articulos: Lista de todos los artículos
            año: Año del newsletter
            mes: Mes del newsletter
            
        Returns:
            str: HTML completo del newsletter
        """
        # Agrupar artículos por revista
        grupos = defaultdict(list)
        for art in articulos:
            revista = art.revista if art.revista else "Sin revista"
            grupos[revista].append(art)
        
        # Renderizar secciones para cada revista
        secciones = []
        for revista, arts in grupos.items():
            secciones.append(self.renderizar_seccion_revista(revista, arts))
        
        # Formatear fecha legible
        mes_nombre = self.config.MESES.get(mes, "")
        fecha_legible = self._escape(f"{mes_nombre} {año}")
        
        # Unir todas las secciones
        cuerpo = "\n".join(secciones)
        
        # Generar HTML completo
        return f"""<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta http-equiv="X-UA-Compatible" content="IE=edge" />
<title>Newsletter - Facultad de Química UNAM</title>
</head>
<body style="margin: 0; padding: 0; font-family: Arial, sans-serif; 
             line-height: 1.5; color: {self.config.COLOR_TEXTO}; 
             background-color: {self.config.COLOR_FONDO};">
<table width="100%" border="0" cellspacing="0" cellpadding="0" 
       bgcolor="{self.config.COLOR_FONDO}" style="border-collapse: collapse;">
  <tr>
    <td align="center" valign="top">
      <table width="{self.config.ANCHO_EMAIL}" border="0" cellspacing="0" cellpadding="0" 
             style="border-collapse: collapse; table-layout: fixed;">
        <!-- Encabezado -->
        <tr>
          <td bgcolor="{self.config.COLOR_PRIMARIO}" 
              style="padding: 20px; text-align: center;">
            <h1 style="margin: 0; color: white; font-size: 24px; font-family: Arial, sans-serif;">
              📰 Newsletter - Facultad de Química UNAM
            </h1>
            <p style="margin: 10px 0 0 0; color: white; font-size: 16px; 
                      font-family: Arial, sans-serif;">
              Artículos publicados en {fecha_legible}
            </p>
          </td>
        </tr>

        <!-- Cuerpo -->
{cuerpo}

        <!-- Pie de página -->
        <tr>
          <td bgcolor="{self.config.COLOR_FONDO}" 
              style="padding: 20px; text-align: center; font-size: 12px; 
                     color: {self.config.COLOR_TEXTO_CLARO}; 
                     border-top: 1px solid {self.config.COLOR_BORDE};">
            Newsletter compilado por Dr. Juan Felipe Huan Lew Yee y QuART group
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
</body>
</html>"""


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    """Función principal del script.
    
    Orquesta la lectura del CSV, filtrado, generación de HTML y guardado.
    """
    # Parsear argumentos
    parser = argparse.ArgumentParser(
        description="Generar newsletter HTML desde artículos de la FQ UNAM."
    )
    parser.add_argument(
        "--csv",
        help="Archivo CSV específico a procesar (default: resultados/articulos_FQ_UNAM_YYYY_MM.csv)"
    )
    parser.add_argument(
        "--revistas",
        help="Revistas a filtrar, separadas por coma (ej: 'JCTC,Accounts of chemical research')"
    )
    parser.add_argument(
        "--fecha",
        help="Fecha en formato YYYY-MM o 'YYYY MM' (default: mes anterior)"
    )
    parser.add_argument(
        "--salida",
        help="Archivo de salida (default: newsletter_YYYY_MM.html)"
    )
    args = parser.parse_args()
    
    # Determinar año y mes
    try:
        if args.fecha:
            año, mes = parsear_fecha(args.fecha)
        else:
            año, mes = obtener_mes_anterior()
    except ValueError as error:
        logger.error(f"❌ {error}")
        sys.exit(1)
    
    # Determinar ruta del CSV
    ruta_csv = args.csv
    if not ruta_csv:
        ruta_csv = os.path.join(
            config.DIRECTORIO_RESULTADOS,
            f"articulos_FQ_UNAM_{año}_{mes:02d}.csv"
        )
    
    # Verificar que el CSV existe
    if not os.path.exists(ruta_csv):
        logger.error(f"❌ No se encontró el archivo: {ruta_csv}")
        sys.exit(1)
    
    # Leer artículos
    articulos = leer_csv(ruta_csv)
    
    # Filtrar por revistas si se especifica
    if args.revistas:
        articulos = filtrar_por_revistas(articulos, args.revistas.split(","))
    
    # Verificar que hay artículos
    if not articulos:
        logger.warning("⚠️ No se encontraron artículos para generar el newsletter.")
        sys.exit(1)
    
    # Generar HTML
    generador = GeneradorHTML()
    contenido_html = generador.generar_html_completo(articulos, año, mes)
    
    # Determinar archivo de salida
    salida = args.salida or f"newsletter_{año}_{mes:02d}.html"
    
    # Guardar archivo
    with open(salida, "w", encoding="utf-8") as f:
        f.write(contenido_html)
    
    logger.info(
        f"✅ Newsletter generado ({len(articulos)} artículos): "
        f"{os.path.abspath(salida)}"
    )


if __name__ == "__main__":
    main()
