"""
Script para buscar y organizar artículos científicos de la Facultad de Química de la UNAM.

Este script automatiza la búsqueda mensual de publicaciones científicas de investigadores
afiliados a la Facultad de Química de la UNAM, utilizando las APIs públicas de PubMed
y OpenAlex. Los resultados se guardan en un archivo CSV y se muestran agrupados por revista.

El CSV generado incluye una columna 'graphical_abstract_url' con URLs a las imágenes de
graphical abstracts cuando están disponibles (actualmente soporta artículos de ACS).

--- USO ---
    python buscar_articulos_fq_unam.py [año] [mes]

--- EJEMPLOS ---
    python buscar_articulos_fq_unam.py          # Busca el mes anterior
    python buscar_articulos_fq_unam.py 2026 9   # Busca septiembre 2026

--- SALIDA ---
    - Archivo CSV: resultados/articulos_FQ_UNAM_YYYY_MM.csv
      (incluye columna graphical_abstract_url para ACS)
    - Resultados en consola, agrupados por revista

--- REQUISITOS ---
    pip install requests
"""

# ============================================================================
# BIBLIOTECAS / IMPORTACIONES
# ============================================================================
import argparse
import calendar
import csv
import glob
import os
import re
import sys
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Set, Tuple
import requests
from urllib.parse import quote
from xml.etree import ElementTree as ET


# ============================================================================
# CONSTANTES DE CONFIGURACIÓN
# ============================================================================
# URLs de las APIs que usaremos
URL_PUBMED = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
URL_OPENALEX = "https://api.openalex.org"
URL_REPOSITORIO_UNAM = "https://repositorio.unam.mx"

# Configuración de directorios y archivos
DIRECTORIO_SALIDA = "resultados"
NOMBRE_INSTITUCION = "Universidad Nacional Autónoma de México"
NOMBRE_FACULTAD = "Facultad de Química"

# Mapeo de nombres de revistas a códigos para URLs de graphical abstracts
# ACS (American Chemical Society) journals
MAPEO_REVISTA_CODIGO_ACS = {
    "journal of chemical theory and computation": "jctcce",
    "j. chem. theory comput.": "jctcce",
    "journal of chemical theory and computation": "jctcce",
    "the journal of organic chemistry": "joceah",
    "j. org. chem.": "joceah",
    "the journal of physical chemistry a": "jpcafh",
    "j. phys. chem. a": "jpcafh",
    "the journal of physical chemistry b": "jpcbfh",
    "j. phys. chem. b": "jpcbfh",
    "the journal of physical chemistry c": "jpccck",
    "j. phys. chem. c": "jpccck",
    "the journal of physical chemistry letters": "jpclcd",
    "j. phys. chem. lett.": "jpclcd",
    "acs omega": "acsodf",
    "acs nano": "acnano",
    "acs catalysis": "accacs",
    "acs sustainable chemistry & engineering": "asceeg",
    "chemical reviews": "chreay",
    "accounts of chemical research": "achre4",
    "analytical chemistry": "ancham",
    "biochemistry": "bioche",
    "bioconjugate chemistry": "biconj",
    "biomacromolecules": "bomaf6",
    "chemical research in toxicology": "crtodx",
    "chemistry of materials": "cmatex",
    "crystengcomm": "crystengcomm",
    "energy & fuels": "efall",
    "environmental science & technology": "esthag",
    "environmental science & technology letters": "estlcu",
    "inorganic chemistry": "inocaj",
    "journal of the american chemical society": "jacsat",
    "j. am. chem. soc.": "jacsat",
    "journal of chemical education": "jceduw",
    "journal of chemical information and modeling": "jcimd2",
    "journal of medicinal chemistry": "jmcmar",
    "journal of natural products": "jnprdf",
    "journal of proteome research": "jprobs",
    "langmuir": "langd5",
    "macromolecules": "mamobx",
    "molecular pharmaceutics": "mpohap",
    "nano letters": "nalfdr",
    "organic letters": "orlef7",
    "organic process research & development": "oprdfg",
}


# ============================================================================
# FUNCIONES DE UTILIDAD
# ============================================================================

def crear_directorio_si_no_existe(ruta_directorio: str) -> None:
    """
    Crea un directorio si no existe.
    
    Args:
        ruta_directorio: Ruta del directorio a crear
    """
    os.makedirs(ruta_directorio, exist_ok=True)


def obtener_codigo_revista_acs(nombre_revista: str) -> str:
    """
    Obtiene el código de revista ACS a partir del nombre de la revista.
    
    Args:
        nombre_revista: Nombre de la revista
        
    Returns:
        str: Código de la revista o cadena vacía si no se encuentra
    """
    nombre_normalizado = nombre_revista.strip().lower()
    
    # Buscar en el mapeo
    for revista_patron, codigo in MAPEO_REVISTA_CODIGO_ACS.items():
        if revista_patron in nombre_normalizado:
            return codigo
    
    return ""


def normalizar_doi_para_url(doi: str) -> str:
    """
    Normaliza un DOI para usarlo en URLs de ACS.
    Reemplaza '/' por '_' y '.' por '_' (parcialmente).
    
    Args:
        doi: DOI del artículo (ej: "10.1021/acs.jctc.6c00575")
        
    Returns:
        str: DOI normalizado (ej: "10.1021_acs.jctc.6c00575")
    """
    if not doi:
        return ""
    # Reemplazar / por _
    doi_normalizado = doi.replace("/", "_")
    return doi_normalizado


def obtener_url_graphical_abstract(doi: str, revista: str) -> str:
    """
    Intenta obtener la URL del graphical abstract para un artículo.
    Actualmente soporta ACS (American Chemical Society).
    
    Para ACS, el patrón de URL es:
    https://acs.silverchair-cdn.com/acs/content_public/journal/{codigo_revista}/{volumen}/{numero}/{doi_normalizado}/1/m_{abreviacion}{doi_sin_prefijo}_{numero_imagen}.png
    
    Args:
        doi: DOI del artículo
        revista: Nombre de la revista
        
    Returns:
        str: URL del graphical abstract o cadena vacía si no se puede determinar
    """
    if not doi or not revista:
        return ""
    
    doi_limpio = doi.strip()
    
    # Para ACS (10.1021/...)
    if "10.1021" in doi_limpio:
        codigo_revista = obtener_codigo_revista_acs(revista)
        if not codigo_revista:
            return ""
        
        # Normalizar DOI
        doi_normalizado = normalizar_doi_para_url(doi_limpio)
        
        # Extraer parte del DOI para el nombre de archivo
        # Ej: "10.1021/acs.jctc.6c00575" -> "acs.jctc.6c00575" -> "ct6c00575"
        partes_doi = doi_limpio.split("/")
        if len(partes_doi) >= 2:
            doi_sin_prefijo = partes_doi[-1]  # Ej: "acs.jctc.6c00575"
            
            # Obtener abreviación de revista (primeras 2 letras del código)
            abreviacion_revista = codigo_revista[:2]
            
            # Intentar con diferentes patrones de volumen/número
            # Patrones conocidos: /{volumen}/{numero}/ o /pap/
            # Para simplificar, usamos el patrón más común
            
            # Probamos con el patrón que tiene volumen y número
            # Como no tenemos esta info, usamos "pap" como en uno de los ejemplos
            patrones_path = [
                "pap",  # Para artículos en papel (paper)
                "1",    # Volumen 1 como fallback
            ]
            
            # Probamos con diferentes números de imagen
            # Los ejemplos usan: 0002, 0013, 0015, 0016
            numeros_imagen = ["0002", "0013", "0015", "0016", "0001"]
            
            # Probamos con el DOI normalizado y la abreviación
            # Nombre de archivo: m_{abrev}{doi_partes}.png
            # Ej: m_ct6c00575_0002.png
            doi_para_archivo = doi_sin_prefijo.replace(".", "").replace("acs", "")
            
            for path_part in patrones_path:
                for num_img in numeros_imagen:
                    url = f"https://acs.silverchair-cdn.com/acs/content_public/journal/{codigo_revista}/{path_part}/{doi_normalizado}/1/m_{abreviacion_revista}{doi_para_archivo}_{num_img}.png"
                    # Por ahora devolvemos la URL sin validar
                    # En una versión mejorada, podríamos hacer un HEAD request para validar
                    return url
        
        # Fallback: URL genérica
        doi_normalizado = normalizar_doi_para_url(doi_limpio)
        return f"https://acs.silverchair-cdn.com/acs/content_public/journal/{codigo_revista}/1/1/{doi_normalizado}/1/m_{codigo_revista[:2]}0001_0001.png"
    
    # Para otras editoriales, dejar vacío por ahora
    return ""


def obtener_mes_anterior() -> tuple:
    """
    Devuelve el año y mes del mes anterior al actual.
    
    Returns:
        tuple: (año, mes) del mes anterior
    """
    hoy = datetime.now()
    primer_dia_del_mes = hoy.replace(day=1)
    ultimo_dia_del_mes_anterior = primer_dia_del_mes - timedelta(days=1)
    return (ultimo_dia_del_mes_anterior.year, ultimo_dia_del_mes_anterior.month)


MESES_PUBMED = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}


def formatear_rango_fechas_pubmed(año: int, mes: int) -> str:
    """
    Formatea un rango de fechas para usar en la API de PubMed.
    Usa el último día real del mes para evitar solapamientos con el día 1 del mes siguiente.

    Args:
        año: Año de búsqueda
        mes: Mes de búsqueda (1-12)

    Returns:
        str: Rango de fechas en formato PubMed
    """
    ultimo_dia = calendar.monthrange(año, mes)[1]

    # Formato: YYYY/MM/DD[Date - Publication]
    return (f"{año}/{mes:02d}/01[Date - Publication]:"
            f"{año}/{mes:02d}/{ultimo_dia:02d}[Date - Publication]")


def parsear_mes_pubmed(mes_texto: Optional[str]) -> Optional[int]:
    """Convierte un mes de XML de PubMed ('Jan', '01', 'January', etc.) a entero 1-12."""
    if not mes_texto:
        return None
    limpio = mes_texto.strip().lower()
    if limpio.isdigit():
        valor = int(limpio)
        return valor if 1 <= valor <= 12 else None
    return MESES_PUBMED.get(limpio) or MESES_PUBMED.get(limpio[:3])


def extraer_fecha_elemento_pubmed(fecha_elem: Optional[ET.Element]) -> Tuple[Optional[int], Optional[int], str]:
    """Extrae (año, mes, texto_fecha) de un elemento PubDate o ArticleDate."""
    if fecha_elem is None:
        return (None, None, "")

    partes_fecha = []
    for parte in ["Year", "Month", "Day"]:
        elem = fecha_elem.find(parte)
        if elem is not None and elem.text:
            partes_fecha.append(elem.text.strip())

    año_texto = fecha_elem.findtext("Year")
    mes_texto = fecha_elem.findtext("Month")
    año_num = int(año_texto.strip()) if año_texto and año_texto.strip().isdigit() else None
    mes_num = parsear_mes_pubmed(mes_texto)

    # Fallback para Season o MedlineDate (ej: "Nov-Dec", "2026 Jan-Feb")
    season_texto = fecha_elem.findtext("Season")
    if (año_num is None or mes_num is None) and season_texto:
        season = season_texto.strip()
        partes_fecha.append(season)
        if mes_num is None:
            match_mes = re.search(r"\b([A-Za-z]{3,9})\b", season)
            if match_mes:
                mes_num = parsear_mes_pubmed(match_mes.group(1))

    if (año_num is None or mes_num is None) and fecha_elem.findtext("MedlineDate"):
        medline = fecha_elem.findtext("MedlineDate").strip()
        if not partes_fecha:
            partes_fecha = [medline]
        match_año = re.search(r"\b(\d{4})\b", medline)
        if año_num is None and match_año:
            año_num = int(match_año.group(1))
        if mes_num is None:
            match_mes = re.search(r"\b([A-Za-z]{3,9})\b", medline)
            if match_mes:
                mes_num = parsear_mes_pubmed(match_mes.group(1))

    return (año_num, mes_num, "-".join(partes_fecha))


def obtener_fecha_canonica_pubmed(articulo_xml: ET.Element) -> Tuple[Optional[Tuple[int, int]], str]:
    """
    Determina una única fecha canónica (año, mes) para un artículo de PubMed,
    evitando que un mismo artículo aparezca en dos meses cuando PubDate y
    ArticleDate (epub) pertenecen a meses distintos.

    Prioridad:
    1. PubDate si incluye año y mes.
    2. ArticleDate[@DateType='Electronic'] si incluye año y mes.
    3. PubDate si solo incluye año (se asigna enero de ese año).
    """
    pub_año, pub_mes, pub_texto = extraer_fecha_elemento_pubmed(articulo_xml.find(".//PubDate"))
    elec_año, elec_mes, elec_texto = extraer_fecha_elemento_pubmed(
        articulo_xml.find('.//ArticleDate[@DateType="Electronic"]')
    )

    if pub_año is not None and pub_mes is not None:
        return ((pub_año, pub_mes), pub_texto)
    if elec_año is not None and elec_mes is not None:
        return ((elec_año, elec_mes), elec_texto)
    if pub_año is not None:
        return ((pub_año, 1), pub_texto)
    return (None, pub_texto or elec_texto)


# ============================================================================
# FUNCIONES DE BÚSQUEDA EN BASES DE DATOS
# ============================================================================

def buscar_articulos_pubmed(año: int, mes: int) -> List[Dict]:
    """
    Busca artículos en PubMed para la Facultad de Química UNAM.
    
    Args:
        año: Año de búsqueda
        mes: Mes de búsqueda
    
    Returns:
        List[Dict]: Lista de artículos encontrados con sus metadatos
    """
    print(f"🔍 Buscando en PubMed para {año}-{mes:02d}...")
    
    try:
        # Construir el término de búsqueda
        rango_fechas = formatear_rango_fechas_pubmed(año, mes)
        termino_busqueda = f'"{NOMBRE_FACULTAD}" AND "{NOMBRE_INSTITUCION}" AND {rango_fechas}'
        termino_codificado = quote(termino_busqueda)
        
        # Paso 1: Buscar IDs de artículos que coincidan
        url_busqueda = f"{URL_PUBMED}esearch.fcgi?db=pubmed&term={termino_codificado}&retmax=100&retmode=json"
        respuesta = requests.get(url_busqueda, timeout=10)
        respuesta.raise_for_status()
        datos = respuesta.json()
        
        # Verificar si hay resultados
        if "esearchresult" not in datos or "idlist" not in datos["esearchresult"]:
            print("⚠️  No se encontraron resultados en PubMed.")
            return []
        
        ids_articulos = datos["esearchresult"]["idlist"]
        if not ids_articulos:
            print("⚠️  No se encontraron artículos en PubMed para este período.")
            return []
        
        # Paso 2: Obtener detalles de los artículos
        url_detalles = f"{URL_PUBMED}efetch.fcgi?db=pubmed&id={",".join(ids_articulos)}&retmode=xml"
        respuesta = requests.get(url_detalles, timeout=10)
        respuesta.raise_for_status()
        
        # Parsear el XML para extraer información de cada artículo
        articulos = []
        omitidos_por_fecha = 0
        root = ET.fromstring(respuesta.text)
        
        for articulo_xml in root.findall(".//PubmedArticle"):
            fecha_canonica, fecha_texto = obtener_fecha_canonica_pubmed(articulo_xml)
            if fecha_canonica is not None and fecha_canonica != (año, mes):
                omitidos_por_fecha += 1
                continue

            articulo = {
                "fuente": "PubMed",
                "titulo": "",
                "autores": "",
                "revista": "",
                "fecha": fecha_texto,
                "doi": "",
                "pmid": "",
                "resumen": "",
                "graphical_abstract_url": ""
            }
            
            # Extraer título
            titulo_elem = articulo_xml.find(".//ArticleTitle")
            if titulo_elem is not None and titulo_elem.text:
                articulo["titulo"] = titulo_elem.text.strip()
            
            # Extraer autores
            autores = []
            for autor_xml in articulo_xml.findall(".//Author"):
                apellido = autor_xml.find("LastName")
                nombre = autor_xml.find("ForeName")
                if apellido is not None:
                    nombre_completo = apellido.text
                    if nombre is not None and nombre.text:
                        nombre_completo = f"{nombre.text} {nombre_completo}"
                    autores.append(nombre_completo)
            articulo["autores"] = "; ".join(autores) if autores else "Sin autores"
            
            # Extraer revista
            revista_elem = articulo_xml.find(".//Title")
            if revista_elem is not None and revista_elem.text:
                articulo["revista"] = revista_elem.text.strip()
            
            # Extraer DOI
            doi_elem = articulo_xml.find(".//ELocationID[@EIdType='doi']")
            if doi_elem is not None and doi_elem.text:
                doi_texto = doi_elem.text.strip()
                if doi_texto and not doi_texto.startswith("http"):
                    articulo["doi"] = f"https://doi.org/{doi_texto}"
                else:
                    articulo["doi"] = doi_texto
            
            # Intentar obtener URL de graphical abstract
            if articulo["doi"] and articulo["revista"]:
                url_imagen = obtener_url_graphical_abstract(articulo["doi"], articulo["revista"])
                if url_imagen:
                    articulo["graphical_abstract_url"] = url_imagen
            
            # Extraer PMID
            pmid_elem = articulo_xml.find(".//PMID")
            if pmid_elem is not None and pmid_elem.text:
                articulo["pmid"] = pmid_elem.text.strip()
            
            # Extraer resumen
            resumen_elem = articulo_xml.find(".//AbstractText")
            if resumen_elem is not None and resumen_elem.text:
                articulo["resumen"] = resumen_elem.text.strip()
            
            articulos.append(articulo)
        
        if omitidos_por_fecha > 0:
            print(
                f"⏭️  Se omitieron {omitidos_por_fecha} artículos de PubMed cuya fecha "
                f"canónica no corresponde a {año}-{mes:02d}."
            )
        print(f"✅ Encontrados {len(articulos)} artículos en PubMed.")
        return articulos
        
    except requests.exceptions.RequestException as error:
        print(f"❌ Error al conectar con PubMed: {error}")
        return []
    except ET.ParseError as error:
        print(f"❌ Error al parsear XML de PubMed: {error}")
        return []
    except Exception as error:
        print(f"❌ Error inesperado en PubMed: {error}")
        return []


def buscar_articulos_openalex(año: int, mes: int) -> List[Dict]:
    """
    Busca artículos en OpenAlex para la Facultad de Química UNAM.
    
    Args:
        año: Año de búsqueda
        mes: Mes de búsqueda
    
    Returns:
        List[Dict]: Lista de artículos encontrados con sus metadatos
    """
    print(f"🔍 Buscando en OpenAlex para {año}-{mes:02d}...")
    
    try:
        # Paso 1: Obtener el ID de la UNAM
        url_instituciones = f"{URL_OPENALEX}/institutions"
        params = {"filter": "display_name.search:Universidad Nacional Autónoma de México", "per-page": 10}
        
        respuesta = requests.get(url_instituciones, params=params, timeout=15)
        respuesta.raise_for_status()
        datos_instituciones = respuesta.json()
        
        # Buscar la UNAM en los resultados
        id_unam = None
        for institucion in datos_instituciones.get("results", []):
            nombre = institucion.get("display_name", "").lower()
            id_institucion = institucion.get("id", "")
            
            # Normalizar el ID (remover "https://openalex.org/" si existe)
            if "openalex.org/" in id_institucion:
                id_institucion = id_institucion.split("openalex.org/")[-1]
            
            if "unam" in nombre or "universidad nacional autónoma de méxico" in nombre:
                id_unam = id_institucion
                break
        
        # Paso 2: Buscar artículos de la UNAM para el año
        url_articulos = f"{URL_OPENALEX}/works"
        if id_unam:
            params = {"filter": f"institutions.id:{id_unam},publication_year:{año}", "per-page": 200}
        else:
            # Si no se encontró ID de UNAM, buscar por término
            params = {
                "filter": f"publication_year:{año}",
                "search": f'"{NOMBRE_FACULTAD}" AND "{NOMBRE_INSTITUCION}"',
                "per-page": 100
            }
        
        respuesta = requests.get(url_articulos, params=params, timeout=15)
        respuesta.raise_for_status()
        datos_articulos = respuesta.json()
        
        # Procesar resultados
        articulos = []
        for trabajo in datos_articulos.get("results", []):
            # Filtrar por mes
            fecha_publicacion = trabajo.get("publication_date", "")
            es_mes_correcto = False
            
            if fecha_publicacion:
                try:
                    partes = fecha_publicacion.split("-")
                    año_art = int(partes[0]) if len(partes) > 0 else año
                    mes_art = int(partes[1]) if len(partes) > 1 else mes
                    if año_art == año and mes_art == mes:
                        es_mes_correcto = True
                except (ValueError, IndexError):
                    es_mes_correcto = True
            else:
                es_mes_correcto = True
            
            if not es_mes_correcto:
                continue
            
            # Filtrar por Facultad de Química
            es_de_fq = False
            for autoria in trabajo.get("authorships", []):
                for institucion in autoria.get("institutions", []):
                    nombre_inst = institucion.get("display_name", "").lower()
                    if "facultad de quimica" in nombre_inst or "facultad de química" in nombre_inst:
                        es_de_fq = True
                        break
                if es_de_fq:
                    break
            
            if not es_de_fq:
                continue
            
            # Crear el diccionario del artículo
            articulo = {
                "fuente": "OpenAlex",
                "titulo": trabajo.get("title", "Sin título"),
                "autores": "",
                "revista": "",
                "fecha": fecha_publicacion if fecha_publicacion else "Sin fecha",
                "doi": "",
                "pmid": "",
                "resumen": "",
                "openalex_id": trabajo.get("id", ""),
                "graphical_abstract_url": ""
            }
            
            # Extraer autores
            autores = []
            for autoria in trabajo.get("authorships", []):
                autor = autoria.get("author", {})
                nombre = autor.get("display_name", "")
                if nombre:
                    autores.append(nombre)
            articulo["autores"] = "; ".join(autores) if autores else "Sin autores"
            
            # Extraer revista
            ubicacion = trabajo.get("primary_location", {})
            fuente = ubicacion.get("source", {})
            articulo["revista"] = fuente.get("display_name", "Sin revista")
            
            # Extraer DOI
            doi = trabajo.get("doi")
            if doi:
                articulo["doi"] = f"https://doi.org/{doi}"
            
            # Intentar obtener URL de graphical abstract
            if articulo["doi"] and articulo["revista"]:
                url_imagen = obtener_url_graphical_abstract(articulo["doi"], articulo["revista"])
                if url_imagen:
                    articulo["graphical_abstract_url"] = url_imagen
            
            # Extraer resumen
            resumen = trabajo.get("abstract") or ""
            if len(resumen) > 500:
                articulo["resumen"] = resumen[:500] + "..."
            else:
                articulo["resumen"] = resumen
            
            articulos.append(articulo)
        
        print(f"✅ Encontrados {len(articulos)} artículos en OpenAlex.")
        return articulos
        
    except requests.exceptions.RequestException as error:
        print(f"❌ Error al conectar con OpenAlex: {error}")
        return []
    except Exception as error:
        print(f"❌ Error inesperado en OpenAlex: {error}")
        return []


def mensaje_busqueda_manual(año: int, mes: int) -> List[Dict]:
    """
    Muestra un mensaje para buscar manualmente en el repositorio UNAM.
    
    Args:
        año: Año de búsqueda (no se usa, solo para consistencia)
        mes: Mes de búsqueda (no se usa, solo para consistencia)
    
    Returns:
        List[Dict]: Lista vacía
    """
    print(f"📚 Revisa manualmente: {URL_REPOSITORIO_UNAM}")
    return []


# ============================================================================
# FUNCIONES DE PROCESAMIENTO DE DATOS
# ============================================================================

def cargar_dois_meses_anteriores(año: int, mes: int) -> Set[str]:
    """
    Carga los DOIs ya registrados en archivos CSV de meses anteriores al período buscado.
    Evita duplicados si PubMed actualiza posteriormente la fecha de un artículo.
    """
    dois_previos: Set[str] = set()
    patron = os.path.join(DIRECTORIO_SALIDA, "articulos_FQ_UNAM_*.csv")
    for ruta in glob.glob(patron):
        nombre = os.path.basename(ruta)
        match = re.match(r"articulos_FQ_UNAM_(\d{4})_(\d{2})\.csv$", nombre)
        if not match:
            continue
        archivo_año, archivo_mes = int(match.group(1)), int(match.group(2))
        if (archivo_año, archivo_mes) >= (año, mes):
            continue
        try:
            with open(ruta, mode='r', encoding='utf-8') as archivo_csv:
                for fila in csv.DictReader(archivo_csv):
                    doi = (fila.get("doi") or "").strip().lower()
                    if doi:
                        dois_previos.add(doi)
        except Exception as error:
            print(f"⚠️  No se pudo leer {ruta} para deduplicación: {error}")
    return dois_previos


def eliminar_articulos_duplicados(
    articulos: List[Dict],
    dois_previos: Optional[Set[str]] = None
) -> List[Dict]:
    """
    Elimina artículos duplicados basándose en el DOI, tanto dentro del mes actual
    como contra meses anteriores si se proporciona dois_previos.
    Mantiene solo la primera aparición de cada artículo.
    
    Args:
        articulos: Lista de artículos
        dois_previos: Conjunto opcional de DOIs ya incluidos en meses anteriores
    
    Returns:
        List[Dict]: Lista de artículos sin duplicados
    """
    dois_vistos = set(dois_previos) if dois_previos else set()
    articulos_unicos = []
    duplicados_mes_actual = 0
    duplicados_meses_anteriores = 0
    
    for articulo in articulos:
        doi = articulo.get("doi", "").strip().lower()
        
        if doi and doi in dois_vistos:
            if dois_previos and doi in dois_previos:
                duplicados_meses_anteriores += 1
            else:
                duplicados_mes_actual += 1
            continue
        if doi:
            dois_vistos.add(doi)
        articulos_unicos.append(articulo)
    
    # Informar cuántos duplicados se eliminaron
    if duplicados_mes_actual > 0:
        print(f"🗑️  Se eliminaron {duplicados_mes_actual} artículos duplicados (basado en DOI).")
    if duplicados_meses_anteriores > 0:
        print(f"🗑️  Se omitieron {duplicados_meses_anteriores} artículos ya incluidos en meses anteriores (basado en DOI).")
    
    return articulos_unicos


def guardar_resultados_en_csv(articulos: List[Dict], año: int, mes: int) -> str:
    """
    Guarda los resultados en un archivo CSV.
    
    Args:
        articulos: Lista de artículos a guardar
        año: Año de búsqueda
        mes: Mes de búsqueda
    
    Returns:
        str: Ruta al archivo CSV generado
    """
    nombre_archivo = f"{DIRECTORIO_SALIDA}/articulos_FQ_UNAM_{año}_{mes:02d}.csv"
    
    if not articulos:
        print("⚠️  No hay artículos para guardar.")
        return nombre_archivo
    
    # Definir los campos del CSV
    campos = [
        "fuente", "titulo", "autores", "revista", 
        "fecha", "doi", "pmid", "resumen", "openalex_id", "graphical_abstract_url"
    ]
    
    # Guardar en archivo CSV
    with open(nombre_archivo, mode='w', newline='', encoding='utf-8') as archivo_csv:
        escritor = csv.DictWriter(archivo_csv, fieldnames=campos)
        escritor.writeheader()
        
        for articulo in articulos:
            # Asegurar que todos los campos existan
            for campo in campos:
                if campo not in articulo:
                    articulo[campo] = ""
            escritor.writerow(articulo)
    
    print(f"✅ Resultados guardados en: {os.path.abspath(nombre_archivo)}")
    return nombre_archivo


def mostrar_resultados_en_consola(articulos: List[Dict], año: int, mes: int) -> None:
    """
    Muestra los resultados en la consola, agrupados por revista.
    
    Args:
        articulos: Lista de artículos a mostrar
        año: Año de búsqueda
        mes: Mes de búsqueda
    """
    if not articulos:
        print("❌ No se encontraron artículos.")
        return
    
    # Agrupar artículos por revista
    articulos_por_revista = {}
    for articulo in articulos:
        revista = articulo.get("revista", "Sin revista")
        if revista not in articulos_por_revista:
            articulos_por_revista[revista] = []
        articulos_por_revista[revista].append(articulo)
    
    # Encabezado
    print(f"\n{'='*80}")
    print(f"📰 ARTÍCULOS DE LA FACULTAD DE QUÍMICA UNAM - {año}-{mes:02d}")
    print(f"{'='*80}\n")
    
    # Mostrar cada revista con sus artículos
    for revista, arts in articulos_por_revista.items():
        print(f"\n📖 {revista} ({len(arts)} artículo(s))")
        print("-" * 60)
        
        for i, articulo in enumerate(arts, 1):
            print(f"\n  {i}. {articulo.get('titulo', 'Sin título')}")
            print(f"     📅 Fecha: {articulo.get('fecha', 'Sin fecha')}")
            print(f"     👥 Autores: {articulo.get('autores', 'Sin autores')}")
            print(f"     🌐 Fuente: {articulo.get('fuente', 'Desconocida')}")
            
            if articulo.get('doi'):
                print(f"     🔗 DOI: {articulo.get('doi')}")
            if articulo.get('pmid'):
                print(f"     🆔 PMID: {articulo.get('pmid')}")
            if articulo.get('openalex_id'):
                print(f"     🆔 OpenAlex: {articulo.get('openalex_id')}")
            if articulo.get('resumen'):
                resumen = articulo.get('resumen')
                print(f"     📝 Resumen: {resumen[:200]}...")


# ============================================================================
# FUNCIÓN PRINCIPAL
# ============================================================================

def main():
    """Función principal del script."""
    # Configurar parser de argumentos
    parser = argparse.ArgumentParser(
        description="Buscar artículos científicos de la Facultad de Química UNAM."
    )
    parser.add_argument(
        "año",
        type=int,
        nargs='?',
        default=None,
        help="Año de búsqueda (ej: 2026)"
    )
    parser.add_argument(
        "mes",
        type=int,
        nargs='?',
        default=None,
        help="Mes de búsqueda (1-12, ej: 12)"
    )
    
    # Parsear argumentos
    args = parser.parse_args()
    
    # Determinar período de búsqueda
    if args.año is None or args.mes is None:
        args.año, args.mes = obtener_mes_anterior()
        print(f"📅 Usando mes anterior: {args.año}-{args.mes:02d}")
    elif args.mes < 1 or args.mes > 12:
        print("❌ Error: El mes debe estar entre 1 y 12.")
        sys.exit(1)
    
    print(f"\n🔎 Buscando artículos para {args.año}-{args.mes:02d}\n")
    
    # Crear directorio de salida
    crear_directorio_si_no_existe(DIRECTORIO_SALIDA)
    
    # Buscar en todas las fuentes
    todos_articulos = []
    todos_articulos.extend(buscar_articulos_pubmed(args.año, args.mes))
    todos_articulos.extend(buscar_articulos_openalex(args.año, args.mes))
    todos_articulos.extend(mensaje_busqueda_manual(args.año, args.mes))
    
    # Eliminar duplicados (dentro del mes y contra meses anteriores)
    dois_previos = cargar_dois_meses_anteriores(args.año, args.mes)
    todos_articulos = eliminar_articulos_duplicados(todos_articulos, dois_previos)
    
    # Guardar resultados
    if todos_articulos:
        nombre_archivo = guardar_resultados_en_csv(todos_articulos, args.año, args.mes)
        print(f"\n📁 Archivo generado: {os.path.abspath(nombre_archivo)}")
    
    # Mostrar resultados
    mostrar_resultados_en_consola(todos_articulos, args.año, args.mes)


# ============================================================================
# PUNTO DE ENTRADA
# ============================================================================

if __name__ == "__main__":
    main()
