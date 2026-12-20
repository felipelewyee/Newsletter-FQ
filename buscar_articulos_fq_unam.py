"""
Script para buscar y organizar artículos científicos de la Facultad de Química de la UNAM.

Este script automatiza la búsqueda mensual de publicaciones científicas de investigadores
afiliados a la Facultad de Química de la UNAM, utilizando las APIs públicas de PubMed
y OpenAlex. Los resultados se guardan en un archivo CSV y se muestran agrupados por revista.

--- USO ---
    python buscar_articulos_fq_unam.py [año] [mes]

--- EJEMPLOS ---
    python buscar_articulos_fq_unam.py          # Busca el mes anterior
    python buscar_articulos_fq_unam.py 2026 9   # Busca septiembre 2026

--- SALIDA ---
    - Archivo CSV: resultados/articulos_FQ_UNAM_YYYY_MM.csv
    - Resultados en consola, agrupados por revista

--- REQUISITOS ---
    pip install requests
"""

# ============================================================================
# BIBLIOTECAS / IMPORTACIONES
# ============================================================================
import argparse
import csv
import os
import sys
from datetime import datetime, timedelta
from typing import List, Dict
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


def formatear_rango_fechas_pubmed(año: int, mes: int) -> str:
    """
    Formatea un rango de fechas para usar en la API de PubMed.
    
    Args:
        año: Año de búsqueda
        mes: Mes de búsqueda (1-12)
    
    Returns:
        str: Rango de fechas en formato PubMed
    """
    # Calcular mes siguiente
    mes_siguiente = mes + 1
    año_siguiente = año
    
    if mes_siguiente > 12:
        mes_siguiente = 1
        año_siguiente = año + 1
    
    # Formato: YYYY/MM/DD[Date - Publication]
    return (f"{año}/{mes:02d}/01[Date - Publication]:"
            f"{año_siguiente}/{mes_siguiente:02d}/01[Date - Publication]")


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
        root = ET.fromstring(respuesta.text)
        
        for articulo_xml in root.findall(".//PubmedArticle"):
            articulo = {
                "fuente": "PubMed",
                "titulo": "",
                "autores": "",
                "revista": "",
                "fecha": "",
                "doi": "",
                "pmid": "",
                "resumen": ""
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
            
            # Extraer fecha
            fecha_elem = articulo_xml.find(".//PubDate")
            if fecha_elem is not None:
                partes_fecha = []
                for parte in ["Year", "Month", "Day"]:
                    elem = fecha_elem.find(parte)
                    if elem is not None and elem.text:
                        partes_fecha.append(elem.text)
                if partes_fecha:
                    articulo["fecha"] = "-".join(partes_fecha)
            
            # Extraer DOI
            doi_elem = articulo_xml.find(".//ELocationID[@EIdType='doi']")
            if doi_elem is not None and doi_elem.text:
                doi_texto = doi_elem.text.strip()
                if doi_texto and not doi_texto.startswith("http"):
                    articulo["doi"] = f"https://doi.org/{doi_texto}"
                else:
                    articulo["doi"] = doi_texto
            
            # Extraer PMID
            pmid_elem = articulo_xml.find(".//PMID")
            if pmid_elem is not None and pmid_elem.text:
                articulo["pmid"] = pmid_elem.text.strip()
            
            # Extraer resumen
            resumen_elem = articulo_xml.find(".//AbstractText")
            if resumen_elem is not None and resumen_elem.text:
                articulo["resumen"] = resumen_elem.text.strip()
            
            articulos.append(articulo)
        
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
                "openalex_id": trabajo.get("id", "")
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

def eliminar_articulos_duplicados(articulos: List[Dict]) -> List[Dict]:
    """
    Elimina artículos duplicados basándose en el DOI.
    Mantiene solo la primera aparición de cada artículo.
    
    Args:
        articulos: Lista de artículos
    
    Returns:
        List[Dict]: Lista de artículos sin duplicados
    """
    dois_vistos = set()
    articulos_unicos = []
    
    for articulo in articulos:
        doi = articulo.get("doi", "").strip().lower()
        
        if doi and doi not in dois_vistos:
            dois_vistos.add(doi)
            articulos_unicos.append(articulo)
        elif not doi:
            # Si no tiene DOI, incluir igual (no podemos comparar)
            articulos_unicos.append(articulo)
    
    # Informar cuántos duplicados se eliminaron
    eliminados = len(articulos) - len(articulos_unicos)
    if eliminados > 0:
        print(f"🗑️  Se eliminaron {eliminados} artículos duplicados (basado en DOI).")
    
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
        "fecha", "doi", "pmid", "resumen", "openalex_id"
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
    
    # Eliminar duplicados
    todos_articulos = eliminar_articulos_duplicados(todos_articulos)
    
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
