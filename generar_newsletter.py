"""Genera un newsletter mensual en HTML (2 columnas, apto para email) desde un CSV.

Este script toma un archivo CSV generado por buscar_articulos_fq_unam.py,
clasifica los artículos según el departamento académico de la Facultad de Química
(UNAM) asociado a cada revista y produce un newsletter en formato HTML apto para
correo electrónico.

Uso:
    python generar_newsletter.py                              # Mes anterior, todas las revistas
    python generar_newsletter.py --fecha 2026-12             # Diciembre 2026
    python generar_newsletter.py --fecha 2026-12 --revistas "JCTC,Accounts of chemical research"
    python generar_newsletter.py --fecha 2026-12 --departamentos "Fisicoquímica,Química Orgánica"
    python generar_newsletter.py --comentario "Hola, este es el boletín de diciembre..."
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
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple


# =============================================================================
# CONFIGURACIÓN Y CLASIFICACIÓN POR DEPARTAMENTO
# =============================================================================

ORDEN_DEPARTAMENTOS: List[str] = [
    "Física y Química Teórica",
    "Fisicoquímica",
    "Alimentos y Biotecnología",
    "Biología",
    "Bioquímica",
    "Farmacia",
    "Ingeniería Metalúrgica",
    "Ingeniería Química",
    "Matemáticas",
    "Química Analítica",
    "Química Inorgánica y Nuclear",
    "Química Orgánica",
    "Otros",
]

# Departamentos que nunca deben enviarse al bloque final de emparejamiento,
# respetando siempre su posición prioritaria arriba aunque tengan 1 artículo.
DEPARTAMENTOS_PRIORITARIOS: Tuple[str, ...] = (
    "Física y Química Teórica",
    "Fisicoquímica",
)

JOURNAL_A_DEPARTAMENTO: Dict[str, str] = {
    # --- Alimentos y Biotecnología ---
    "acs food science & technology": "Alimentos y Biotecnología",
    "alimentación y ciencia de los alimentos": "Alimentos y Biotecnología",
    "biocatalysis and agricultural biotechnology": "Alimentos y Biotecnología",
    "biocatalysis and biotransformation": "Alimentos y Biotecnología",
    "biomass conversion and biorefinery": "Alimentos y Biotecnología",
    "bioresource technology reports": "Alimentos y Biotecnología",
    "biotechnology reports": "Alimentos y Biotecnología",
    "carbohydrate polymer technologies and applications": "Alimentos y Biotecnología",
    "current developments in nutrition": "Alimentos y Biotecnología",
    "food chemistry advances": "Alimentos y Biotecnología",
    "food frontiers": "Alimentos y Biotecnología",
    "food science & nutrition": "Alimentos y Biotecnología",
    "foods (basel, switzerland)": "Alimentos y Biotecnología",
    "journal of food measurement & characterization": "Alimentos y Biotecnología",
    "journal of food process engineering": "Alimentos y Biotecnología",
    "nutrients": "Alimentos y Biotecnología",

    # --- Biología ---
    "american journal of human biology : the official journal of the human biology council": "Biología",
    "biology of reproduction": "Biología",
    "biorxiv (cold spring harbor laboratory)": "Biología",
    "communications biology": "Biología",
    "conservation physiology": "Biología",
    "g3 genes genomes genetics": "Biología",
    "hormones and behavior": "Biología",
    "isme communications": "Biología",
    "microbial genomics": "Biología",
    "microbiology resource announcements": "Biología",
    "mycoses": "Biología",
    "pathogens (basel, switzerland)": "Biología",
    "persoonia - molecular phylogeny and evolution of fungi": "Biología",
    "physiologia plantarum": "Biología",
    "plant biology (stuttgart, germany)": "Biología",
    "stem cell reviews and reports": "Biología",
    "tissue and cell": "Biología",

    # --- Bioquímica ---
    "advances in experimental medicine and biology": "Bioquímica",
    "archives of biochemistry and biophysics": "Bioquímica",
    "biopolymers": "Bioquímica",
    "cell stress & chaperones": "Bioquímica",
    "frontiers in chemical biology": "Bioquímica",
    "international journal of biological macromolecules": "Bioquímica",
    "metallomics : integrated biometal science": "Bioquímica",
    "methods in molecular biology (clifton, n.j.)": "Bioquímica",

    # --- Farmacia ---
    "chemmedchem": "Farmacia",
    "fitoterapia": "Farmacia",
    "journal of ethnopharmacology": "Farmacia",
    "marine drugs": "Farmacia",
    "pharmaceutics": "Farmacia",
    "planta medica": "Farmacia",
    "rsc pharmaceutics": "Farmacia",

    # --- Física y Química Teórica ---
    "computational and theoretical chemistry": "Física y Química Teórica",
    "journal of chemical theory and computation": "Física y Química Teórica",
    "journal of computational chemistry": "Física y Química Teórica",
    "structural chemistry": "Física y Química Teórica",
    "the journal of chemical physics": "Física y Química Teórica",

    # --- Fisicoquímica ---
    "accounts of chemical research": "Fisicoquímica",
    "chemical thermodynamics and thermal analysis": "Fisicoquímica",
    "chemphotochem": "Fisicoquímica",
    "colloid & polymer science": "Fisicoquímica",
    "crystal growth & design": "Fisicoquímica",
    "journal of molecular liquids": "Fisicoquímica",
    "journal of molecular structure": "Fisicoquímica",
    "physical chemistry chemical physics": "Fisicoquímica",

    # --- Ingeniería Metalúrgica ---
    "metallurgical research & technology": "Ingeniería Metalúrgica",
    "minerals engineering": "Ingeniería Metalúrgica",

    # --- Ingeniería Química ---
    "acs applied polymer materials": "Ingeniería Química",
    "energies": "Ingeniería Química",
    "energy conversion and management": "Ingeniería Química",
    "fluids": "Ingeniería Química",
    "journal of industrial and engineering chemistry": "Ingeniería Química",
    "korea-australia rheology journal": "Ingeniería Química",
    "polymers": "Ingeniería Química",
    "processes": "Ingeniería Química",
    "reaction chemistry & engineering": "Ingeniería Química",
    "the canadian journal of chemical engineering": "Ingeniería Química",
    "theoretical and computational fluid dynamics": "Ingeniería Química",

    # --- Química Analítica ---
    "analytical chemistry": "Química Analítica",
    "electroanalysis": "Química Analítica",
    "journal of chromatography a": "Química Analítica",
    "magnetic resonance in chemistry : mrc": "Química Analítica",
    "sensors": "Química Analítica",

    # --- Química Inorgánica y Nuclear ---
    "catalysts": "Química Inorgánica y Nuclear",
    "chemcatchem": "Química Inorgánica y Nuclear",
    "dalton transactions": "Química Inorgánica y Nuclear",
    "european journal of inorganic chemistry": "Química Inorgánica y Nuclear",
    "inorganica chimica acta": "Química Inorgánica y Nuclear",
    "journal of inorganic biochemistry": "Química Inorgánica y Nuclear",
    "journal of materials chemistry c": "Química Inorgánica y Nuclear",

    # --- Química Orgánica ---
    "advanced synthesis & catalysis": "Química Orgánica",
    "journal of heterocyclic chemistry": "Química Orgánica",
    "journal of natural products": "Química Orgánica",
    "molecules (basel, switzerland)": "Química Orgánica",
    "organic & biomolecular chemistry": "Química Orgánica",
    "steroids": "Química Orgánica",
    "synthesis": "Química Orgánica",

    # --- Otros ---
    "acs omega": "Otros",
    "chemistryselect": "Otros",
    "new journal of chemistry": "Otros",
    "proceedings of the national academy of sciences of the united states of america": "Otros",
    "scientific reports": "Otros",
    "cienciacierta": "Otros",
    "international journal of exact sciences": "Otros",
    "educación química": "Otros",
    "journal of chemical education": "Otros",
    "aims materials science": "Otros",
    "applied clay science": "Otros",
    "materials today communications": "Otros",
    "materials today energy": "Otros",
    "mrs advances": "Otros",
    "nanoscale": "Otros",
    "archives of medical research": "Otros",
    "clinical rheumatology": "Otros",
    "european journal of clinical microbiology & infectious diseases": "Otros",
    "gaceta medica de mexico": "Otros",
    "health science reports": "Otros",
    "preventive veterinary medicine": "Otros",
    "bulletin of environmental contamination and toxicology": "Otros",
    "egu general assembly conference abstracts": "Otros",
    "journal of contaminant hydrology": "Otros",
    "journal of marine science and engineering": "Otros",
    "urban science": "Otros",
    "elsevier ebooks": "Otros",
    "springer ebooks": "Otros",
    "ssrn electronic journal": "Otros",
}


@dataclass
class Config:
    """Configuración centralizada para el generador de newsletter."""
    
    # --- Directorios ---
    DIRECTORIO_RESULTADOS = "resultados"
    
    # --- Colores (identidad visual UNAM) ---
    COLOR_PRIMARIO = "#002E6C"      # Azul UNAM
    COLOR_DORADO = "#B88402"        # Dorado UNAM para métricas del resumen
    COLOR_VERDE_LINEA = "#A4D781"   # Verde para la línea inferior de todas las secciones
    COLOR_SECUNDARIO = "#e74c3c"    # Rojo para enlaces y acentos
    COLOR_FONDO = "#ffffff"         # Blanco
    COLOR_FONDO_CARD = "#f9f9f9"    # Gris muy claro para tarjetas
    COLOR_TEXTO = "#333333"         # Negro
    COLOR_TEXTO_CLARO = "#666666"   # Gris para texto secundario
    COLOR_BORDE = "#e0e0e0"         # Gris claro para bordes
    
    # --- Dimensiones ---
    ANCHO_EMAIL = 680              # Ancho adecuado para 2 columnas en escritorio
    # Cálculo por columna: (680px / 2) - padding exterior (8px * 2) - borde (1px * 2) - padding interno (12px * 2)
    ANCHO_IMAGEN = (ANCHO_EMAIL // 2) - 42
    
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
    """Representa un artículo para el newsletter."""
    fuente: str
    titulo: str
    autores: str
    revista: str
    fecha: str
    doi: str
    departamento: str = "Otros"
    pmid: str = ""
    resumen: str = ""
    openalex_id: str = ""
    graphical_abstract_url: str = ""


# =============================================================================
# FUNCIONES DE UTILIDAD
# =============================================================================

def clasificar_journal(nombre_journal: Optional[str]) -> str:
    """Normaliza el nombre de la revista y devuelve su departamento asignado."""
    if not nombre_journal:
        return "Otros"
    clave = html.unescape(nombre_journal).strip().lower()
    return JOURNAL_A_DEPARTAMENTO.get(clave, "Otros")


def obtener_mes_anterior() -> tuple:
    """Devuelve una tupla (año, mes) del mes anterior al actual."""
    ultimo_dia = datetime.now().replace(day=1) - timedelta(days=1)
    return ultimo_dia.year, ultimo_dia.month


def parsear_fecha(texto: str) -> tuple:
    """Parsea una fecha en formato 'YYYY-MM', 'YYYY MM' o 'YYYY'."""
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
    """Normaliza un DOI a formato URL completo."""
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
    """Lee artículos desde un archivo CSV y asigna su departamento."""
    if not os.path.exists(ruta):
        raise FileNotFoundError(f"Archivo no encontrado: {ruta}")
    
    articulos = []
    with open(ruta, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for fila in reader:
            revista = fila.get("revista", "Sin revista")
            articulo = Articulo(
                fuente=fila.get("fuente", ""),
                titulo=fila.get("titulo", "Sin título"),
                autores=fila.get("autores", "Sin autores"),
                revista=revista,
                fecha=fila.get("fecha", "Sin fecha"),
                doi=normalizar_doi(fila.get("doi", "")),
                departamento=clasificar_journal(revista),
                pmid=fila.get("pmid", ""),
                resumen=fila.get("resumen", ""),
                openalex_id=fila.get("openalex_id", ""),
                graphical_abstract_url=fila.get("graphical_abstract_url", ""),
            )
            articulos.append(articulo)
    
    logger.info(f"Leídos {len(articulos)} artículos desde {ruta}")
    return articulos


def filtrar_por_revistas(articulos: List[Articulo], revistas: List[str]) -> List[Articulo]:
    """Filtra artículos por nombre de revista."""
    patrones = [r.strip().lower() for r in revistas if r.strip()]
    
    if not patrones:
        return articulos
    
    articulos_filtrados = [
        art for art in articulos
        if any(p in html.unescape(art.revista).lower() for p in patrones)
    ]
    
    logger.info(
        f"Filtrados {len(articulos_filtrados)} artículos "
        f"de {len(articulos)} (revistas: {', '.join(patrones)})"
    )
    return articulos_filtrados


def filtrar_por_departamentos(articulos: List[Articulo], departamentos: List[str]) -> List[Articulo]:
    """Filtra artículos por departamento académico."""
    patrones = [d.strip().lower() for d in departamentos if d.strip()]
    
    if not patrones:
        return articulos
    
    articulos_filtrados = [
        art for art in articulos
        if any(p in art.departamento.lower() for p in patrones)
    ]
    
    logger.info(
        f"Filtrados {len(articulos_filtrados)} artículos "
        f"de {len(articulos)} (departamentos: {', '.join(patrones)})"
    )
    return articulos_filtrados


# =============================================================================
# GENERACIÓN DE HTML
# =============================================================================

class GeneradorHTML:
    """Genera el HTML del newsletter a dos columnas agrupado por departamento."""
    
    def __init__(self):
        """Inicializa el generador HTML."""
        self.config = config
    
    def _escape(self, texto: str) -> str:
        """Desescapa entidades previas y escapa texto limpiamente para HTML."""
        return html.escape(html.unescape(texto)) if texto else ""

    def _formatear_texto_editor(self, texto: str) -> str:
        """Escapa el texto del editor y convierte **negritas** a <strong>."""
        escapado = self._escape(texto)
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escapado)

    def renderizar_comentario_editor(self, comentario: str) -> str:
        """Genera la sección 'Comentario del Editor' cuando se proporciona texto."""
        texto_normalizado = comentario.replace("\\n", "\n").strip()
        parrafos_crudos = [p.strip() for p in texto_normalizado.splitlines() if p.strip()]

        parrafos_html = []
        for idx, parrafo in enumerate(parrafos_crudos):
            margen = "12px 0 0 0" if idx == 0 else "10px 0 0 0"
            contenido = self._formatear_texto_editor(parrafo)
            parrafos_html.append(
                f'            <p style="margin: {margen}; font-size: 14px; line-height: 1.6; '
                f'color: {self.config.COLOR_TEXTO};">{contenido}</p>'
            )

        cuerpo_parrafos = "\n".join(parrafos_html)

        return f"""        <!-- Comentario del Editor -->
        <tr>
          <td style="padding: 25px 8px 4px 8px;">
            <h2 style="margin: 0; color: {self.config.COLOR_PRIMARIO}; 
                       font-size: 18px; font-family: Arial, sans-serif; 
                       border-bottom: 2px solid {self.config.COLOR_VERDE_LINEA}; 
                       padding-bottom: 8px;">Comentario del Editor</h2>
{cuerpo_parrafos}
          </td>
        </tr>"""

    def renderizar_resumen_boletin(self, articulos: List[Articulo], mes: int) -> str:
        """Genera la sección 'Resumen de este boletín' con métricas generales."""
        total_articulos = len(articulos)
        revistas_unicas = {
            (html.unescape(art.revista).strip().lower() if art.revista else "sin revista")
            for art in articulos
        }
        total_revistas = len(revistas_unicas)
        mes_nombre = self._escape(self.config.MESES.get(mes, "Este boletín"))

        return f"""        <!-- Resumen de este boletín -->
        <tr>
          <td style="padding: 25px 8px 0 8px;">
            <h2 style="margin: 0; color: {self.config.COLOR_DORADO}; 
                       font-size: 18px; font-family: Arial, sans-serif; 
                       border-bottom: 2px solid {self.config.COLOR_VERDE_LINEA}; 
                       padding-bottom: 8px;">Resumen de este boletín</h2>
          </td>
        </tr>
        <tr>
          <td style="padding: 14px 8px 6px 8px;">
            <!-- Tarjeta superior de métricas (3 columnas) -->
            <table width="100%" border="0" cellspacing="0" cellpadding="0" 
                   bgcolor="{self.config.COLOR_FONDO_CARD}" 
                   style="border: 1px solid {self.config.COLOR_BORDE}; border-collapse: collapse; table-layout: fixed;">
              <tr>
                <td width="34%" align="center" valign="middle" 
                    style="padding: 18px 8px; border-right: 1px solid {self.config.COLOR_BORDE};">
                  <div style="font-size: 20px; font-weight: bold; color: {self.config.COLOR_PRIMARIO}; line-height: 1.2;">
                    {mes_nombre}
                  </div>
                  <div style="margin-top: 4px; font-size: 12px; color: {self.config.COLOR_TEXTO_CLARO};">
                    Publicaciones
                  </div>
                </td>
                <td width="33%" align="center" valign="middle" 
                    style="padding: 18px 8px; border-right: 1px solid {self.config.COLOR_BORDE};">
                  <div style="font-size: 22px; font-weight: bold; color: {self.config.COLOR_DORADO}; line-height: 1.2;">
                    {total_articulos}
                  </div>
                  <div style="margin-top: 4px; font-size: 12px; color: {self.config.COLOR_TEXTO_CLARO};">
                    Artículos
                  </div>
                </td>
                <td width="33%" align="center" valign="middle" 
                    style="padding: 18px 8px;">
                  <div style="font-size: 22px; font-weight: bold; color: {self.config.COLOR_DORADO}; line-height: 1.2;">
                    {total_revistas}
                  </div>
                  <div style="margin-top: 4px; font-size: 12px; color: {self.config.COLOR_TEXTO_CLARO};">
                    Revistas
                  </div>
                </td>
              </tr>
            </table>
          </td>
        </tr>"""

    def _renderizar_caja_articulo(self, articulo: Articulo) -> str:
        """Genera la tabla interna (tarjeta) de un artículo sin el <td> contenedor."""
        titulo = self._escape(articulo.titulo)
        autores = self._escape(articulo.autores)
        revista_esc = self._escape(articulo.revista)
        
        doi_url = articulo.doi if articulo.doi.startswith("http") else articulo.doi
        doi_display = self._escape(articulo.doi)
        imagen_url = articulo.graphical_abstract_url.strip()
        
        bloque_img = ""
        if imagen_url:
            bloque_img = (
                f'\n                      <p style="margin: 8px 0; text-align: center;">'
                f'<img src="{imagen_url}" alt="Graphical Abstract" '
                f'width="{self.config.ANCHO_IMAGEN}" '
                f'style="max-width: 100%; width: auto; height: auto; '
                f'display: block; margin: 0 auto; border: 0;" /></p>'
            )
        
        bloque_autores = ""
        if autores:
            bloque_autores = (
                f'\n                      <p style="margin: 5px 0; font-size: 13px; '
                f'color: {self.config.COLOR_TEXTO_CLARO};">'
                f'<strong>Autores:</strong> {autores}</p>'
            )
        
        bloque_doi = ""
        if doi_url:
            bloque_doi = (
                f'\n                      <p style="margin: 5px 0 0 0; font-size: 13px; '
                f'color: {self.config.COLOR_TEXTO_CLARO}; word-break: break-all;">'
                f'<strong>DOI:</strong> <a href="{doi_url}" target="_blank">'
                f'<font color="{self.config.COLOR_SECUNDARIO}" '
                f'style="text-decoration: none; font-weight: bold;">'
                f'{doi_display}</font></a></p>'
            )
        
        return f"""                  <table width="100%" border="0" cellspacing="0" cellpadding="0" 
                         bgcolor="{self.config.COLOR_FONDO_CARD}" 
                         style="border: 1px solid {self.config.COLOR_BORDE}; border-collapse: collapse;">
                    <tr><td style="padding: 12px; word-wrap: break-word; overflow-wrap: break-word;">
                      <h3 style="margin: 0 0 8px 0; color: {self.config.COLOR_TEXTO}; font-size: 15px; line-height: 1.35;">{titulo}</h3>{bloque_img}
                      <p style="margin: 5px 0; font-size: 13px; color: {self.config.COLOR_TEXTO_CLARO};">
                        <strong>Revista:</strong> 
                        <font color="{self.config.COLOR_PRIMARIO}"><i><b>{revista_esc}</b></i></font>
                      </p>{bloque_autores}{bloque_doi}
                    </td></tr>
                  </table>"""
    
    def renderizar_celda_tarjeta(self, articulo: Optional[Articulo]) -> str:
        """Genera el HTML de una celda (<td>) con la tarjeta de un artículo."""
        if articulo is None:
            return '                <td class="columna-articulo" width="50%" valign="top" style="padding: 8px;"></td>'

        caja_html = self._renderizar_caja_articulo(articulo)
        return f"""                <td class="columna-articulo" width="50%" valign="top" style="padding: 8px;">
{caja_html}
                </td>"""

    def renderizar_celda_departamento_unitario(self, item: Optional[Tuple[str, Articulo]]) -> str:
        """Genera una celda (<td>) de 50% de ancho con el título del departamento y su único artículo."""
        if item is None:
            return '                <td class="columna-articulo" width="50%" valign="top" style="padding: 8px;"></td>'

        departamento, articulo = item
        depto_esc = self._escape(departamento)
        caja_html = self._renderizar_caja_articulo(articulo)

        return f"""                <td class="columna-articulo" width="50%" valign="top" style="padding: 15px 8px 8px 8px;">
                  <h2 style="margin: 0 0 12px 0; color: {self.config.COLOR_PRIMARIO}; 
                             font-size: 18px; font-family: Arial, sans-serif; 
                             border-bottom: 2px solid {self.config.COLOR_VERDE_LINEA}; 
                             padding-bottom: 6px; word-wrap: break-word;">{depto_esc}</h2>
{caja_html}
                </td>"""
    
    def renderizar_seccion_departamento(self, departamento: str, articulos: List[Articulo]) -> str:
        """Genera el HTML de una sección por departamento con tarjetas en 2 columnas."""
        articulos_ordenados = sorted(articulos, key=lambda a: html.unescape(a.revista).lower())
        
        filas = []
        for i in range(0, len(articulos_ordenados), 2):
            art_izq = articulos_ordenados[i]
            art_der = articulos_ordenados[i + 1] if (i + 1) < len(articulos_ordenados) else None
            
            celda_izq = self.renderizar_celda_tarjeta(art_izq)
            celda_der = self.renderizar_celda_tarjeta(art_der)
            
            filas.append(f"              <tr>\n{celda_izq}\n{celda_der}\n              </tr>")
        
        tarjetas_html = "\n".join(filas)
        depto_esc = self._escape(departamento)
        
        return f"""        <tr>
          <td style="padding: 25px 8px 0 8px;">
            <h2 style="margin: 0; color: {self.config.COLOR_PRIMARIO}; 
                       font-size: 20px; font-family: Arial, sans-serif; 
                       border-bottom: 2px solid {self.config.COLOR_VERDE_LINEA}; 
                       padding-bottom: 8px;">{depto_esc}</h2>
          </td>
        </tr>
        <tr>
          <td style="padding: 6px 0;">
            <table width="100%" border="0" cellspacing="0" cellpadding="0" 
                   style="border-collapse: collapse; table-layout: fixed;">
{tarjetas_html}
            </table>
          </td>
        </tr>"""

    def renderizar_departamentos_unitarios(self, deptos_unitarios: List[Tuple[str, Articulo]]) -> str:
        """Genera filas de 2 columnas colocando un departamento de 1 artículo al lado de otro."""
        filas = []
        for i in range(0, len(deptos_unitarios), 2):
            item_izq = deptos_unitarios[i]
            item_der = deptos_unitarios[i + 1] if (i + 1) < len(deptos_unitarios) else None

            celda_izq = self.renderizar_celda_departamento_unitario(item_izq)
            celda_der = self.renderizar_celda_departamento_unitario(item_der)

            filas.append(f"              <tr>\n{celda_izq}\n{celda_der}\n              </tr>")

        filas_html = "\n".join(filas)
        return f"""        <tr>
          <td style="padding: 10px 0;">
            <table width="100%" border="0" cellspacing="0" cellpadding="0" 
                   style="border-collapse: collapse; table-layout: fixed;">
{filas_html}
            </table>
          </td>
        </tr>"""
    
    def generar_html_completo(
        self, 
        articulos: List[Articulo], 
        año: int, 
        mes: int,
        comentario_editor: Optional[str] = None
    ) -> str:
        """Genera el HTML completo del newsletter agrupado por departamento."""
        grupos: Dict[str, List[Articulo]] = defaultdict(list)
        for art in articulos:
            grupos[art.departamento].append(art)
        
        orden_claves = list(ORDEN_DEPARTAMENTOS) + [
            d for d in grupos.keys() if d not in ORDEN_DEPARTAMENTOS
        ]
        
        secciones = []
        if comentario_editor and comentario_editor.strip():
            secciones.append(self.renderizar_comentario_editor(comentario_editor))
        
        secciones.append(self.renderizar_resumen_boletin(articulos, mes))
        deptos_unitarios: List[Tuple[str, Articulo]] = []

        for depto in orden_claves:
            arts = grupos.get(depto, [])
            if not arts:
                continue
            # Mantener siempre arriba los departamentos prioritarios aunque tengan 1 artículo
            if len(arts) == 1 and depto not in DEPARTAMENTOS_PRIORITARIOS:
                deptos_unitarios.append((depto, arts[0]))
            else:
                secciones.append(self.renderizar_seccion_departamento(depto, arts))
        
        if deptos_unitarios:
            secciones.append(self.renderizar_departamentos_unitarios(deptos_unitarios))
        
        mes_nombre = self.config.MESES.get(mes, "")
        fecha_legible = self._escape(f"{mes_nombre} {año}")
        
        cuerpo = "\n".join(secciones)
        
        return f"""<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta http-equiv="X-UA-Compatible" content="IE=edge" />
<title>Newsletter - Facultad de Química UNAM</title>
<style type="text/css">
  @media only screen and (max-width: 600px) {{
    .contenedor-principal {{
      width: 100% !important;
    }}
    .columna-articulo {{
      display: block !important;
      width: 100% !important;
      box-sizing: border-box !important;
    }}
  }}
</style>
</head>
<body style="margin: 0; padding: 0; font-family: Arial, sans-serif; 
             line-height: 1.5; color: {self.config.COLOR_TEXTO}; 
             background-color: {self.config.COLOR_FONDO};">
<table width="100%" border="0" cellspacing="0" cellpadding="0" 
       bgcolor="{self.config.COLOR_FONDO}" style="border-collapse: collapse;">
  <tr>
    <td align="center" valign="top">
      <table class="contenedor-principal" width="{self.config.ANCHO_EMAIL}" border="0" cellspacing="0" cellpadding="0" 
             style="border-collapse: collapse; table-layout: fixed;">
        <!-- Encabezado -->
        <tr>
          <td bgcolor="{self.config.COLOR_PRIMARIO}" 
              style="padding: 20px; text-align: center;">
            <h1 style="margin: 0; color: white; font-size: 24px; font-family: Arial, sans-serif;">
              📰 Newsletter
            </h1>
            <p style="margin: 10px 0 0 0; color: white; font-size: 16px; 
                      font-family: Arial, sans-serif;">
              <b>Facultad de Química, UNAM</b>
            </p>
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
    """Función principal del script."""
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
        "--departamentos",
        help="Departamentos a filtrar, separados por coma (ej: 'Fisicoquímica,Química Orgánica')"
    )
    parser.add_argument(
        "--fecha",
        help="Fecha en formato YYYY-MM o 'YYYY MM' (default: mes anterior)"
    )
    parser.add_argument(
        "--comentario",
        "--comentario-editor",
        dest="comentario",
        help="Texto opcional para activar la sección 'Comentario del Editor'. Usa \\n para separar párrafos y **texto** para negritas."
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
    
    # Filtrar por revistas o departamentos si se especifica
    if args.revistas:
        articulos = filtrar_por_revistas(articulos, args.revistas.split(","))
    if args.departamentos:
        articulos = filtrar_por_departamentos(articulos, args.departamentos.split(","))
    
    # Verificar que hay artículos
    if not articulos:
        logger.warning("⚠️ No se encontraron artículos para generar el newsletter.")
        sys.exit(1)
    
    # Generar HTML
    generador = GeneradorHTML()
    contenido_html = generador.generar_html_completo(
        articulos,
        año,
        mes,
        comentario_editor=args.comentario
    )
    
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
