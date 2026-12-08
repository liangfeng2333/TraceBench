"""把已知的 {{关键字}} 替换成报告数据，保留 Word 模板的结构。"""

from copy import copy
from dataclasses import dataclass
from io import BytesIO
from itertools import groupby
import os
from pathlib import Path
from posixpath import dirname, join, normpath, relpath, splitext
import re
from tempfile import NamedTemporaryFile
from typing import Mapping, Sequence
from xml.dom import Node, minidom
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile

REPORT_TEMPLATES_DIRECTORY = Path(__file__).resolve().parents[2] / "ReportTemplates"
_WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_XML_NS = "http://www.w3.org/XML/1998/namespace"
_DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_OFFICE_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CONTENT_TYPE_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_DOCUMENT = "word/document.xml"
_DOCUMENT_RELS = "word/_rels/document.xml.rels"
_CONTENT_TYPES = "[Content_Types].xml"
_TEXT_PART = re.compile(r"word/(?:document|header[^/]*|footer[^/]*|footnotes|endnotes)\.xml")
_KEYWORD = re.compile(r"\{\{([^{}\r\n]+)\}\}")
_TEXT_BOUNDARIES = {"p", "tab", "br", "cr", "drawing", "pict", "object", "sym", "fldChar", "instrText"}
_INVALID_XML_TEXT = re.compile(r"[\x00-\x1f\ud800-\udfff\ufffe\uffff]")


@dataclass(frozen=True)
class WordReportTemplate:
    path: Path
    contents: bytes
    keywords: tuple[str, ...]


def _paragraph_text_nodes(element):
    for child in element.childNodes:
        if child.nodeType != Node.ELEMENT_NODE:
            continue
        if child.namespaceURI == _WORD_NS and child.localName == "t":
            yield child
        elif child.namespaceURI == _WORD_NS and child.localName in _TEXT_BOUNDARIES:
            yield None
        else:
            yield from _paragraph_text_nodes(child)


def _text_groups(document):
    for paragraph in document.getElementsByTagNameNS(_WORD_NS, "p"):
        groups = groupby(_paragraph_text_nodes(paragraph), key=lambda node: node is not None)
        for contains_text, nodes in groups:
            if contains_text:
                yield list(nodes)


def load_report_template(path: Path) -> WordReportTemplate:
    path = Path(path).resolve()
    if path.suffix.lower() != ".docx":
        raise ValueError("请选择 .docx 格式的 Word 报告模板。")
    contents = path.read_bytes()
    keywords = {}
    try:
        with ZipFile(BytesIO(contents)) as source:
            source.getinfo(_DOCUMENT)
            source.getinfo(_CONTENT_TYPES)
            for part in source.namelist():
                if _TEXT_PART.fullmatch(part):
                    document = minidom.parseString(source.read(part))
                    for nodes in _text_groups(document):
                        text = "".join(node.firstChild.data if node.firstChild else "" for node in nodes)
                        for match in _KEYWORD.finditer(text):
                            if keyword := match[1].strip():
                                keywords.setdefault(keyword, None)
    except (BadZipFile, ExpatError, KeyError) as exc:
        raise ValueError(f"Word 报告模板格式无效：{path.name}") from exc
    return WordReportTemplate(path, contents, tuple(keywords))


def _replace_keywords(text_nodes, fields):
    """Word 可把一个关键字拆成多段。替换后的文字沿用关键字起始处的格式。"""
    runs = [node.firstChild.data if node.firstChild else "" for node in text_nodes]
    matches = [(match, fields[match[1].strip()]) for match in _KEYWORD.finditer("".join(runs))
               if match[1].strip() in fields]
    if not matches:
        return False
    for match, value in reversed(matches):
        start, stop = match.span()
        offset = 0
        replacement = _INVALID_XML_TEXT.sub(" ", value)
        for index, text in enumerate(runs):
            end = offset + len(text)
            if offset < stop and start < end:
                left = max(0, start - offset)
                right = min(len(text), stop - offset)
                runs[index] = text[:left] + (replacement if offset <= start else "") + text[right:]
            if end >= stop:
                break
            offset = end
    for node, value in zip(text_nodes, runs, strict=True):
        original = node.firstChild.data if node.firstChild else ""
        if original == value:
            continue
        if node.firstChild is None:
            node.appendChild(node.ownerDocument.createTextNode(value))
        else:
            node.firstChild.data = value
        if value != value.strip():
            node.setAttributeNS(_XML_NS, "xml:space", "preserve")
    return True


def _fill_text_part(raw_xml, fields):
    document = minidom.parseString(raw_xml)
    changed = False
    for nodes in _text_groups(document):
        changed |= _replace_keywords(nodes, fields)
    return document.toxml(encoding="utf-8") if changed else None


def _word_child(parent, name):
    return next((node for node in parent.childNodes if node.nodeType == Node.ELEMENT_NODE
                 and node.namespaceURI == _WORD_NS and node.localName == name), None)


def _new_section_page(section):
    kind = _word_child(section, "type")
    if kind is None:
        kind = section.ownerDocument.createElementNS(_WORD_NS, "w:type")
        following = {"pgSz", "pgMar", "paperSrc", "pgBorders", "lnNumType", "pgNumType", "cols", "formProt",
                     "vAlign", "noEndnote", "titlePg", "textDirection", "bidi", "rtlGutter", "docGrid"}
        neighbor = next((node for node in section.childNodes if node.localName in following), None)
        section.insertBefore(kind, neighbor)
    kind.setAttributeNS(_WORD_NS, "w:val", "nextPage")


class _PageParts:
    """从同一模板复用页眉页脚资源，并为含不同 SN 的页眉页脚建立副本。"""

    def __init__(self, source, changed):
        self.source = source
        self.changed = changed
        self.relationships = None
        self.content_types = None
        self.variants = {}
        self.parts = {}
        if _DOCUMENT_RELS in source.namelist():
            self.relationships = minidom.parseString(source.read(_DOCUMENT_RELS))
            for link in self.relationships.getElementsByTagNameNS(_PACKAGE_REL_NS, "Relationship"):
                kind = link.getAttribute("Type").rsplit("/", 1)[-1]
                if kind in ("header", "footer") and link.getAttribute("TargetMode") != "External":
                    target = link.getAttribute("Target")
                    path = target.lstrip("/") if target.startswith("/") else normpath(join("word", target))
                    self.parts[link.getAttribute("Id")] = (path, link, kind)

    def apply(self, document, fields, first):
        for name in ("headerReference", "footerReference"):
            for ref in document.getElementsByTagNameNS(_WORD_NS, name):
                relation_id = ref.getAttributeNS(_OFFICE_REL_NS, "id")
                if relation_id not in self.parts:
                    continue
                path, relation, kind = self.parts[relation_id]
                content = self.source.read(path)
                rendered = _fill_text_part(content, fields) or content
                key = (relation_id, rendered)
                if first:
                    if rendered != content:
                        self.changed[path] = rendered
                    self.variants[key] = relation_id
                if key not in self.variants:
                    self.variants[key] = self._duplicate(path, relation, kind, rendered)
                if self.variants[key] != relation_id:
                    ref.getAttributeNodeNS(_OFFICE_REL_NS, "id").value = self.variants[key]

    def _duplicate(self, path, relation, kind, content):
        if self.content_types is None:
            self.content_types = minidom.parseString(self.source.read(_CONTENT_TYPES))
        suffix = len(self.variants) + 1
        stem, extension = splitext(path)
        copy_path = f"{stem}-report{suffix}{extension}"
        ids = {node.getAttribute("Id") for node in self.relationships.getElementsByTagNameNS(
            _PACKAGE_REL_NS, "Relationship",
        )}
        relation_id = f"rIdReport{suffix}"
        while relation_id in ids or copy_path in self.source.namelist() or copy_path in self.changed:
            suffix += 1
            copy_path = f"{stem}-report{suffix}{extension}"
            relation_id = f"rIdReport{suffix}"
        link = relation.cloneNode(deep=True)
        link.setAttribute("Id", relation_id)
        link.setAttribute("Target", relpath(copy_path, "word"))
        self.relationships.documentElement.appendChild(link)
        override = self.content_types.createElementNS(_CONTENT_TYPE_NS, "Override")
        override.setAttribute("PartName", "/" + copy_path)
        override.setAttribute("ContentType", f"application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}+xml")
        self.content_types.documentElement.appendChild(override)
        self.changed[copy_path] = content
        base = dirname(path)
        sidecar = join(base, "_rels", path.rsplit("/", 1)[-1] + ".rels")
        if sidecar in self.source.namelist():
            self.changed[join(base, "_rels", copy_path.rsplit("/", 1)[-1] + ".rels")] = self.source.read(sidecar)
        return relation_id

    def finish(self):
        if self.content_types is not None:
            self.changed[_DOCUMENT_RELS] = self.relationships.toxml(encoding="utf-8")
            self.changed[_CONTENT_TYPES] = self.content_types.toxml(encoding="utf-8")


def _append_notes(document, name, original, combined, fields, first):
    rendered = minidom.parseString(_fill_text_part(original, fields) or original)
    if first:
        return rendered
    article = combined.documentElement
    next_id = max((int(note.getAttributeNS(_WORD_NS, "id"))
                   for note in article.getElementsByTagNameNS(_WORD_NS, name)), default=0) + 1
    ids = {}
    for note in rendered.getElementsByTagNameNS(_WORD_NS, name):
        old_id = note.getAttributeNS(_WORD_NS, "id")
        if note.getAttributeNS(_WORD_NS, "type") in ("separator", "continuationSeparator", "continuationNotice"):
            continue
        copy = combined.importNode(note, deep=True)
        ids[old_id] = str(next_id)
        copy.setAttributeNS(_WORD_NS, "w:id", ids[old_id])
        article.appendChild(copy)
        next_id += 1
    for ref in document.getElementsByTagNameNS(_WORD_NS, name + "Reference"):
        old_id = ref.getAttributeNS(_WORD_NS, "id")
        if old_id in ids:
            ref.getAttributeNodeNS(_WORD_NS, "id").value = ids[old_id]
    return combined


def _combined_parts(source, reports):
    original = source.read(_DOCUMENT)
    combined = minidom.parseString(original)
    contents = _word_child(combined.documentElement, "body")
    if contents is None:
        raise ValueError("报告模板缺少 Word 正文。")
    for child in list(contents.childNodes):
        contents.removeChild(child)
    changed = {}
    page_parts = _PageParts(source, changed)
    notes = {kind: None for kind in ("footnote", "endnote") if f"word/{kind}s.xml" in source.namelist()}
    for index, fields in enumerate(reports):
        document = minidom.parseString(_fill_text_part(original, fields) or original)
        page_parts.apply(document, fields, first=index == 0)
        for kind in notes:
            notes[kind] = _append_notes(document, kind, source.read(f"word/{kind}s.xml"),
                                        notes[kind], fields, first=index == 0)
        body = _word_child(document.documentElement, "body")
        terminal = _word_child(body, "sectPr")
        if terminal is None:
            terminal = body.appendChild(document.createElementNS(_WORD_NS, "w:sectPr"))
        if index:
            _new_section_page(document.getElementsByTagNameNS(_WORD_NS, "sectPr")[0])
        if index < len(reports) - 1:
            _new_section_page(terminal)
            previous = terminal.previousSibling
            while previous is not None and previous.nodeType != Node.ELEMENT_NODE:
                previous = previous.previousSibling
            properties = _word_child(previous, "pPr") if previous is not None and previous.localName == "p" else None
            if previous is None or previous.localName != "p" or (properties is not None and _word_child(properties, "sectPr") is not None):
                previous = body.insertBefore(document.createElementNS(_WORD_NS, "w:p"), terminal)
                properties = None
            if properties is None:
                properties = previous.insertBefore(document.createElementNS(_WORD_NS, "w:pPr"), previous.firstChild)
            body.removeChild(terminal)
            properties.appendChild(terminal)
        for child in body.childNodes:
            contents.appendChild(combined.importNode(child, deep=True))

    for index, drawing in enumerate(contents.getElementsByTagNameNS(_DRAWING_NS, "docPr"), 1):
        drawing.setAttribute("id", str(index))
    changed[_DOCUMENT] = combined.toxml(encoding="utf-8")
    for kind, document in notes.items():
        changed[f"word/{kind}s.xml"] = document.toxml(encoding="utf-8")
    page_parts.finish()
    return changed


def export_word_reports(template: WordReportTemplate, outputs: Mapping[Path, Sequence[Mapping[str, str]]]) -> None:
    """先生成整批文件，再逐个原子写入指定位置。"""
    for path in outputs:
        if path.suffix.lower() != ".docx":
            raise ValueError("报告文件的扩展名必须是 .docx。")
        if path.resolve() == template.path:
            raise ValueError("报告文件不能覆盖所选 Word 模板，请使用其他文件名。")

    staged = {}
    published = 0
    try:
        with ZipFile(BytesIO(template.contents)) as source:
            for path, reports in outputs.items():
                if len(reports) > 1:
                    changed = _combined_parts(source, reports)
                else:
                    changed = {part: filled for part in source.namelist() if _TEXT_PART.fullmatch(part)
                               and (filled := _fill_text_part(source.read(part), reports[0])) is not None}
                with NamedTemporaryFile(dir=path.parent, prefix=".report-", suffix=".tmp", delete=False) as handle:
                    staged[path] = Path(handle.name)
                    with ZipFile(handle, "w") as output:
                        for member in source.infolist():
                            content = changed.pop(member.filename) if member.filename in changed else source.read(member)
                            output.writestr(copy(member), content)
                        for part, content in changed.items():
                            output.writestr(part, content)
        for path, temporary in staged.items():
            os.replace(temporary, path)
            published += 1
    except (BadZipFile, ExpatError, KeyError) as exc:
        raise ValueError(f"Word 报告模板格式无效：{template.path.name}") from exc
    except OSError as exc:
        if published:
            raise OSError(f"已写入 {published} 份报告，剩余文件未写入。{exc}") from exc
        raise
    finally:
        for temporary in staged.values():
            temporary.unlink(missing_ok=True)
