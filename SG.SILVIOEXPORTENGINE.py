from qgis.core import (
    QgsProject, QgsVectorLayer, QgsCoordinateReferenceSystem, QgsRectangle,
    Qgis, QgsMapSettings, QgsDxfExport, QgsVectorFileWriter
)
from qgis.PyQt.QtWidgets import (
    QInputDialog, QFileDialog, QDialog, QVBoxLayout, QListWidget,
    QListWidgetItem, QDialogButtonBox, QMessageBox
)
from qgis.PyQt.QtCore import QFile, QIODevice, QSize
from qgis.utils import iface
import os
import tempfile
import zipfile
import shutil

# =====================================================
# 0) ESCOLHA DO FORMATO
# =====================================================

formato, ok = QInputDialog.getItem(
    None,
    "Formato de exportação",
    "Escolha o formato de saída:",
    ["DXF", "KMZ", "Shapefile (SHP)"],
    0,
    False
)
if not ok:
    raise Exception("Processo cancelado.")

def get_layers_default():
    try:
        sel = iface.layerTreeView().selectedLayers()
    except Exception:
        sel = []
    layers = [l for l in sel if isinstance(l, QgsVectorLayer)]
    if layers:
        return layers
    return [l for l in QgsProject.instance().mapLayers().values()
            if isinstance(l, QgsVectorLayer)]

# =====================================================
# KMZ
# =====================================================
if formato == "KMZ":
    layers = [l for l in QgsProject.instance().mapLayers().values()
              if isinstance(l, QgsVectorLayer)]
    if not layers:
        raise Exception("Nenhuma camada vetorial disponível.")

    kmz_path, _ = QFileDialog.getSaveFileName(
        None, "Salvar KMZ", "camadas.kmz", "KMZ (*.kmz)"
    )
    if not kmz_path:
        raise Exception("Processo cancelado.")
    if not kmz_path.lower().endswith(".kmz"):
        kmz_path += ".kmz"

    temp_dir = tempfile.mkdtemp(prefix="qgis_kmz_")
    transform_context = QgsProject.instance().transformContext()

    kml_files = []

    # Exporta cada camada para um KML próprio
    for lyr in layers:
        kml = os.path.join(temp_dir, f"{lyr.name()}.kml")
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "KML"
        opts.fileEncoding = "UTF-8"

        result = QgsVectorFileWriter.writeAsVectorFormatV3(
            lyr, kml, transform_context, opts
        )
        err = result[0]
        if err == QgsVectorFileWriter.NoError:
            kml_files.append((lyr.name(), os.path.basename(kml)))

    if not kml_files:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise Exception("Falha ao gerar KMLs.")

    # Cria o KML raiz (doc.kml) que referencia todos os demais
    doc_kml = os.path.join(temp_dir, "doc.kml")
    with open(doc_kml, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write('<kml xmlns="http://www.opengis.net/kml/2.2">\n')
        f.write('  <Document>\n')
        f.write('    <name>Camadas exportadas</name>\n')

        for name, file_name in kml_files:
            f.write("    <Folder>\n")
            f.write(f"      <name>{name}</name>\n")
            f.write("      <NetworkLink>\n")
            f.write(f"        <name>{name}</name>\n")
            f.write("        <Link>\n")
            f.write(f"          <href>{file_name}</href>\n")
            f.write("        </Link>\n")
            f.write("      </NetworkLink>\n")
            f.write("    </Folder>\n")

        f.write("  </Document>\n")
        f.write("</kml>\n")

    # Gera o KMZ final
    with zipfile.ZipFile(kmz_path, "w", zipfile.ZIP_DEFLATED) as zf:
        # adiciona doc.kml (tem que ser o primeiro!)
        zf.write(doc_kml, "doc.kml")
        # adiciona todos os KMLs das camadas
        for _, file_name in kml_files:
            zf.write(os.path.join(temp_dir, file_name), file_name)

    shutil.rmtree(temp_dir, ignore_errors=True)
    QMessageBox.information(None, "KMZ", f"KMZ gerado:\n{kmz_path}")
    raise SystemExit

    shutil.rmtree(temp_dir, ignore_errors=True)
    QMessageBox.information(None, "KMZ", f"KMZ gerado:\n{kmz_path}")
    raise SystemExit

# =====================================================
# SHAPEFILE
# =====================================================
if formato.startswith("Shapefile"):
    layers = get_layers_default()
    if not layers:
        raise Exception("Nenhuma camada vetorial disponível.")

    out_dir = QFileDialog.getExistingDirectory(
        None, "Selecionar pasta para Shapefiles"
    )
    if not out_dir:
        raise Exception("Processo cancelado.")

    transform_context = QgsProject.instance().transformContext()

    for lyr in layers:
        shp = os.path.join(out_dir, f"{lyr.name()}.shp")
        base = os.path.splitext(shp)[0]
        for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
            p = base + ext
            if os.path.exists(p):
                os.remove(p)

        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "ESRI Shapefile"
        opts.fileEncoding = "CP1252"

        # <<< CORREÇÃO AQUI >>>
        result = QgsVectorFileWriter.writeAsVectorFormatV3(
            lyr, shp, transform_context, opts
        )
        err = result[0]
        msg = result[1] if len(result) > 1 else ""
        # <<< FIM DA CORREÇÃO >>>

        if err != QgsVectorFileWriter.NoError:
            print("Erro:", lyr.name(), msg)

    QMessageBox.information(None, "SHP", "Shapefiles exportados com sucesso.")
    raise SystemExit

# =====================================================
# SE CHEGOU AQUI → DXF
# =====================================================

# -------------------- Utilitários --------------------

def make_sirgas2000_utm(zone, hemisphere):
    z = int(zone)
    hemi = hemisphere.upper()
    epsg_sul = {
        18: 31978, 19: 31979, 20: 31980, 21: 31981,
        22: 31982, 23: 31983, 24: 31984, 25: 31985
    }
    if hemi == "S" and z in epsg_sul:
        return QgsCoordinateReferenceSystem.fromEpsgId(epsg_sul[z])

    south = "+south" if hemi == "S" else ""
    proj4 = f"+proj=utm +zone={z} {south} +ellps=GRS80 +units=m +no_defs"
    crs = QgsCoordinateReferenceSystem.fromProj4(proj4)
    if not crs.isValid():
        raise Exception("Falha ao criar CRS UTM.")
    return crs

def escolher_camadas():
    layers = [l for l in QgsProject.instance().mapLayers().values()
              if isinstance(l, QgsVectorLayer)]
    if not layers:
        raise Exception("Nenhuma camada vetorial no projeto.")

    modo, ok = QInputDialog.getItem(
        None, "Camadas DXF",
        "Quais camadas exportar?",
        ["Selecionadas no painel", "Todas"],
        0, False
    )
    if not ok:
        raise Exception("Cancelado.")

    if modo.startswith("Selecionadas"):
        sel = iface.layerTreeView().selectedLayers()
        return [l for l in sel if isinstance(l, QgsVectorLayer)]

    return layers

# -------------------- Fluxo DXF --------------------

layers = escolher_camadas()

mode, ok = QInputDialog.getItem(
    None, "CRS do DXF",
    "Sistema de referência:",
    ["SIRGAS 2000 / UTM", "EPSG manual"],
    0, False
)
if not ok:
    raise Exception("Cancelado.")

if mode.startswith("SIRGAS"):
    zone, ok = QInputDialog.getItem(
        None, "Zona UTM", "Zona:", [str(z) for z in range(18, 26)], 5, False
    )
    hemi, ok2 = QInputDialog.getItem(
        None, "Hemisfério", "Hemisfério:", ["S", "N"], 0, False
    )
    if not ok or not ok2:
        raise Exception("Cancelado.")
    target_crs = make_sirgas2000_utm(zone, hemi)
    suffix = f"UTM{zone}{hemi}"
else:
    epsg, ok = QInputDialog.getInt(
        None, "EPSG", "Código EPSG:", 31983
    )
    if not ok:
        raise Exception("Cancelado.")
    target_crs = QgsCoordinateReferenceSystem(f"EPSG:{epsg}")
    suffix = f"EPSG{epsg}"

poly_mode, ok = QInputDialog.getItem(
    None, "Polígonos",
    "Exportar polígonos como:",
    ["Contorno", "HATCH"],
    0, False
)
if not ok:
    raise Exception("Cancelado.")

proj_name = os.path.splitext(os.path.basename(
    QgsProject.instance().fileName()))[0] or "Projeto"
out_path, _ = QFileDialog.getSaveFileName(
    None, "Salvar DXF",
    f"{proj_name}_{suffix}.dxf",
    "DXF (*.dxf)"
)
if not out_path:
    raise Exception("Cancelado.")
if not out_path.lower().endswith(".dxf"):
    out_path += ".dxf"

dxf = QgsDxfExport()
ms = QgsMapSettings()
ms.setLayers(layers)
ms.setOutputSize(QSize(1920, 1080))
ms.setOutputDpi(96)

ext = QgsRectangle()
first = True
for l in layers:
    e = l.extent()
    if not e.isEmpty():
        if first:
            ext = e
            first = False
        else:
            ext.combineExtentWith(e)
ms.setExtent(ext)

dxf.setMapSettings(ms)
dxf.setDestinationCrs(target_crs)
dxf.setForce2d(True)

if poly_mode == "Contorno":
    dxf.setSymbologyExport(Qgis.FeatureSymbologyExport.NoSymbology)
else:
    dxf.setSymbologyExport(Qgis.FeatureSymbologyExport.FeatureSymbology)

dxf.addLayers([QgsDxfExport.DxfLayer(l) for l in layers])

qf = QFile(out_path)
qf.open(QIODevice.WriteOnly)
res = dxf.writeToFile(qf, "CP1252")
qf.close()

print("✅ DXF gerado:", out_path)
print("ℹ️ No CAD: ZOOM → E")