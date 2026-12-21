#!/usr/bin/env python3
"""Recolección mensual de artículos de la Facultad de Química (UNAM).

Consulta PubMed, OpenAlex y CrossRef, elimina duplicados por DOI (contra el
mes actual e historial previo) y exporta los resultados a CSV.

Uso:
    python buscar_articulos_fq_unam.py          # Mes anterior
    python buscar_articulos_fq_unam.py 2026 9   # Septiembre 2026
"""

import argparse
import calendar
import csv
import logging
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
from xml.etree import ElementTree as ET

import requests

# =============================================================================
# CONSTANTES Y CONFIGURACIÓN
# =============================================================================

INSTITUCION = "Universidad Nacional Autónoma de México"
FACULTAD = "Facultad de Química"
VARIANTES_FACULTAD = ("facultad de química", "facultad de quimica")

URL_PUBMED = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
URL_OPENALEX = "https://api.openalex.org"
URL_CROSSREF = "https://api.crossref.org"
URL_REPOSITORIO_UNAM = "https://repositorio.unam.mx"

DIRECTORIO_SALIDA = Path("resultados")
PATRON_CSV_HISTORICO = re.compile(r"articulos_FQ_UNAM_(\d{4})_(\d{2})\.csv$")
MAX_RESUMEN_CHARS = 500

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

MESES_PUBMED = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

CODIGOS_REVISTAS_ACS = {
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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


# =============================================================================
# MODELO DE DATOS
# =============================================================================

@dataclass
class Articulo:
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
# UTILIDADES COMPARTIDAS
# =============================================================================

def crear_sesion_http() -> requests.Session:
    sesion = requests.Session()
    sesion.headers.update({"User-Agent": "FQ-UNAM-NewsletterBot/1.0"})
    return sesion


def obtener_mes_anterior() -> tuple[int, int]:
    ultimo_dia = datetime.now().replace(day=1) - timedelta(days=1)
    return ultimo_dia.year, ultimo_dia.month


def normalizar_doi(doi: str) -> str:
    limpio = (doi or "").strip()
    if not limpio:
        return ""
    if limpio.startswith("http"):
        return limpio
    if limpio.lower().startswith("doi:"):
        limpio = limpio[4:].strip()
    return f"https://doi.org/{limpio}"


def limpiar_resumen(texto: str, max_chars: int = MAX_RESUMEN_CHARS) -> str:
    if not texto:
        return ""
    sin_html = re.sub(r"<[^>]+>", "", texto)
    normalizado = " ".join(sin_html.split())
    if len(normalizado) <= max_chars:
        return normalizado
    return normalizado[:max_chars] + "..."


def es_facultad_quimica(texto: str) -> bool:
    normalizado = texto.lower()
    return any(variante in normalizado for variante in VARIANTES_FACULTAD)


def es_mismo_mes(fecha_iso: str, año: int, mes: int) -> bool:
    if not fecha_iso:
        return True
    try:
        partes = fecha_iso.split("-")
        return int(partes[0]) == año and (len(partes) < 2 or int(partes[1]) == mes)
    except ValueError:
        return True


def url_graphical_abstract_acs(doi: str, revista: str) -> str:
    if not doi or not revista or "10.1021" not in doi:
        return ""

    revista_lower = revista.strip().lower()
    codigo = next(
        (cod for nombre, cod in CODIGOS_REVISTAS_ACS.items() if nombre in revista_lower),
        "",
    )
    if not codigo:
        return ""

    doi_limpio = doi.replace("https://doi.org/", "").strip()
    doi_ruta = doi_limpio.replace("/", "_")

    if "/" not in doi_limpio:
        return (
            f"https://acs.silverchair-cdn.com/acs/content_public/journal/"
            f"{codigo}/1/1/{doi_ruta}/1/m_{codigo[:2]}0001_0001.png"
        )

    sufijo = doi_limpio.split("/")[-1].replace(".", "").replace("acs", "")
    return (
        f"https://acs.silverchair-cdn.com/acs/content_public/journal/"
        f"{codigo}/pap/{doi_ruta}/1/m_{codigo[:2]}{sufijo}_0002.png"
    )


# =============================================================================
# PROVEEDORES DE ARTÍCULOS
# =============================================================================

def _parsear_mes_pubmed(valor: str | None) -> int | None:
    if not valor:
        return None
    limpio = valor.strip().lower()
    if limpio.isdigit():
        mes = int(limpio)
        return mes if 1 <= mes <= 12 else None
    return MESES_PUBMED.get(limpio[:3])


def _extraer_fecha_nodo_pubmed(nodo: ET.Element | None) -> tuple[int | None, int | None, str]:
    if nodo is None:
        return None, None, ""

    año_str = (nodo.findtext("Year") or "").strip()
    año = int(año_str) if año_str.isdigit() else None
    mes = _parsear_mes_pubmed(nodo.findtext("Month"))

    partes = [
        valor.strip()
        for tag in ("Year", "Month", "Day")
        if (valor := nodo.findtext(tag)) and valor.strip()
    ]

    for tag in ("Season", "MedlineDate"):
        if año is not None and mes is not None:
            break
        raw = (nodo.findtext(tag) or "").strip()
        if not raw:
            continue
        if tag == "Season" or not partes:
            partes.append(raw)
        if año is None and (m_año := re.search(r"\b(\d{4})\b", raw)):
            año = int(m_año.group(1))
        if mes is None and (m_mes := re.search(r"\b([A-Za-z]{3,9})\b", raw)):
            mes = _parsear_mes_pubmed(m_mes.group(1))

    return año, mes, "-".join(partes)


def _fecha_canonica_pubmed(art_xml: ET.Element) -> tuple[tuple[int, int] | None, str]:
    pub_año, pub_mes, pub_txt = _extraer_fecha_nodo_pubmed(art_xml.find(".//PubDate"))
    elec_año, elec_mes, elec_txt = _extraer_fecha_nodo_pubmed(
        art_xml.find('.//ArticleDate[@DateType="Electronic"]')
    )

    if pub_año and pub_mes:
        return (pub_año, pub_mes), pub_txt
    if elec_año and elec_mes:
        return (elec_año, elec_mes), elec_txt
    if pub_año:
        return (pub_año, 1), pub_txt
    return None, pub_txt or elec_txt


def buscar_pubmed(sesion: requests.Session, año: int, mes: int) -> list[Articulo]:
    logger.info(f"[PubMed] Buscando artículos para {año}-{mes:02d}...")
    ultimo_dia = calendar.monthrange(año, mes)[1]
    rango = f"{año}/{mes:02d}/01[Date - Publication]:{año}/{mes:02d}/{ultimo_dia:02d}[Date - Publication]"
    termino = f'"{FACULTAD}" AND "{INSTITUCION}" AND {rango}'

    try:
        resp = sesion.get(
            f"{URL_PUBMED}/esearch.fcgi?db=pubmed&term={quote(termino)}&retmax=100&retmode=json",
            timeout=10,
        )
        resp.raise_for_status()
        ids = resp.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            logger.info("[PubMed] No se encontraron artículos.")
            return []

        resp = sesion.get(
            f"{URL_PUBMED}/efetch.fcgi?db=pubmed&id={','.join(ids)}&retmode=xml",
            timeout=10,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
    except (requests.RequestException, ET.ParseError) as err:
        logger.error(f"[PubMed] Error en consulta: {err}")
        return []

    articulos = []
    omitidos = 0

    for art_xml in root.findall(".//PubmedArticle"):
        fecha_canon, fecha_txt = _fecha_canonica_pubmed(art_xml)
        if fecha_canon is not None and fecha_canon != (año, mes):
            omitidos += 1
            continue

        autores = []
        for autor in art_xml.findall(".//Author"):
            if apellido := autor.findtext("LastName"):
                nombre = autor.findtext("ForeName")
                autores.append(f"{nombre} {apellido}" if nombre else apellido)

        doi = normalizar_doi(art_xml.findtext(".//ELocationID[@EIdType='doi']") or "")
        revista = (art_xml.findtext(".//Title") or "").strip()
        resumen_raw = " ".join(
            "".join(el.itertext()).strip() for el in art_xml.findall(".//AbstractText")
        )

        articulos.append(
            Articulo(
                fuente="PubMed",
                titulo=(art_xml.findtext(".//ArticleTitle") or "").strip(),
                autores="; ".join(autores) if autores else "Sin autores",
                revista=revista,
                fecha=fecha_txt,
                doi=doi,
                pmid=(art_xml.findtext(".//PMID") or "").strip(),
                resumen=limpiar_resumen(resumen_raw),
                graphical_abstract_url=url_graphical_abstract_acs(doi, revista),
            )
        )

    if omitidos:
        logger.info(f"[PubMed] Omitidos {omitidos} artículos fuera de {año}-{mes:02d}.")
    logger.info(f"[PubMed] Encontrados {len(articulos)} artículos.")
    return articulos


def _reconstruir_resumen_openalex(indice_invertido: dict[str, list[int]] | None) -> str:
    if not indice_invertido or not isinstance(indice_invertido, dict):
        return ""
    pares = [
        (pos, palabra)
        for palabra, posiciones in indice_invertido.items()
        for pos in posiciones
    ]
    pares.sort(key=lambda x: x[0])
    return limpiar_resumen(" ".join(palabra for _, palabra in pares))


def _obtener_id_unam_openalex(sesion: requests.Session) -> str | None:
    try:
        resp = sesion.get(
            f"{URL_OPENALEX}/institutions",
            params={"filter": f"display_name.search:{INSTITUCION}", "per-page": 10},
            timeout=15,
        )
        resp.raise_for_status()
        for inst in resp.json().get("results", []):
            nombre = inst.get("display_name", "").lower()
            if "unam" in nombre or INSTITUCION.lower() in nombre:
                return inst["id"].split("openalex.org/")[-1]
    except requests.RequestException as err:
        logger.warning(f"[OpenAlex] No se pudo obtener ID de UNAM: {err}")
    return None


def _autorias_incluyen_fq_openalex(trabajo: dict[str, Any]) -> bool:
    for autoria in trabajo.get("authorships", []):
        nombres_inst = [i.get("display_name", "") for i in autoria.get("institutions", [])]
        raw_affs = autoria.get("raw_affiliation_strings", [])
        if any(es_facultad_quimica(txt) for txt in nombres_inst + raw_affs):
            return True
    return False


def buscar_openalex(sesion: requests.Session, año: int, mes: int) -> list[Articulo]:
    logger.info(f"[OpenAlex] Buscando artículos para {año}-{mes:02d}...")
    ultimo_dia = calendar.monthrange(año, mes)[1]
    filtros = [
        f"from_publication_date:{año}-{mes:02d}-01",
        f"to_publication_date:{año}-{mes:02d}-{ultimo_dia:02d}",
        f"raw_affiliation_strings.search:{FACULTAD}",
    ]
    if id_unam := _obtener_id_unam_openalex(sesion):
        filtros.insert(0, f"institutions.id:{id_unam}")

    try:
        resp = sesion.get(
            f"{URL_OPENALEX}/works",
            params={"filter": ",".join(filtros), "per-page": 200},
            timeout=15,
        )
        resp.raise_for_status()
        resultados = resp.json().get("results", [])
    except requests.RequestException as err:
        logger.error(f"[OpenAlex] Error en consulta: {err}")
        return []

    articulos = []
    for trabajo in resultados:
        fecha = trabajo.get("publication_date", "")
        if not es_mismo_mes(fecha, año, mes) or not _autorias_incluyen_fq_openalex(trabajo):
            continue

        autores = [
            a["author"]["display_name"]
            for a in trabajo.get("authorships", [])
            if a.get("author", {}).get("display_name")
        ]
        source = (trabajo.get("primary_location") or {}).get("source") or {}
        revista = source.get("display_name", "Sin revista")
        doi = normalizar_doi(trabajo.get("doi") or "")

        articulos.append(
            Articulo(
                fuente="OpenAlex",
                titulo=trabajo.get("title") or "Sin título",
                autores="; ".join(autores) if autores else "Sin autores",
                revista=revista,
                fecha=fecha or "Sin fecha",
                doi=doi,
                openalex_id=trabajo.get("id", ""),
                resumen=_reconstruir_resumen_openalex(trabajo.get("abstract_inverted_index")),
                graphical_abstract_url=url_graphical_abstract_acs(doi, revista),
            )
        )

    logger.info(f"[OpenAlex] Encontrados {len(articulos)} artículos.")
    return articulos


def buscar_crossref(sesion: requests.Session, año: int, mes: int) -> list[Articulo]:
    logger.info(f"[CrossRef] Buscando artículos para {año}-{mes:02d}...")
    ultimo_dia = calendar.monthrange(año, mes)[1]
    params = {
        "query.affiliation": f'"{FACULTAD}" "{INSTITUCION}"',
        "filter": f"from-pub-date:{año}-{mes:02d}-01,until-pub-date:{año}-{mes:02d}-{ultimo_dia:02d}",
        "rows": 100,
    }

    try:
        resp = sesion.get(f"{URL_CROSSREF}/works", params=params, timeout=30)
        resp.raise_for_status()
        items = resp.json().get("message", {}).get("items", [])
    except requests.RequestException as err:
        logger.error(f"[CrossRef] Error en consulta: {err}")
        return []

    articulos = []
    for item in items:
        partes_fecha = item.get("published", {}).get("date-parts", [[]])[0]
        if not partes_fecha:
            continue

        pub_año = partes_fecha[0]
        pub_mes = partes_fecha[1] if len(partes_fecha) > 1 else 1
        if (pub_año, pub_mes) != (año, mes):
            continue

        autores_raw = item.get("author", [])
        tiene_fq = any(
            es_facultad_quimica(aff.get("name", ""))
            for autor in autores_raw
            for aff in autor.get("affiliation", [])
        )
        if not tiene_fq:
            continue

        autores = [
            f"{a.get('given', '')} {a.get('family', '')}".strip()
            for a in autores_raw
        ]
        titulos = item.get("title") or ["Sin título"]
        revistas = item.get("container-title") or ["Sin revista"]
        revista = revistas[0] if isinstance(revistas, list) else revistas
        doi = normalizar_doi(item.get("DOI", ""))

        if len(partes_fecha) >= 3:
            fecha_str = "-".join(str(p) for p in partes_fecha[:3])
        elif len(partes_fecha) == 2:
            fecha_str = f"{partes_fecha[0]}-{partes_fecha[1]:02d}"
        else:
            fecha_str = str(partes_fecha[0])

        articulos.append(
            Articulo(
                fuente="CrossRef",
                titulo=titulos[0] if isinstance(titulos, list) else titulos,
                autores="; ".join(a for a in autores if a) or "Sin autores",
                revista=revista,
                fecha=fecha_str,
                doi=doi,
                resumen=limpiar_resumen(item.get("abstract") or ""),
                graphical_abstract_url=url_graphical_abstract_acs(doi, revista),
            )
        )

    logger.info(f"[CrossRef] Encontrados {len(articulos)} artículos.")
    return articulos


# =============================================================================
# DEDUPLICACIÓN Y SALIDA
# =============================================================================

def cargar_dois_historicos(año_limite: int, mes_limite: int) -> set[str]:
    dois = set()
    if not DIRECTORIO_SALIDA.exists():
        return dois

    for ruta in DIRECTORIO_SALIDA.glob("articulos_FQ_UNAM_*.csv"):
        match = PATRON_CSV_HISTORICO.match(ruta.name)
        if not match:
            continue

        archivo_año, archivo_mes = int(match.group(1)), int(match.group(2))
        if (archivo_año, archivo_mes) >= (año_limite, mes_limite):
            continue

        try:
            with ruta.open(encoding="utf-8") as f:
                for fila in csv.DictReader(f):
                    if doi := (fila.get("doi") or "").strip().lower():
                        dois.add(doi)
        except OSError as err:
            logger.warning(f"No se pudo leer {ruta}: {err}")

    return dois


def deduplicar_articulos(
    articulos: list[Articulo],
    dois_historicos: set[str],
) -> tuple[list[Articulo], int, int]:
    vistos = set(dois_historicos)
    unicos = []
    dup_mes = 0
    dup_prev = 0

    for art in articulos:
        doi = art.doi.strip().lower()
        if doi and doi in vistos:
            if doi in dois_historicos:
                dup_prev += 1
            else:
                dup_mes += 1
            continue

        if doi:
            vistos.add(doi)
        unicos.append(art)

    return unicos, dup_mes, dup_prev


def guardar_csv(articulos: list[Articulo], año: int, mes: int) -> Path:
    DIRECTORIO_SALIDA.mkdir(parents=True, exist_ok=True)
    ruta = DIRECTORIO_SALIDA / f"articulos_FQ_UNAM_{año}_{mes:02d}.csv"

    with ruta.open(mode="w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=CAMPOS_CSV)
        escritor.writeheader()
        for art in articulos:
            escritor.writerow(asdict(art))

    logger.info(f"Resultados guardados en: {ruta.resolve()}")
    return ruta


def imprimir_resumen(articulos: list[Articulo], año: int, mes: int) -> None:
    if not articulos:
        logger.warning("No se encontraron artículos.")
        return

    por_revista: dict[str, list[Articulo]] = defaultdict(list)
    for art in articulos:
        por_revista[art.revista or "Sin revista"].append(art)

    print(f"\n{'=' * 80}")
    print(f"📰 ARTÍCULOS DE LA FACULTAD DE QUÍMICA UNAM - {año} {calendar.month_name[mes]}")
    print(f"{'=' * 80}\n")

    for revista, grupo in por_revista.items():
        print(f"\n📖 {revista} ({len(grupo)} artículo(s))")
        print("-" * 60)
        for i, art in enumerate(grupo, 1):
            print(f"\n  {i}. {art.titulo}")
            print(f"     📅 Fecha: {art.fecha}")
            print(f"     👥 Autores: {art.autores}")
            print(f"     🌐 Fuente: {art.fuente}")
            if art.doi:
                print(f"     🔗 DOI: {art.doi}")
            if art.pmid:
                print(f"     🆔 PMID: {art.pmid}")
            if art.openalex_id:
                print(f"     🆔 OpenAlex: {art.openalex_id}")
            if art.resumen:
                print(f"     📝 Resumen: {art.resumen[:200]}...")


# =============================================================================
# PUNTO DE ENTRADA
# =============================================================================

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Buscar artículos científicos de la Facultad de Química UNAM."
    )
    parser.add_argument("año", type=int, nargs="?", help="Año de búsqueda (ej: 2026)")
    parser.add_argument("mes", type=int, nargs="?", help="Mes de búsqueda (1-12)")
    args = parser.parse_args()

    if args.año is None or args.mes is None:
        año, mes = obtener_mes_anterior()
        logger.info(f"Usando mes anterior: {año}-{mes:02d}")
    elif not 1 <= args.mes <= 12:
        logger.error("El mes debe estar entre 1 y 12.")
        sys.exit(1)
    else:
        año, mes = args.año, args.mes

    logger.info(f"Buscando artículos para {año}-{mes:02d}")

    with crear_sesion_http() as sesion:
        todos = (
            buscar_pubmed(sesion, año, mes)
            + buscar_openalex(sesion, año, mes)
            + buscar_crossref(sesion, año, mes)
        )

    logger.info(f"Revisa manualmente: {URL_REPOSITORIO_UNAM}")

    dois_historicos = cargar_dois_historicos(año, mes)
    unicos, dup_mes, dup_prev = deduplicar_articulos(todos, dois_historicos)

    if dup_mes:
        logger.info(f"Eliminados {dup_mes} duplicados del mismo mes.")
    if dup_prev:
        logger.info(f"Omitidos {dup_prev} artículos ya registrados en meses anteriores.")

    if unicos:
        guardar_csv(unicos, año, mes)

    imprimir_resumen(unicos, año, mes)


if __name__ == "__main__":
    main()
