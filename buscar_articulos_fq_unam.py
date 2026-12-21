#!/usr/bin/env python3
"""Busca artículos mensuales de la Facultad de Química (UNAM) en PubMed, OpenAlex, CrossRef y ScienceDirect.

Este script automatiza la recolección de artículos científicos publicados por miembros
de la Facultad de Química de la UNAM, consolidando resultados de múltiples fuentes
académicas y eliminando duplicados.

Arquitectura:
    - Configuración centralizada en CONSTANTS
    - Cada proveedor (PubMed, OpenAlex, CrossRef) tiene su propia clase de búsqueda
    - Los artículos se representan como diccionarios con estructura consistente
    - Deduplicación basada en DOI
    - Salida en CSV para procesamiento posterior

Uso:
    python buscar_articulos_fq_unam.py          # Mes anterior
    python buscar_articulos_fq_unam.py 2026 9   # Septiembre 2026

Requisitos:
    pip install requests

Estructura de salida:
    CSV con columnas: fuente, titulo, autores, revista, fecha, doi, pmid, 
    resumen, openalex_id, graphical_abstract_url
"""

import argparse
import calendar
import csv
import glob
import logging
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote
from xml.etree import ElementTree as ET

import requests


# =============================================================================
# CONFIGURACIÓN CENTRALIZADA
# =============================================================================

class Config:
    """Configuración centralizada de la aplicación.
    
    Contiene todas las constantes, URLs de APIs y parámetros configurables
    en un solo lugar para facilitar el mantenimiento.
    """
    # --- Nombres de institución ---
    NOMBRE_INSTITUCION = "Universidad Nacional Autónoma de México"
    NOMBRE_FACULTAD = "Facultad de Química"
    NOMBRE_FACULTAD_ALT = "Facultad de Química"
    
    # --- URLs de APIs ---
    URL_PUBMED = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    URL_OPENALEX = "https://api.openalex.org"
    URL_CROSSREF = "https://api.crossref.org"
    URL_SCIENCEDIRECT = "https://api.elsevier.com/content/search/sciencedirect"
    URL_REPOSITORIO_UNAM = "https://repositorio.unam.mx"
    
    # --- Rutas de archivos ---
    DIRECTORIO_SALIDA = "resultados"
    PATRON_CSV_ANTERIOR = r"articulos_FQ_UNAM_(\d{4})_(\d{2})\\.csv$"
    
    # --- Campos del CSV ---
    CAMPOS_CSV = [
        "fuente",
        "titulo", 
        "autores",
        "revista",
        "fecha",
        "doi",
        "pmid",
        "resumen",
        "openalex_id",
        "graphical_abstract_url",
    ]
    
    # --- Parámetros de búsqueda ---
    MAX_RESULTADOS_PUBMED = 100
    MAX_RESULTADOS_OPENALEX = 200
    MAX_RESULTADOS_CROSSREF = 100
    MAX_RESULTADOS_SCIENCEDIRECT = 100
    TIMEOUT_PUBMED = 10  # segundos
    TIMEOUT_OPENALEX = 15  # segundos
    TIMEOUT_CROSSREF = 30  # segundos
    TIMEOUT_SCIENCEDIRECT = 30  # segundos
    MAX_RESUMEN_LENGTH = 500
    
    # --- API Key para ScienceDirect (opcional) ---
    # Obtén una API key gratuita en: https://dev.elsevier.com/
    # Descomenta y añade tu key si tienes una
    SCIENCEDIRECT_API_KEY = "cf02bab29076be787b380b342f8e0e7"  # "tu_api_key_aqui"
    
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
    """Representa un artículo científico con todos sus metadatos.
    
    Atributos:
        fuente: Origen de los datos (PubMed, OpenAlex, CrossRef)
        titulo: Título del artículo
        autores: Lista de autores separados por "; "
        revista: Nombre de la revista
        fecha: Fecha de publicación en formato legible
        doi: Identificador Digital de Objeto
        pmid: ID de PubMed (solo para artículos de PubMed)
        resumen: Resumen del artículo (truncado a MAX_RESUMEN_LENGTH)
        openalex_id: ID de OpenAlex (solo para artículos de OpenAlex)
        graphical_abstract_url: URL del graphical abstract (si disponible)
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
    
    def to_dict(self) -> Dict:
        """Convierte el artículo a diccionario para guardar en CSV."""
        return {
            "fuente": self.fuente,
            "titulo": self.titulo,
            "autores": self.autores,
            "revista": self.revista,
            "fecha": self.fecha,
            "doi": self.doi,
            "pmid": self.pmid,
            "resumen": self.resumen,
            "openalex_id": self.openalex_id,
            "graphical_abstract_url": self.graphical_abstract_url,
        }


# =============================================================================
# MAPEOS Y DATOS ESTÁTICOS
# =============================================================================

# Mapeo de nombres de meses de PubMed a números
MESES_PUBMED = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

# Códigos de revista ACS para construir URLs de graphical abstracts
# Formato: "nombre de revista en minúsculas": "código ACS"
MAPEO_REVISTA_CODIGO_ACS = {
    # Química Teórica y Computacional
    "journal of chemical theory and computation": "jctcce",
    "j. chem. theory comput.": "jctcce",
    
    # Química Orgánica
    "the journal of organic chemistry": "joceah",
    "j. org. chem.": "joceah",
    
    # Química Física
    "the journal of physical chemistry a": "jpcafh",
    "j. phys. chem. a": "jpcafh",
    "the journal of physical chemistry b": "jpcbfh",
    "j. phys. chem. b": "jpcbfh",
    "the journal of physical chemistry c": "jpccck",
    "j. phys. chem. c": "jpccck",
    "the journal of physical chemistry letters": "jpclcd",
    "j. phys. chem. lett.": "jpclcd",
    
    # Revistas generales ACS
    "acs omega": "acsodf",
    "acs nano": "acnano",
    "acs catalysis": "accacs",
    "acs sustainable chemistry & engineering": "asceeg",
    
    # Revistas de revisión
    "chemical reviews": "chreay",
    "accounts of chemical research": "achre4",
    
    # Analítica
    "analytical chemistry": "ancham",
    
    # Bioquímica
    "biochemistry": "bioche",
    "bioconjugate chemistry": "biconj",
    "biomacromolecules": "bomaf6",
    "chemical research in toxicology": "crtodx",
    
    # Materiales
    "chemistry of materials": "cmatex",
    
    # Cristalografía
    "crystengcomm": "crystengcomm",
    
    # Energía
    "energy & fuels": "efall",
    
    # Medio ambiente
    "environmental science & technology": "esthag",
    "environmental science & technology letters": "estlcu",
    
    # Inorgánica
    "inorganic chemistry": "inocaj",
    
    # Química de la Sociedad Americana
    "journal of the american chemical society": "jacsat",
    "j. am. chem. soc.": "jacsat",
    
    # Educación
    "journal of chemical education": "jceduw",
    
    # Informática Química
    "journal of chemical information and modeling": "jcimd2",
    
    # Química Médica
    "journal of medicinal chemistry": "jmcmar",
    
    # Productos Naturales
    "journal of natural products": "jnprdf",
    
    # Proteómica
    "journal of proteome research": "jprobs",
    
    # Langmuir
    "langmuir": "langd5",
    
    # Macromoléculas
    "macromolecules": "mamobx",
    
    # Farmacéutica Molecular
    "molecular pharmaceutics": "mpohap",
    
    # Nano Letters
    "nano letters": "nalfdr",
    
    # Organic Letters
    "organic letters": "orlef7",
    
    # Desarrollo de Procesos Orgánicos
    "organic process research & development": "oprdfg",
}


# =============================================================================
# FUNCIONES DE UTILIDAD
# =============================================================================

def obtener_mes_anterior() -> Tuple[int, int]:
    """Devuelve una tupla (año, mes) del mes anterior al actual.
    
    Ejemplo:
        Si hoy es 2026-03-15, devuelve (2026, 2)
        Si hoy es 2026-01-15, devuelve (2025, 12)
    
    Returns:
        Tuple[int, int]: Año y mes del mes anterior
    """
    ultimo_dia = datetime.now().replace(day=1) - timedelta(days=1)
    return ultimo_dia.year, ultimo_dia.month


def normalizar_doi(doi: str) -> str:
    """Normaliza un DOI a formato URL completo.
    
    Convierte:
        - "10.1234/abc" -> "https://doi.org/10.1234/abc"
        - "https://doi.org/10.1234/abc" -> "https://doi.org/10.1234/abc" (sin cambio)
        - "" -> ""
    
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


def truncar_resumen(resumen: str, max_length: int = config.MAX_RESUMEN_LENGTH) -> str:
    """Trunca un resumen a la longitud máxima especificada.
    
    Args:
        resumen: Texto del resumen
        max_length: Longitud máxima permitida (default: MAX_RESUMEN_LENGTH)
        
    Returns:
        str: Resumen truncado con "..." si excede max_length
    """
    if not resumen:
        return ""
    if len(resumen) <= max_length:
        return resumen
    return resumen[:max_length] + "..."


def obtener_url_graphical_abstract(doi: str, revista: str) -> str:
    """Construye una URL tentativa de graphical abstract para revistas ACS.
    
    NOTA: Esta función NO valida si la URL existe. Solo construye la URL
    basada en el patrón conocido de ACS Silverchair.
    
    Args:
        doi: DOI del artículo
        revista: Nombre de la revista
        
    Returns:
        str: URL del graphical abstract, o cadena vacía si no aplica
    """
    # Solo funciona para DOIs de ACS (10.1021)
    if not doi or not revista or "10.1021" not in doi:
        return ""
    
    # Normalizar el nombre de la revista para buscar en el mapeo
    revista_norm = revista.strip().lower()
    
    # Buscar el código ACS para esta revista
    codigo = next(
        (c for patron, c in MAPEO_REVISTA_CODIGO_ACS.items() 
         if patron in revista_norm),
        ""
    )
    
    if not codigo:
        return ""
    
    # Limpiar el DOI para usarlo en la URL
    doi_limpio = doi.strip()
    doi_url = doi_limpio.replace("/", "_")
    
    # Construir la URL según el formato del DOI
    if "/" not in doi_limpio:
        # DOI sin slash (ej: 10.1021/xxxxx)
        return (
            f"https://acs.silverchair-cdn.com/acs/content_public/journal/"
            f"{codigo}/1/1/{doi_url}/1/m_{codigo[:2]}0001_0001.png"
        )
    
    # DOI con slash (ej: 10.1021/acs.joc.3c01234)
    sufijo = doi_limpio.split("/")[-1].replace(".", "").replace("acs", "")
    return (
        f"https://acs.silverchair-cdn.com/acs/content_public/journal/"
        f"{codigo}/pap/{doi_url}/1/m_{codigo[:2]}{sufijo}_0002.png"
    )


# =============================================================================
# FUNCIONES DE PARSEO DE FECHAS (PUBMED)
# =============================================================================

def parsear_mes_pubmed(texto: str) -> Optional[int]:
    """Convierte un mes de PubMed a entero (1-12).
    
    Acepta formatos:
        - "Jan", "January", "jan", "JAN" -> 1
        - "01", "1" -> 1
        - "Feb", "February", "feb" -> 2
        - etc.
    
    Args:
        texto: Texto del mes
        
    Returns:
        Optional[int]: Número de mes (1-12) o None si no se puede parsear
    """
    if not texto:
        return None
    
    limpio = texto.strip().lower()
    
    # Intentar como número
    if limpio.isdigit():
        mes = int(limpio)
        return mes if 1 <= mes <= 12 else None
    
    # Intentar como abreviatura de 3 letras
    return MESES_PUBMED.get(limpio[:3])


def extraer_fecha_pubmed(elem) -> Tuple[Optional[int], Optional[int], str]:
    """Extrae fecha (año, mes) y texto de un nodo XML de PubMed.
    
    Busca en los tags: Year, Month, Day, Season, MedlineDate
    
    Args:
        elem: Elemento XML <PubDate> o <ArticleDate>
        
    Returns:
        Tuple[Optional[int], Optional[int], str]:
            - año (int o None)
            - mes (int o None)
            - texto de la fecha (str)
    """
    if elem is None:
        return None, None, ""
    
    # Extraer partes de la fecha
    partes = []
    año_txt = (elem.findtext("Year") or "").strip()
    año = int(año_txt) if año_txt.isdigit() else None
    mes = parsear_mes_pubmed(elem.findtext("Month"))
    
    # Agregar partes a la lista para el texto
    for tag in ("Year", "Month", "Day"):
        valor = elem.findtext(tag)
        if valor and valor.strip():
            partes.append(valor.strip())
    
    # Respaldo para <Season> (ej. "Nov-Dec") y <MedlineDate> (ej. "2026 Jan-Feb")
    for tag in ("Season", "MedlineDate"):
        if año is not None and mes is not None:
            break
        
        raw = (elem.findtext(tag) or "").strip()
        if not raw:
            continue
        
        if tag == "Season" or not partes:
            partes.append(raw)
        
        # Extraer año de Season o MedlineDate
        if año is None:
            m_año = re.search(r"\b(\d{4})\b", raw)
            año = int(m_año.group(1)) if m_año else None
        
        # Extraer mes de Season o MedlineDate
        if mes is None:
            m_mes = re.search(r"\b([A-Za-z]{3,9})\b", raw)
            mes = parsear_mes_pubmed(m_mes.group(1)) if m_mes else None
    
    # Construir texto de la fecha
    fecha_txt = "-".join(partes) if partes else ""
    
    return año, mes, fecha_txt


def obtener_fecha_canonica_pubmed(articulo_xml) -> Tuple[Optional[Tuple[int, int]], str]:
    """Obtiene la fecha canónica de un artículo de PubMed.
    
    Prioridad:
        1. PubDate (con año y mes)
        2. ArticleDate electrónica (con año y mes)
        3. PubDate (solo año) -> se asume enero
    
    Args:
        articulo_xml: Elemento XML <PubmedArticle>
        
    Returns:
        Tuple[Optional[Tuple[int, int]], str]:
            - Tupla (año, mes) o None
            - Texto de la fecha
    """
    # Buscar en PubDate
    pub_año, pub_mes, pub_txt = extraer_fecha_pubmed(
        articulo_xml.find(".//PubDate")
    )
    
    # Buscar en ArticleDate electrónica
    elec_año, elec_mes, elec_txt = extraer_fecha_pubmed(
        articulo_xml.find('.//ArticleDate[@DateType="Electronic"]')
    )
    
    # Prioridad 1: PubDate con año y mes
    if pub_año and pub_mes:
        return (pub_año, pub_mes), pub_txt
    
    # Prioridad 2: ArticleDate electrónica con año y mes
    if elec_año and elec_mes:
        return (elec_año, elec_mes), elec_txt
    
    # Prioridad 3: PubDate con solo año (asumir enero)
    if pub_año:
        return (pub_año, 1), pub_txt
    
    # No se encontró fecha válida
    return None, pub_txt or elec_txt


# =============================================================================
# FUNCIONES DE EXTRACCIÓN DE DATOS (PUBMED)
# =============================================================================

def extraer_autores_pubmed(articulo_xml: ET.Element) -> str:
    """Extrae la lista de autores de un artículo XML de PubMed.
    
    Formato: "Nombre Apellido; Nombre Apellido; ..."
    
    Args:
        articulo_xml: Elemento XML <PubmedArticle>
        
    Returns:
        str: Autores formateados, o "Sin autores" si no hay
    """
    autores = []
    for autor_elem in articulo_xml.findall(".//Author"):
        apellido = autor_elem.findtext("LastName")
        if not apellido:
            continue
        nombre = autor_elem.findtext("ForeName")
        autores.append(f"{nombre} {apellido}" if nombre else apellido)
    
    return "; ".join(autores) if autores else "Sin autores"


def extraer_doi_pubmed(articulo_xml: ET.Element) -> str:
    """Extrae el DOI de un artículo XML de PubMed.
    
    Args:
        articulo_xml: Elemento XML <PubmedArticle>
        
    Returns:
        str: DOI normalizado, o cadena vacía
    """
    doi_raw = (articulo_xml.findtext(".//ELocationID[@EIdType='doi']") or "").strip()
    return normalizar_doi(doi_raw)


def extraer_revista_pubmed(articulo_xml: ET.Element) -> str:
    """Extrae el nombre de la revista de un artículo XML de PubMed.
    
    Args:
        articulo_xml: Elemento XML <PubmedArticle>
        
    Returns:
        str: Nombre de la revista
    """
    return (articulo_xml.findtext(".//Title") or "").strip()


def extraer_titulo_pubmed(articulo_xml: ET.Element) -> str:
    """Extrae el título de un artículo XML de PubMed.
    
    Args:
        articulo_xml: Elemento XML <PubmedArticle>
        
    Returns:
        str: Título del artículo
    """
    return (articulo_xml.findtext(".//ArticleTitle") or "").strip()


def extraer_pmid(articulo_xml: ET.Element) -> str:
    """Extrae el PMID de un artículo XML de PubMed.
    
    Args:
        articulo_xml: Elemento XML <PubmedArticle>
        
    Returns:
        str: PMID
    """
    return (articulo_xml.findtext(".//PMID") or "").strip()


def extraer_resumen_pubmed(articulo_xml: ET.Element) -> str:
    """Extrae el resumen de un artículo XML de PubMed.
    
    Args:
        articulo_xml: Elemento XML <PubmedArticle>
        
    Returns:
        str: Resumen del artículo
    """
    return (articulo_xml.findtext(".//AbstractText") or "").strip()


# =============================================================================
# PROVEEDORES DE BÚSQUEDA
# =============================================================================

class ProveedorBusqueda:
    """Clase base para proveedores de búsqueda de artículos.
    
    Define la interfaz común que todos los proveedores deben implementar.
    """
    
    def __init__(self, nombre: str):
        """Inicializa el proveedor.
        
        Args:
            nombre: Nombre del proveedor (para logging)
        """
        self.nombre = nombre
    
    def buscar(self, año: int, mes: int) -> List[Articulo]:
        """Busca artículos para el año y mes especificados.
        
        Args:
            año: Año de búsqueda
            mes: Mes de búsqueda (1-12)
            
        Returns:
            List[Articulo]: Lista de artículos encontrados
        """
        raise NotImplementedError("Cada proveedor debe implementar buscar()")
    
    def _log_info(self, mensaje: str):
        """Registra un mensaje de información."""
        logger.info(f"[{self.nombre}] {mensaje}")
    
    def _log_error(self, mensaje: str):
        """Registra un mensaje de error."""
        logger.error(f"[{self.nombre}] {mensaje}")
    
    def _log_warning(self, mensaje: str):
        """Registra un mensaje de advertencia."""
        logger.warning(f"[{self.nombre}] {mensaje}")


class PubMedProveedor(ProveedorBusqueda):
    """Proveedor de búsqueda para PubMed.
    
    Utiliza la API E-utilities de NCBI para buscar artículos de la FQ UNAM.
    """
    
    def __init__(self):
        super().__init__("PubMed")
        self.base_url = config.URL_PUBMED
    
    def formatear_rango_fechas(self, año: int, mes: int) -> str:
        """Formatea un rango de fechas para la consulta de PubMed.
        
        Formato: YYYY/MM/01[Date - Publication]:YYYY/MM/DD[Date - Publication]
        
        Args:
            año: Año
            mes: Mes (1-12)
            
        Returns:
            str: Rango de fechas formateado
        """
        ultimo_dia = calendar.monthrange(año, mes)[1]
        return (
            f"{año}/{mes:02d}/01[Date - Publication]:"
            f"{año}/{mes:02d}/{ultimo_dia:02d}[Date - Publication]"
        )
    
    def buscar(self, año: int, mes: int) -> List[Articulo]:
        """Busca artículos en PubMed para el año y mes especificados.
        
        Args:
            año: Año de búsqueda
            mes: Mes de búsqueda (1-12)
            
        Returns:
            List[Articulo]: Lista de artículos encontrados
        """
        self._log_info(f"Buscando artículos para {año}-{mes:02d}...")
        
        articulos = []
        omitidos = 0
        
        try:
            # Paso 1: Buscar IDs de artículos
            termino = (
                f'"{config.NOMBRE_FACULTAD}" AND '
                f'"{config.NOMBRE_INSTITUCION}" AND '
                f'{self.formatear_rango_fechas(año, mes)}'
            )
            
            search_url = (
                f"{self.base_url}esearch.fcgi?"
                f"db=pubmed&term={quote(termino)}"
                f"&retmax={config.MAX_RESULTADOS_PUBMED}"
                f"&retmode=json"
            )
            
            logger.debug(f"URL de búsqueda: {search_url}")
            resp = requests.get(search_url, timeout=config.TIMEOUT_PUBMED)
            resp.raise_for_status()
            
            ids = resp.json().get("esearchresult", {}).get("idlist", [])
            
            if not ids:
                self._log_info("No se encontraron artículos para este período.")
                return []
            
            self._log_info(f"Encontrados {len(ids)} IDs de artículos.")
            
            # Paso 2: Obtener detalles de los artículos
            fetch_url = (
                f"{self.base_url}efetch.fcgi?"
                f"db=pubmed&id={','.join(ids)}"
                f"&retmode=xml"
            )
            
            logger.debug(f"URL de obtención: {fetch_url}")
            resp = requests.get(fetch_url, timeout=config.TIMEOUT_PUBMED)
            resp.raise_for_status()
            
            root = ET.fromstring(resp.text)
            
            # Paso 3: Procesar cada artículo
            for art_xml in root.findall(".//PubmedArticle"):
                # Validar fecha canónica
                fecha_canon, fecha_txt = obtener_fecha_canonica_pubmed(art_xml)
                
                if fecha_canon is not None and fecha_canon != (año, mes):
                    omitidos += 1
                    continue
                
                # Extraer datos
                doi = extraer_doi_pubmed(art_xml)
                revista = extraer_revista_pubmed(art_xml)
                
                articulo = Articulo(
                    fuente="PubMed",
                    titulo=extraer_titulo_pubmed(art_xml),
                    autores=extraer_autores_pubmed(art_xml),
                    revista=revista,
                    fecha=fecha_txt,
                    doi=doi,
                    pmid=extraer_pmid(art_xml),
                    resumen=truncar_resumen(extraer_resumen_pubmed(art_xml)),
                    graphical_abstract_url=obtener_url_graphical_abstract(doi, revista),
                )
                articulos.append(articulo)
            
            if omitidos:
                self._log_info(
                    f"Se omitieron {omitidos} artículos cuya fecha canónica "
                    f"no corresponde a {año}-{mes:02d}."
                )
            
            self._log_info(f"Encontrados {len(articulos)} artículos.")
            
        except requests.RequestException as error:
            self._log_error(f"Error en la conexión: {error}")
        except ET.ParseError as error:
            self._log_error(f"Error al parsear XML: {error}")
        except Exception as error:
            self._log_error(f"Error inesperado: {error}")
        
        return articulos


class OpenAlexProveedor(ProveedorBusqueda):
    """Proveedor de búsqueda para OpenAlex.
    
    Utiliza la API de OpenAlex para buscar artículos de la FQ UNAM.
    """
    
    def __init__(self):
        super().__init__("OpenAlex")
        self.base_url = config.URL_OPENALEX
    
    def _es_del_mes(self, fecha_str: str, año: int, mes: int) -> bool:
        """Verifica si una fecha en formato YYYY-MM corresponde al año y mes.
        
        Args:
            fecha_str: Fecha en formato "YYYY-MM" o "YYYY"
            año: Año a comparar
            mes: Mes a comparar
            
        Returns:
            bool: True si la fecha corresponde al año y mes
        """
        if not fecha_str:
            return True
        
        try:
            partes = fecha_str.split("-")
            return int(partes[0]) == año and (len(partes) < 2 or int(partes[1]) == mes)
        except (ValueError, IndexError):
            return True
    
    def _es_de_fq(self, trabajo: Dict) -> bool:
        """Verifica si un trabajo de OpenAlex es de la Facultad de Química.
        
        Args:
            trabajo: Diccionario con datos del trabajo
            
        Returns:
            bool: True si el trabajo es de la FQ
        """
        for autoria in trabajo.get("authorships", []):
            for inst in autoria.get("institutions", []):
                nombre = inst.get("display_name", "").lower()
                if "facultad de quimica" in nombre or "facultad de química" in nombre:
                    return True
        return False
    
    def _obtener_id_unam(self) -> Optional[str]:
        """Obtiene el ID de la UNAM en OpenAlex.
        
        Returns:
            Optional[str]: ID de la UNAM, o None si no se encuentra
        """
        try:
            resp = requests.get(
                f"{self.base_url}/institutions",
                params={
                    "filter": f"display_name.search:{config.NOMBRE_INSTITUCION}",
                    "per-page": 10
                },
                timeout=config.TIMEOUT_OPENALEX
            )
            resp.raise_for_status()
            
            for inst in resp.json().get("results", []):
                display_name = inst.get("display_name", "").lower()
                if "unam" in display_name or config.NOMBRE_INSTITUCION.lower() in display_name:
                    # Extraer el ID de la URL
                    return inst["id"].split("openalex.org/")[-1]
            
            return None
            
        except requests.RequestException as error:
            self._log_error(f"Error al obtener ID de UNAM: {error}")
            return None
    
    def buscar(self, año: int, mes: int) -> List[Articulo]:
        """Busca artículos en OpenAlex para el año y mes especificados.
        
        Args:
            año: Año de búsqueda
            mes: Mes de búsqueda (1-12)
            
        Returns:
            List[Articulo]: Lista de artículos encontrados
        """
        self._log_info(f"Buscando artículos para {año}-{mes:02d}...")
        
        articulos = []
        
        try:
            # Obtener ID de la UNAM
            id_unam = self._obtener_id_unam()
            
            # Construir parámetros de búsqueda
            if id_unam:
                params = {
                    "filter": f"institutions.id:{id_unam},publication_year:{año}",
                    "per-page": config.MAX_RESULTADOS_OPENALEX
                }
            else:
                params = {
                    "filter": f"publication_year:{año}",
                    "search": (
                        f'"{config.NOMBRE_FACULTAD}" AND '
                        f'"{config.NOMBRE_INSTITUCION}"'
                    ),
                    "per-page": config.MAX_RESULTADOS_OPENALEX
                }
            
            resp = requests.get(
                f"{self.base_url}/works",
                params=params,
                timeout=config.TIMEOUT_OPENALEX
            )
            resp.raise_for_status()
            
            # Procesar resultados
            for trabajo in resp.json().get("results", []):
                fecha = trabajo.get("publication_date", "")
                
                # Filtrar por mes y conexión con FQ
                if not self._es_del_mes(fecha, año, mes) or not self._es_de_fq(trabajo):
                    continue
                
                # Extraer autores
                autores = [
                    a["author"]["display_name"]
                    for a in trabajo.get("authorships", [])
                    if a.get("author", {}).get("display_name")
                ]
                
                # Extraer revista
                revista = (
                    trabajo.get("primary_location", {})
                    .get("source", {})
                    .get("display_name", "Sin revista")
                )
                
                # Extraer DOI
                doi_raw = trabajo.get("doi") or ""
                doi = normalizar_doi(doi_raw)
                
                # Extraer resumen
                resumen = truncar_resumen(trabajo.get("abstract") or "")
                
                articulo = Articulo(
                    fuente="OpenAlex",
                    titulo=trabajo.get("title", "Sin título"),
                    autores="; ".join(autores) if autores else "Sin autores",
                    revista=revista,
                    fecha=fecha or "Sin fecha",
                    doi=doi,
                    openalex_id=trabajo.get("id", ""),
                    resumen=resumen,
                    graphical_abstract_url=obtener_url_graphical_abstract(doi, revista),
                )
                articulos.append(articulo)
            
            self._log_info(f"Encontrados {len(articulos)} artículos.")
            
        except requests.RequestException as error:
            self._log_error(f"Error en la conexión: {error}")
        except Exception as error:
            self._log_error(f"Error inesperado: {error}")
        
        return articulos


class CrossRefProveedor(ProveedorBusqueda):
    """Proveedor de búsqueda para CrossRef.
    
    Utiliza la API de CrossRef para buscar artículos de la FQ UNAM.
    """
    
    def __init__(self):
        super().__init__("CrossRef")
        self.base_url = config.URL_CROSSREF
    
    def _construir_parametros(self, año: int) -> Dict:
        """Construye los parámetros de consulta para CrossRef.
        
        Args:
            año: Año de búsqueda
            
        Returns:
            Dict: Parámetros para la consulta
        """
        return {
            "query.bibliographic": (
                f'"{config.NOMBRE_FACULTAD}" OR '
                f'"{config.NOMBRE_INSTITUCION}"'
            ),
            "filter": f"from-pub-date:{año},until-pub-date:{año}",
            "rows": config.MAX_RESULTADOS_CROSSREF,
            "sort": "published",
            "order": "asc",
        }
    
    def _extraer_fecha(self, item: Dict) -> Optional[Tuple[int, int]]:
        """Extrae año y mes de publicación de un artículo de CrossRef.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            Optional[Tuple[int, int]]: Tupla (año, mes) o None
        """
        published = item.get("published", {}).get("date-parts", [[]])[0]
        if not published:
            return None
        
        pub_year = published[0] if len(published) > 0 else None
        pub_month = published[1] if len(published) > 1 else 1
        
        if pub_year is None:
            return None
        
        return pub_year, pub_month
    
    def _extraer_autores(self, item: Dict) -> str:
        """Extrae la lista de autores de un artículo de CrossRef.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Autores formateados
        """
        autores = []
        for author in item.get("author", []):
            nombre = author.get("given", "") + " " + author.get("family", "")
            autores.append(nombre.strip())
        return "; ".join(autores) if autores else "Sin autores"
    
    def _extraer_revista(self, item: Dict) -> str:
        """Extrae el nombre de la revista de un artículo de CrossRef.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Nombre de la revista
        """
        container_title = item.get("container-title", ["Sin revista"])
        return container_title[0] if isinstance(container_title, list) else container_title
    
    def _extraer_titulo(self, item: Dict) -> str:
        """Extrae el título de un artículo de CrossRef.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Título del artículo
        """
        title = item.get("title", ["Sin título"])
        return title[0] if isinstance(title, list) else title
    
    def _extraer_resumen(self, item: Dict) -> str:
        """Extrae el resumen de un artículo de CrossRef.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Resumen del artículo
        """
        abstract = item.get("abstract", "") or ""
        return truncar_resumen(abstract)
    
    def _extraer_fecha_str(self, item: Dict) -> str:
        """Extrae la fecha como string de un artículo de CrossRef.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Fecha formateada
        """
        published = item.get("published", {}).get("date-parts", [[]])[0]
        if not published:
            return "Sin fecha"
        
        if len(published) >= 3:
            return "-".join(str(p) for p in published[:3])
        return str(published[0])
    
    def buscar(self, año: int, mes: int) -> List[Articulo]:
        """Busca artículos en CrossRef para el año y mes especificados.
        
        Args:
            año: Año de búsqueda
            mes: Mes de búsqueda (1-12)
            
        Returns:
            List[Articulo]: Lista de artículos encontrados
        """
        self._log_info(f"Buscando artículos para {año}-{mes:02d}...")
        
        articulos = []
        
        try:
            params = self._construir_parametros(año)
            
            resp = requests.get(
                f"{self.base_url}/works",
                params=params,
                timeout=config.TIMEOUT_CROSSREF
            )
            resp.raise_for_status()
            
            data = resp.json()
            
            # Procesar cada artículo
            for item in data.get("message", {}).get("items", []):
                # Filtrar por año y mes
                fecha = self._extraer_fecha(item)
                if fecha is None or fecha[0] != año or fecha[1] != mes:
                    continue
                
                # Extraer DOI
                doi_raw = item.get("DOI", "")
                doi = normalizar_doi(doi_raw)
                
                # Extraer revista
                revista = self._extraer_revista(item)
                
                articulo = Articulo(
                    fuente="CrossRef",
                    titulo=self._extraer_titulo(item),
                    autores=self._extraer_autores(item),
                    revista=revista,
                    fecha=self._extraer_fecha_str(item),
                    doi=doi,
                    resumen=self._extraer_resumen(item),
                    graphical_abstract_url=obtener_url_graphical_abstract(doi, revista),
                )
                articulos.append(articulo)
            
            self._log_info(f"Encontrados {len(articulos)} artículos.")
            
        except requests.RequestException as error:
            self._log_error(f"Error en la conexión: {error}")
        except Exception as error:
            self._log_error(f"Error inesperado: {error}")
        
        return articulos


# =============================================================================
# PROVEEDOR SCIENCEDIRECT
# =============================================================================

class ScienceDirectProveedor(ProveedorBusqueda):
    """Proveedor de búsqueda para ScienceDirect (Elsevier).
    
    Utiliza la API de Elsevier ScienceDirect para buscar artículos de la FQ UNAM.
    
    NOTA: Requiere una API key de Elsevier (gratuita para uso no comercial).
    Obtén tu API key en: https://dev.elsevier.com/
    
    Si no se configura una API key, el proveedor mostrará un mensaje de error
    pero no bloqueará la ejecución del script.
    """
    
    def __init__(self):
        super().__init__("ScienceDirect")
        self.base_url = config.URL_SCIENCEDIRECT
        self.api_key = config.SCIENCEDIRECT_API_KEY
    
    def _tiene_api_key(self) -> bool:
        """Verifica si hay una API key configurada.
        
        Returns:
            bool: True si hay API key configurada
        """
        return self.api_key is not None and self.api_key.strip()
    
    def _construir_headers(self) -> Dict:
        """Construye los headers para la API de ScienceDirect.
        
        Returns:
            Dict: Headers HTTP
        """
        headers = {
            "Accept": "application/json",
        }
        if self.api_key:
            headers["X-ELS-APIKey"] = self.api_key
        return headers
    
    def _construir_parametros(self, año: int, mes: int) -> Dict:
        """Construye los parámetros de consulta para ScienceDirect.
        
        Args:
            año: Año de búsqueda
            mes: Mes de búsqueda (1-12)
            
        Returns:
            Dict: Parámetros para la consulta
        """
        # Formatear la fecha como YYYY-MM-DD para el rango
        # ScienceDirect API usa pubDate para filtrar por fecha
        fecha_desde = f"{año}-{mes:02d}-01"
        fecha_hasta = f"{año}-{mes:02d}-{calendar.monthrange(año, mes)[1]}"
        
        # Construir la consulta
        # Buscar por institución y facultad en el texto completo
        # ScienceDirect API usa búsqueda de texto libre
        query = (
            f'"{config.NOMBRE_INSTITUCION}" OR '
            f'"{config.NOMBRE_FACULTAD}" OR '
            f'"{config.NOMBRE_FACULTAD_ALT}"'
        )
        
        return {
            "query": query,
            "pubDate": f"{fecha_desde},{fecha_hasta}",
            "count": config.MAX_RESULTADOS_SCIENCEDIRECT,
            "start": 0,
            "field": "title,abstract,authors,affiliations",  # Buscar en estos campos
        }
    
    def _extraer_fecha_publicacion(self, item: Dict) -> Optional[Tuple[int, int]]:
        """Extrae año y mes de publicación de un artículo de ScienceDirect.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            Optional[Tuple[int, int]]: Tupla (año, mes) o None
        """
        # Intentar extraer de diferentes campos de fecha
        for campo in ["prism:publicationDate", "dc:date", "publicationDate", "coverageStartDate"]:
            if campo in item:
                fecha_str = str(item[campo])
                try:
                    # Formato: YYYY-MM-DD, YYYY-MM, o YYYY
                    partes = fecha_str.split("-")
                    if len(partes) >= 2:
                        año = int(partes[0])
                        mes = int(partes[1])
                        return año, mes
                    elif len(partes) == 1 and partes[0].isdigit():
                        return int(partes[0]), 1
                except (ValueError, IndexError):
                    continue
        return None
    
    def _extraer_autores(self, item: Dict) -> str:
        """Extrae la lista de autores de un artículo de ScienceDirect.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Autores formateados
        """
        autores = []
        
        # Intentar extraer de diferentes campos de autores
        for campo in ["dc:creator", "prism:author", "authors", "creators"]:
            if campo in item:
                authors_data = item[campo]
                if isinstance(authors_data, str):
                    # Si es un string simple
                    autores.append(authors_data)
                elif isinstance(authors_data, list):
                    for author in authors_data:
                        if isinstance(author, str):
                            # Formato: "Apellido, Nombre" o "Nombre Apellido"
                            nombre = author.strip()
                            if "," in nombre:
                                partes = [p.strip() for p in nombre.split(",")]
                                nombre = " ".join(reversed(partes))
                            autores.append(nombre)
                        elif isinstance(author, dict):
                            # Formato: {"name": "..."} o {"givenName": ..., "surname": ...}
                            if "name" in author:
                                nombre = author["name"].strip()
                                if "," in nombre:
                                    partes = [p.strip() for p in nombre.split(",")]
                                    nombre = " ".join(reversed(partes))
                                autores.append(nombre)
                            elif "givenName" in author or "surname" in author:
                                nombre = " ".join([
                                    author.get("givenName", ""),
                                    author.get("surname", "")
                                ]).strip()
                                if nombre:
                                    autores.append(nombre)
        
        return "; ".join(autores) if autores else "Sin autores"
    
    def _extraer_revista(self, item: Dict) -> str:
        """Extrae el nombre de la revista de un artículo de ScienceDirect.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Nombre de la revista
        """
        # Intentar extraer de diferentes campos de revista
        for campo in ["prism:publicationName", "dc:source", "publicationName", "sourceTitle", "journalTitle"]:
            if campo in item:
                revista = item[campo]
                if isinstance(revista, list):
                    return revista[0] if revista else "Sin revista"
                return str(revista) if revista else "Sin revista"
        return "Sin revista"
    
    def _extraer_titulo(self, item: Dict) -> str:
        """Extrae el título de un artículo de ScienceDirect.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Título del artículo
        """
        for campo in ["dc:title", "prism:title", "title", "articleTitle"]:
            if campo in item:
                titulo = item[campo]
                if isinstance(titulo, list):
                    return titulo[0] if titulo else "Sin título"
                return str(titulo) if titulo else "Sin título"
        return "Sin título"
    
    def _extraer_doi(self, item: Dict) -> str:
        """Extrae el DOI de un artículo de ScienceDirect.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: DOI normalizado
        """
        for campo in ["prism:doi", "dc:identifier", "doi", "articleIdentifier"]:
            if campo in item:
                valor = item[campo]
                if isinstance(valor, list):
                    # Buscar el DOI en la lista
                    for v in valor:
                        if isinstance(v, dict):
                            if v.get("type") == "doi":
                                return normalizar_doi(v.get("value", ""))
                            elif "doi" in v:
                                return normalizar_doi(v["doi"])
                        elif isinstance(v, str):
                            if v.startswith("10.") or v.startswith("doi:"):
                                return normalizar_doi(v)
                elif isinstance(valor, str):
                    if valor.startswith("10.") or valor.startswith("doi:"):
                        return normalizar_doi(valor)
        return ""
    
    def _extraer_resumen(self, item: Dict) -> str:
        """Extrae el resumen de un artículo de ScienceDirect.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Resumen del artículo
        """
        for campo in ["dc:description", "prism:description", "description", "abstract"]:
            if campo in item:
                resumen = item[campo]
                if isinstance(resumen, list):
                    return truncar_resumen(resumen[0] if resumen else "")
                return truncar_resumen(str(resumen) if resumen else "")
        return ""
    
    def _extraer_fecha_str(self, item: Dict) -> str:
        """Extrae la fecha como string de un artículo de ScienceDirect.
        
        Args:
            item: Diccionario con datos del artículo
            
        Returns:
            str: Fecha formateada
        """
        for campo in ["prism:publicationDate", "dc:date", "publicationDate", "coverageStartDate"]:
            if campo in item:
                fecha_str = str(item[campo])
                # Formato: YYYY-MM-DD, YYYY-MM, o YYYY
                partes = fecha_str.split("-")
                if len(partes) >= 3:
                    return "-".join(partes[:3])
                elif len(partes) == 2:
                    return "-".join(partes)
                return fecha_str
        return "Sin fecha"
    
    def buscar(self, año: int, mes: int) -> List[Articulo]:
        """Busca artículos en ScienceDirect para el año y mes especificados.
        
        Args:
            año: Año de búsqueda
            mes: Mes de búsqueda (1-12)
            
        Returns:
            List[Articulo]: Lista de artículos encontrados
        """
        self._log_info(f"Buscando artículos para {año}-{mes:02d}...")
        
        # Verificar si hay API key
        if not self._tiene_api_key():
            self._log_warning(
                "No se encontró API key para ScienceDirect. "
                "Obtén una API key gratuita en: https://dev.elsevier.com/ "
                "y configúrala en config.SCIENCEDIRECT_API_KEY"
            )
            return []
        
        articulos = []
        
        try:
            params = self._construir_parametros(año, mes)
            headers = self._construir_headers()
            
            resp = requests.get(
                self.base_url,
                params=params,
                headers=headers,
                timeout=config.TIMEOUT_SCIENCEDIRECT
            )
            
            # Verificar si hubo error por falta de API key
            if resp.status_code == 401:
                self._log_error(
                    "Error de autenticación: API key no válida o expirada. "
                    "Verifica tu API key en config.SCIENCEDIRECT_API_KEY"
                )
                return []
            
            resp.raise_for_status()
            
            data = resp.json()
            
            # Procesar cada artículo
            # La API de ScienceDirect puede devolver resultados en diferentes formatos
            entries = []
            
            # Formato 1: search-results -> entry
            if "search-results" in data and isinstance(data["search-results"], dict):
                entries = data["search-results"].get("entry", [])
            # Formato 2: lista directa
            elif isinstance(data, list):
                entries = data
            # Formato 3: results -> entry
            elif "results" in data and isinstance(data["results"], dict):
                entries = data["results"].get("entry", [])
            
            for item in entries:
                # Filtrar por año y mes
                fecha = self._extraer_fecha_publicacion(item)
                if fecha is None or fecha[0] != año or fecha[1] != mes:
                    continue
                
                # Extraer DOI
                doi = self._extraer_doi(item)
                
                # Extraer revista
                revista = self._extraer_revista(item)
                
                articulo = Articulo(
                    fuente="ScienceDirect",
                    titulo=self._extraer_titulo(item),
                    autores=self._extraer_autores(item),
                    revista=revista,
                    fecha=self._extraer_fecha_str(item),
                    doi=doi,
                    resumen=self._extraer_resumen(item),
                    graphical_abstract_url=obtener_url_graphical_abstract(doi, revista),
                )
                articulos.append(articulo)
            
            self._log_info(f"Encontrados {len(articulos)} artículos.")
            
        except requests.RequestException as error:
            self._log_error(f"Error en la conexión: {error}")
        except Exception as error:
            self._log_error(f"Error inesperado: {error}")
        
        return articulos


# =============================================================================
# GESTIÓN DE ARTÍCULOS
# =============================================================================

class GestorArticulos:
    """Gestiona la colección de artículos encontrados.
    
    Proporciona métodos para:
    - Cargar artículos de meses anteriores
    - Eliminar duplicados
    - Guardar en CSV
    - Mostrar resultados
    """
    
    def __init__(self):
        """Inicializa el gestor de artículos."""
        self.articulos = []
    
    def cargar_dois_meses_anteriores(self, año: int, mes: int) -> set:
        """Carga los DOIs de meses anteriores para deduplicación.
        
        Args:
            año: Año actual
            mes: Mes actual
            
        Returns:
            set: Conjunto de DOIs de meses anteriores
        """
        dois = set()
        
        for ruta in glob.glob(
            os.path.join(config.DIRECTORIO_SALIDA, "articulos_FQ_UNAM_*.csv")
        ):
            # Extraer año y mes del nombre del archivo
            basename = os.path.basename(ruta)
            match = re.match(config.PATRON_CSV_ANTERIOR, basename)
            
            if not match:
                continue
            
            file_año = int(match.group(1))
            file_mes = int(match.group(2))
            
            # Solo considerar meses estrictamente anteriores
            if (file_año, file_mes) >= (año, mes):
                continue
            
            try:
                with open(ruta, encoding="utf-8") as f:
                    for fila in csv.DictReader(f):
                        doi = (fila.get("doi") or "").strip().lower()
                        if doi:
                            dois.add(doi)
            except OSError as error:
                logger.warning(
                    f"No se pudo leer {ruta} para deduplicación: {error}"
                )
        
        return dois
    
    def eliminar_duplicados(
        self, 
        articulos: List[Articulo], 
        dois_previos: Optional[set] = None
    ) -> Tuple[List[Articulo], int, int]:
        """Elimina artículos duplicados por DOI.
        
        Args:
            articulos: Lista de artículos a deduplicar
            dois_previos: Conjunto de DOIs de meses anteriores
            
        Returns:
            Tuple[List[Articulo], int, int]:
                - Lista de artículos únicos
                - Número de duplicados del mes actual
                - Número de duplicados de meses anteriores
        """
        previos = dois_previos or set()
        vistos = set(previos)
        unicos = []
        dup_mes = 0
        dup_prev = 0
        
        for articulo in articulos:
            doi = articulo.doi.strip().lower() if articulo.doi else ""
            
            if doi and doi in vistos:
                if doi in previos:
                    dup_prev += 1
                else:
                    dup_mes += 1
                continue
            
            if doi:
                vistos.add(doi)
            
            unicos.append(articulo)
        
        return unicos, dup_mes, dup_prev
    
    def guardar_csv(self, articulos: List[Articulo], año: int, mes: int) -> str:
        """Guarda los artículos en un archivo CSV.
        
        Args:
            articulos: Lista de artículos a guardar
            año: Año
            mes: Mes
            
        Returns:
            str: Ruta del archivo guardado
        """
        ruta = os.path.join(
            config.DIRECTORIO_SALIDA,
            f"articulos_FQ_UNAM_{año}_{mes:02d}.csv"
        )
        
        # Crear directorio si no existe
        os.makedirs(config.DIRECTORIO_SALIDA, exist_ok=True)
        
        with open(ruta, mode="w", newline="", encoding="utf-8") as f:
            escritor = csv.DictWriter(f, fieldnames=config.CAMPOS_CSV)
            escritor.writeheader()
            
            for articulo in articulos:
                writer_row = {}
                for campo in config.CAMPOS_CSV:
                    writer_row[campo] = getattr(articulo, campo, "")
                escritor.writerow(writer_row)
        
        logger.info(f"Resultados guardados en: {os.path.abspath(ruta)}")
        return ruta
    
    def mostrar_resultados(self, articulos: List[Articulo], año: int, mes: int):
        """Muestra los artículos agrupados por revista en la consola.
        
        Args:
            articulos: Lista de artículos a mostrar
            año: Año
            mes: Mes
        """
        if not articulos:
            logger.warning("No se encontraron artículos.")
            return
        
        # Agrupar por revista
        grupos = defaultdict(list)
        for articulo in articulos:
            revista = articulo.revista if articulo.revista else "Sin revista"
            grupos[revista].append(articulo)
        
        # Mostrar encabezado
        mes_nombre = calendar.month_name[mes]
        print(f"\n{'=' * 80}")
        print(f"📰 ARTÍCULOS DE LA FACULTAD DE QUÍMICA UNAM - {año} {mes_nombre}")
        print(f"{'=' * 80}\n")
        
        # Mostrar cada grupo
        for revista, arts in grupos.items():
            print(f"\n📖 {revista} ({len(arts)} artículo(s))")
            print(f"{'-' * 60}")
            
            for i, articulo in enumerate(arts, 1):
                print(f"\n  {i}. {articulo.titulo}")
                print(f"     📅 Fecha: {articulo.fecha}")
                print(f"     👥 Autores: {articulo.autores}")
                print(f"     🌐 Fuente: {articulo.fuente}")
                
                # Mostrar DOI
                if articulo.doi:
                    print(f"     🔗 DOI: {articulo.doi}")
                
                # Mostrar PMID (solo para PubMed)
                if articulo.pmid:
                    print(f"     🆔 PMID: {articulo.pmid}")
                
                # Mostrar OpenAlex ID (solo para OpenAlex)
                if articulo.openalex_id:
                    print(f"     🆔 OpenAlex: {articulo.openalex_id}")
                
                # Mostrar inicio del resumen
                if articulo.resumen:
                    preview = articulo.resumen[:200]
                    print(f"     📝 Resumen: {preview}...")


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    """Función principal del script.
    
    Orquesta la búsqueda de artículos en todas las fuentes,
    deduplicación y guardado de resultados.
    """
    # Parsear argumentos
    parser = argparse.ArgumentParser(
        description="Buscar artículos científicos de la Facultad de Química UNAM."
    )
    parser.add_argument(
        "año", 
        type=int, 
        nargs="?", 
        help="Año de búsqueda (ej: 2026)"
    )
    parser.add_argument(
        "mes", 
        type=int, 
        nargs="?", 
        help="Mes de búsqueda (1-12)"
    )
    args = parser.parse_args()
    
    # Determinar período de búsqueda
    if args.año is None or args.mes is None:
        año, mes = obtener_mes_anterior()
        logger.info(f"Usando mes anterior: {año}-{mes:02d}")
    elif not 1 <= args.mes <= 12:
        logger.error("El mes debe estar entre 1 y 12.")
        sys.exit(1)
    else:
        año, mes = args.año, args.mes
    
    logger.info(f"\nBuscando artículos para {año}-{mes:02d}\n")
    
    # Inicializar proveedores
    proveedores = [
        PubMedProveedor(),
        OpenAlexProveedor(),
        CrossRefProveedor(),
        ScienceDirectProveedor(),
    ]
    
    # Buscar en todas las fuentes
    todos_articulos = []
    for proveedor in proveedores:
        articulos = proveedor.buscar(año, mes)
        todos_articulos.extend(articulos)
    
    # Mensaje para revisión manual
    logger.info(f"Revisa manualmente: {config.URL_REPOSITORIO_UNAM}")
    
    # Gestión de articulos
    gestor = GestorArticulos()
    
    # Cargar DOIs de meses anteriores
    dois_previos = gestor.cargar_dois_meses_anteriores(año, mes)
    
    # Eliminar duplicados
    articulos_unicos, dup_mes, dup_prev = gestor.eliminar_duplicados(
        todos_articulos, dois_previos
    )
    
    if dup_mes:
        logger.info(f"Se eliminaron {dup_mes} artículos duplicados (mes actual).")
    if dup_prev:
        logger.info(f"Se omitieron {dup_prev} artículos de meses anteriores.")
    
    # Guardar resultados
    if articulos_unicos:
        gestor.guardar_csv(articulos_unicos, año, mes)
    
    # Mostrar resultados
    gestor.mostrar_resultados(articulos_unicos, año, mes)


if __name__ == "__main__":
    main()
