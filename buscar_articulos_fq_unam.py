#!/usr/bin/env python3
"""Busca artículos mensuales de la Facultad de Química (UNAM) en PubMed y OpenAlex.

Uso:
    python buscar_articulos_fq_unam.py          # Mes anterior
    python buscar_articulos_fq_unam.py 2026 9   # Septiembre 2026

Requisitos:
    pip install requests
"""

import argparse
import calendar
import csv
import glob
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from urllib.parse import quote
from xml.etree import ElementTree as ET

import requests

URL_PUBMED = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
URL_OPENALEX = "https://api.openalex.org"
URL_REPOSITORIO_UNAM = "https://repositorio.unam.mx"

DIRECTORIO_SALIDA = "resultados"
NOMBRE_INSTITUCION = "Universidad Nacional Autónoma de México"
NOMBRE_FACULTAD = "Facultad de Química"

CAMPOS_CSV = [
    "fuente", "titulo", "autores", "revista",
    "fecha", "doi", "pmid", "resumen", "openalex_id", "graphical_abstract_url",
]

MESES_PUBMED = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

# Códigos de revista ACS para construir una URL tentativa de graphical abstract.
MAPEO_REVISTA_CODIGO_ACS = {
    "journal of chemical theory and computation": "jctcce",
    "j. chem. theory comput.": "jctcce",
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


def obtener_mes_anterior():
    """Devuelve (año, mes) del mes anterior al actual."""
    ultimo_dia = datetime.now().replace(day=1) - timedelta(days=1)
    return ultimo_dia.year, ultimo_dia.month


def obtener_url_graphical_abstract(doi, revista):
    """Construye una URL tentativa de graphical abstract para revistas ACS (sin validar)."""
    if not doi or not revista or "10.1021" not in doi:
        return ""

    revista_norm = revista.strip().lower()
    codigo = next((c for patron, c in MAPEO_REVISTA_CODIGO_ACS.items() if patron in revista_norm), "")
    if not codigo:
        return ""

    doi_limpio = doi.strip()
    doi_url = doi_limpio.replace("/", "_")
    if "/" not in doi_limpio:
        return f"https://acs.silverchair-cdn.com/acs/content_public/journal/{codigo}/1/1/{doi_url}/1/m_{codigo[:2]}0001_0001.png"

    sufijo = doi_limpio.split("/")[-1].replace(".", "").replace("acs", "")
    return f"https://acs.silverchair-cdn.com/acs/content_public/journal/{codigo}/pap/{doi_url}/1/m_{codigo[:2]}{sufijo}_0002.png"


def formatear_rango_fechas_pubmed(año, mes):
    """Rango inclusivo YYYY/MM/01..último_día para evitar solapar el día 1 entre meses."""
    ultimo_dia = calendar.monthrange(año, mes)[1]
    return f"{año}/{mes:02d}/01[Date - Publication]:{año}/{mes:02d}/{ultimo_dia:02d}[Date - Publication]"


def parsear_mes_pubmed(texto):
    """Convierte un mes de PubMed ('Jan', 'January', '01', etc.) a entero 1-12."""
    if not texto:
        return None
    limpio = texto.strip().lower()
    if limpio.isdigit():
        mes = int(limpio)
        return mes if 1 <= mes <= 12 else None
    return MESES_PUBMED.get(limpio[:3])


def extraer_fecha_pubmed(elem):
    """Extrae ((año, mes), texto) desde un nodo <PubDate> o <ArticleDate>."""
    if elem is None:
        return None, None, ""

    partes = [elem.findtext(tag).strip() for tag in ("Year", "Month", "Day") if elem.findtext(tag)]
    año_txt = (elem.findtext("Year") or "").strip()
    año = int(año_txt) if año_txt.isdigit() else None
    mes = parsear_mes_pubmed(elem.findtext("Month"))

    # Respaldo para <Season> (ej. "Nov-Dec") y <MedlineDate> (ej. "2026 Jan-Feb").
    for tag in ("Season", "MedlineDate"):
        if año is not None and mes is not None:
            break
        raw = (elem.findtext(tag) or "").strip()
        if not raw:
            continue
        if tag == "Season" or not partes:
            partes.append(raw)
        if año is None:
            m_año = re.search(r"\b(\d{4})\b", raw)
            año = int(m_año.group(1)) if m_año else None
        if mes is None:
            m_mes = re.search(r"\b([A-Za-z]{3,9})\b", raw)
            mes = parsear_mes_pubmed(m_mes.group(1)) if m_mes else None

    return año, mes, "-".join(partes)


def obtener_fecha_canonica_pubmed(articulo_xml):
    """Asigna una sola fecha (año, mes) para evitar duplicados entre epub y PubDate.

    Prioridad: PubDate (con año y mes) -> ArticleDate electrónica -> PubDate (solo año, enero).
    """
    pub_año, pub_mes, pub_txt = extraer_fecha_pubmed(articulo_xml.find(".//PubDate"))
    elec_año, elec_mes, elec_txt = extraer_fecha_pubmed(
        articulo_xml.find('.//ArticleDate[@DateType="Electronic"]')
    )
    if pub_año and pub_mes:
        return (pub_año, pub_mes), pub_txt
    if elec_año and elec_mes:
        return (elec_año, elec_mes), elec_txt
    if pub_año:
        return (pub_año, 1), pub_txt
    return None, pub_txt or elec_txt


def _formatear_autores_pubmed(articulo_xml):
    autores = []
    for autor in articulo_xml.findall(".//Author"):
        apellido = autor.findtext("LastName")
        if not apellido:
            continue
        nombre = autor.findtext("ForeName")
        autores.append(f"{nombre} {apellido}" if nombre else apellido)
    return "; ".join(autores) if autores else "Sin autores"


def buscar_articulos_pubmed(año, mes):
    """Consulta artículos de la FQ UNAM en PubMed filtrados por fecha canónica."""
    print(f"🔍 Buscando en PubMed para {año}-{mes:02d}...")
    try:
        termino = f'"{NOMBRE_FACULTAD}" AND "{NOMBRE_INSTITUCION}" AND {formatear_rango_fechas_pubmed(año, mes)}'
        resp = requests.get(
            f"{URL_PUBMED}esearch.fcgi?db=pubmed&term={quote(termino)}&retmax=100&retmode=json",
            timeout=10,
        )
        resp.raise_for_status()
        ids = resp.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            print("⚠️  No se encontraron artículos en PubMed para este período.")
            return []

        resp = requests.get(
            f"{URL_PUBMED}efetch.fcgi?db=pubmed&id={','.join(ids)}&retmode=xml",
            timeout=10,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)

        articulos = []
        omitidos = 0
        for art_xml in root.findall(".//PubmedArticle"):
            fecha_canon, fecha_txt = obtener_fecha_canonica_pubmed(art_xml)
            if fecha_canon is not None and fecha_canon != (año, mes):
                omitidos += 1
                continue

            doi_raw = (art_xml.findtext(".//ELocationID[@EIdType='doi']") or "").strip()
            doi = f"https://doi.org/{doi_raw}" if doi_raw and not doi_raw.startswith("http") else doi_raw
            revista = (art_xml.findtext(".//Title") or "").strip()

            articulos.append({
                "fuente": "PubMed",
                "titulo": (art_xml.findtext(".//ArticleTitle") or "").strip(),
                "autores": _formatear_autores_pubmed(art_xml),
                "revista": revista,
                "fecha": fecha_txt,
                "doi": doi,
                "pmid": (art_xml.findtext(".//PMID") or "").strip(),
                "resumen": (art_xml.findtext(".//AbstractText") or "").strip(),
                "openalex_id": "",
                "graphical_abstract_url": obtener_url_graphical_abstract(doi, revista),
            })

        if omitidos:
            print(f"⏭️  Se omitieron {omitidos} artículos de PubMed cuya fecha canónica no corresponde a {año}-{mes:02d}.")
        print(f"✅ Encontrados {len(articulos)} artículos en PubMed.")
        return articulos
    except (requests.RequestException, ET.ParseError) as error:
        print(f"❌ Error en PubMed: {error}")
        return []


def _es_del_mes(fecha_str, año, mes):
    if not fecha_str:
        return True
    try:
        partes = fecha_str.split("-")
        return int(partes[0]) == año and (len(partes) < 2 or int(partes[1]) == mes)
    except ValueError:
        return True


def _es_de_fq(trabajo):
    for autoria in trabajo.get("authorships", []):
        for inst in autoria.get("institutions", []):
            nombre = inst.get("display_name", "").lower()
            if "facultad de quimica" in nombre or "facultad de química" in nombre:
                return True
    return False


def buscar_articulos_openalex(año, mes):
    """Consulta artículos de la FQ UNAM en OpenAlex para (año, mes)."""
    print(f"🔍 Buscando en OpenAlex para {año}-{mes:02d}...")
    try:
        resp = requests.get(
            f"{URL_OPENALEX}/institutions",
            params={"filter": f"display_name.search:{NOMBRE_INSTITUCION}", "per-page": 10},
            timeout=15,
        )
        resp.raise_for_status()
        id_unam = next(
            (
                inst["id"].split("openalex.org/")[-1]
                for inst in resp.json().get("results", [])
                if "unam" in inst.get("display_name", "").lower()
                or NOMBRE_INSTITUCION.lower() in inst.get("display_name", "").lower()
            ),
            None,
        )

        params = (
            {"filter": f"institutions.id:{id_unam},publication_year:{año}", "per-page": 200}
            if id_unam
            else {"filter": f"publication_year:{año}", "search": f'"{NOMBRE_FACULTAD}" AND "{NOMBRE_INSTITUCION}"', "per-page": 100}
        )
        resp = requests.get(f"{URL_OPENALEX}/works", params=params, timeout=15)
        resp.raise_for_status()

        articulos = []
        for trabajo in resp.json().get("results", []):
            fecha = trabajo.get("publication_date", "")
            if not _es_del_mes(fecha, año, mes) or not _es_de_fq(trabajo):
                continue

            autores = [a["author"]["display_name"] for a in trabajo.get("authorships", []) if a.get("author", {}).get("display_name")]
            revista = trabajo.get("primary_location", {}).get("source", {}).get("display_name", "Sin revista")
            doi_raw = trabajo.get("doi") or ""
            doi = f"https://doi.org/{doi_raw}" if doi_raw and not doi_raw.startswith("http") else doi_raw
            resumen = trabajo.get("abstract") or ""

            articulos.append({
                "fuente": "OpenAlex",
                "titulo": trabajo.get("title", "Sin título"),
                "autores": "; ".join(autores) if autores else "Sin autores",
                "revista": revista,
                "fecha": fecha or "Sin fecha",
                "doi": doi,
                "pmid": "",
                "resumen": resumen[:500] + "..." if len(resumen) > 500 else resumen,
                "openalex_id": trabajo.get("id", ""),
                "graphical_abstract_url": obtener_url_graphical_abstract(doi, revista),
            })

        print(f"✅ Encontrados {len(articulos)} artículos en OpenAlex.")
        return articulos
    except requests.RequestException as error:
        print(f"❌ Error en OpenAlex: {error}")
        return []


def cargar_dois_meses_anteriores(año, mes):
    """Carga los DOIs ya guardados en CSVs de meses estrictamente anteriores a (año, mes)."""
    dois = set()
    for ruta in glob.glob(os.path.join(DIRECTORIO_SALIDA, "articulos_FQ_UNAM_*.csv")):
        match = re.match(r"articulos_FQ_UNAM_(\d{4})_(\d{2})\.csv$", os.path.basename(ruta))
        if not match or (int(match.group(1)), int(match.group(2))) >= (año, mes):
            continue
        try:
            with open(ruta, encoding="utf-8") as f:
                for fila in csv.DictReader(f):
                    doi = (fila.get("doi") or "").strip().lower()
                    if doi:
                        dois.add(doi)
        except OSError as error:
            print(f"⚠️  No se pudo leer {ruta} para deduplicación: {error}")
    return dois


def eliminar_duplicados(articulos, dois_previos=None):
    """Deduplica artículos por DOI dentro del mes actual y contra meses anteriores."""
    previos = dois_previos or set()
    vistos = set(previos)
    unicos = []
    dup_mes = dup_prev = 0

    for articulo in articulos:
        doi = (articulo.get("doi") or "").strip().lower()
        if doi and doi in vistos:
            if doi in previos:
                dup_prev += 1
            else:
                dup_mes += 1
            continue
        if doi:
            vistos.add(doi)
        unicos.append(articulo)

    if dup_mes:
        print(f"🗑️  Se eliminaron {dup_mes} artículos duplicados (basado en DOI).")
    if dup_prev:
        print(f"🗑️  Se omitieron {dup_prev} artículos ya incluidos en meses anteriores (basado en DOI).")
    return unicos


def guardar_csv(articulos, año, mes):
    """Guarda los artículos en resultados/articulos_FQ_UNAM_YYYY_MM.csv."""
    ruta = os.path.join(DIRECTORIO_SALIDA, f"articulos_FQ_UNAM_{año}_{mes:02d}.csv")
    with open(ruta, mode="w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=CAMPOS_CSV)
        escritor.writeheader()
        for art in articulos:
            escritor.writerow({campo: art.get(campo, "") for campo in CAMPOS_CSV})
    print(f"✅ Resultados guardados en: {os.path.abspath(ruta)}")
    return ruta


def mostrar_resultados(articulos, año, mes):
    """Imprime los artículos agrupados por revista."""
    if not articulos:
        print("❌ No se encontraron artículos.")
        return

    grupos = defaultdict(list)
    for art in articulos:
        grupos[art.get("revista", "Sin revista")].append(art)

    print(f"\n{'=' * 80}\n📰 ARTÍCULOS DE LA FACULTAD DE QUÍMICA UNAM - {año}-{mes:02d}\n{'=' * 80}\n")
    for revista, arts in grupos.items():
        print(f"\n📖 {revista} ({len(arts)} artículo(s))\n{'-' * 60}")
        for i, art in enumerate(arts, 1):
            print(f"\n  {i}. {art.get('titulo', 'Sin título')}")
            print(f"     📅 Fecha: {art.get('fecha', 'Sin fecha')}")
            print(f"     👥 Autores: {art.get('autores', 'Sin autores')}")
            print(f"     🌐 Fuente: {art.get('fuente', 'Desconocida')}")
            for clave, etiqueta in (("doi", "🔗 DOI"), ("pmid", "🆔 PMID"), ("openalex_id", "🆔 OpenAlex")):
                if art.get(clave):
                    print(f"     {etiqueta}: {art[clave]}")
            if art.get("resumen"):
                print(f"     📝 Resumen: {art['resumen'][:200]}...")


def main():
    parser = argparse.ArgumentParser(description="Buscar artículos científicos de la Facultad de Química UNAM.")
    parser.add_argument("año", type=int, nargs="?", help="Año de búsqueda (ej: 2026)")
    parser.add_argument("mes", type=int, nargs="?", help="Mes de búsqueda (1-12)")
    args = parser.parse_args()

    if args.año is None or args.mes is None:
        año, mes = obtener_mes_anterior()
        print(f"📅 Usando mes anterior: {año}-{mes:02d}")
    elif not 1 <= args.mes <= 12:
        print("❌ Error: El mes debe estar entre 1 y 12.")
        sys.exit(1)
    else:
        año, mes = args.año, args.mes

    print(f"\n🔎 Buscando artículos para {año}-{mes:02d}\n")
    os.makedirs(DIRECTORIO_SALIDA, exist_ok=True)

    articulos = buscar_articulos_pubmed(año, mes) + buscar_articulos_openalex(año, mes)
    print(f"📚 Revisa manualmente: {URL_REPOSITORIO_UNAM}")

    articulos = eliminar_duplicados(articulos, cargar_dois_meses_anteriores(año, mes))
    if articulos:
        guardar_csv(articulos, año, mes)
    mostrar_resultados(articulos, año, mes)


if __name__ == "__main__":
    main()
