"""Package local report figures in the Word file and fit them to the text width."""
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

source, target = map(Path, sys.argv[1:3])
office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ct = "http://schemas.openxmlformats.org/package/2006/content-types"
files = {}
with ZipFile(source) as archive:
    relationships = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
    content = ET.fromstring(archive.read("[Content_Types].xml"))
    document = archive.read("word/document.xml").decode()
    for relation in relationships:
        if relation.get("Type") != f"{office}/image" or relation.get("TargetMode") != "External":
            continue
        location = urlsplit(relation.get("Target"))
        path = Path(unquote(location.path))
        if location.scheme != "file" or path.suffix != ".png":
            raise ValueError(f"Unexpected figure reference: {location.scheme}")
        ident = relation.get("Id")
        name = f"media/{ident}.png"
        files[f"word/{name}"] = path.read_bytes()
        relation.set("Target", name)
        del relation.attrib["TargetMode"]
        document = document.replace(f'r:link="{ident}"', f'r:embed="{ident}"')
    if not any(item.get("Extension") == "png" for item in content):
        ET.SubElement(content, f"{{{ct}}}Default", Extension="png", ContentType="image/png")
    ET.register_namespace("", "http://schemas.openxmlformats.org/package/2006/relationships")
    files["word/_rels/document.xml.rels"] = ET.tostring(relationships, encoding="utf-8", xml_declaration=True)
    ET.register_namespace("", ct)
    files["[Content_Types].xml"] = ET.tostring(content, encoding="utf-8", xml_declaration=True)
    def fit_extent(match):
        tag, width, height = match.groups()
        width, height = int(width), int(height)
        fitted = min(width, 5_500_000)
        return f'<{tag} cx="{fitted}" cy="{height * fitted // width}"/>'

    document = re.sub(r'<(wp:extent|a:ext) cx="(\d+)" cy="(\d+)"/>', fit_extent, document)
    files["word/document.xml"] = document.encode()
    with ZipFile(target, "w", ZIP_DEFLATED) as result:
        for item in archive.namelist():
            if item not in files:
                result.writestr(item, archive.read(item))
        for name, value in files.items():
            result.writestr(name, value)
