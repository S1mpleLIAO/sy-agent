"""Offline Word section check. No upload, model calls, or automatic publication.

Use the body's level-2 headings only. An optional Docling JSON export provides
an independent check. Only split trusted internal files. Sections preserve the
source package's styles and metadata and are NOT anonymised exports.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import posixpath
import zipfile
from lxml import etree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
DOC = "word/document.xml"
RELS = "word/_rels/document.xml.rels"


def parse(data):
    return ET.fromstring(data, ET.XMLParser(resolve_entities=False, no_network=True))


def xml(tree):
    return ET.tostring(tree, xml_declaration=True, encoding="UTF-8", standalone=True)


def text(p):
    return "".join(n.text or "" for n in p.iter(W + "t")).strip()


def value(node, path):
    item = node.find(path)
    return item.get(W + "val") if item is not None else None


def sections(body, styles):
    by_id = {s.get(W + "styleId"): s for s in styles.findall(W + "style")}
    headings = []
    for i, p in enumerate(body):
        if p.tag != W + "p" or not text(p):
            continue
        level = value(p, W + "pPr/" + W + "outlineLvl")
        style = value(p, W + "pPr/" + W + "pStyle")
        seen = set()
        while level is None and style in by_id and style not in seen:
            seen.add(style)
            s = by_id[style]
            level = value(s, W + "pPr/" + W + "outlineLvl")
            style = value(s, W + "basedOn")
        if level in ("0", "1"):
            headings.append((i, level, text(p)))
    end = len(body) - int(body[-1].tag == W + "sectPr")
    return [(i, nxt[0], title) for (i, level, title), nxt in
            zip(headings, headings[1:] + [(end, None, "")]) if level == "1"]


def docling_titles(export):
    obj = json.loads(export.read_text(encoding="utf-8"))
    doc = obj.get("document", {}).get("json_content") or obj
    def in_table(node):
        seen = set()
        while node.get("parent"):
            ref = node["parent"]["$ref"]
            if ref in ("#/body", "#/furniture"):
                return ref == "#/furniture"
            if ref in seen:
                raise ValueError("Docling 父节点循环")
            seen.add(ref)
            _, group, idx = ref.split("/")
            if group == "tables":
                return True
            node = doc[group][int(idx)]
        return False
    hs = [t for t in doc["texts"] if t["label"] == "section_header" and t.get("level") == 2]
    return len(hs), [t["text"].strip() for t in hs if t["text"].strip() and not in_table(t)]


def references(root):
    return {v for elem in root.iter() for k, v in elem.attrib.items() if k.startswith(R)}


def extract(src, doc, i, j, dest):
    root = copy.deepcopy(doc)
    body = root.find(W + "body")
    last = next((p for p in list(body)[j:] for p in p.iter(W + "sectPr")), None)
    del body[j:]
    del body[:i]
    if last is not None:
        body.append(copy.deepcopy(last))
    # Do not carry bookmark delimiters which straddle section boundaries.
    for kind in ("bookmarkStart", "bookmarkEnd"):
        other = "bookmarkEnd" if kind == "bookmarkStart" else "bookmarkStart"
        valid = {v.get(W + "id") for v in root.iter(W + other)}
        for el in list(root.iter(W + kind)):
            if el.get(W + "id") not in valid:
                el.getparent().remove(el)
    links = parse(src.read(RELS))
    used = references(root)
    dropped, kept = set(), set()
    for link in list(links):
        target = posixpath.normpath(posixpath.join("word", link.get("Target"))).lstrip("/")
        if link.get("Type").endswith(("/image", "/hyperlink")) and link.get("Id") not in used:
            links.remove(link)
            dropped.add(target)
        else:
            kept.add(target)
    if not used.issubset({r.get("Id") for r in links}):
        raise ValueError("Word 正文存在失效的引用")
    for name in src.namelist():
        if name.endswith(".rels") and name != RELS:
            base = posixpath.dirname(posixpath.dirname(name))
            for r in parse(src.read(name)):
                kept.add(posixpath.normpath(posixpath.join(base, r.get("Target"))).lstrip("/"))
    omitted = {t for t in dropped - kept if t.startswith("word/media/")}
    ct = parse(src.read("[Content_Types].xml"))
    for c in list(ct):
        if c.get("PartName", "").lstrip("/") in omitted:
            ct.remove(c)
    patch = {DOC: xml(root), RELS: xml(links), "[Content_Types].xml": xml(ct)}
    with zipfile.ZipFile(dest, "x", compression=zipfile.ZIP_DEFLATED) as out:
        for part in src.namelist():
            if part not in omitted and not part.endswith("/"):
                out.writestr(part, patch[part] if part in patch else src.read(part))
    with zipfile.ZipFile(dest) as check:
        actual = parse(check.read(DOC)).find(W + "body")
        expected = doc.find(W + "body")[i:j]
        if (check.testzip() or [text(p) for p in actual if p.tag not in (W+"sectPr", W+"bookmarkStart", W+"bookmarkEnd")] !=
                [text(p) for p in expected if p.tag not in (W+"bookmarkStart", W+"bookmarkEnd")]):
            raise ValueError("章节内容不一致")
        for r in parse(check.read(RELS)):
            if r.get("TargetMode") != "External":
                path = posixpath.normpath(posixpath.join("word",r.get("Target"))).lstrip("/")
                if path not in check.namelist():
                    raise ValueError("缺少资源 " + path)
        return {"tables": len(list(actual.iter(W+"tbl"))),
                "drawings": len(list(actual.iter(W+"drawing")))}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--docling", type=Path)
    args = cli.parse_args()
    with zipfile.ZipFile(args.source) as src:
        doc = parse(src.read(DOC))
        items = sections(doc.find(W + "body"), parse(src.read("word/styles.xml")))
        if not items:
            raise ValueError("未发现原生二级大纲标题，请人工复核")
        report = {"sha256": hashlib.sha256(args.source.read_bytes()).hexdigest(), "sections": []}
        if args.docling:
            count, titles = docling_titles(args.docling)
            report["docling_raw_level_2"] = count
            if titles != [t for _, _, t in items]:
                raise ValueError("Docling 与 Word 大纲不一致，请先复核标题")
            report["docling_verified"] = len(titles)
        args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
        for num, (i, j, title) in enumerate(items, 1):
            dest = args.output / f"section-{num:02d}.docx"
            stats = extract(src, doc, i, j, dest)
            report["sections"].append(dict(file=dest.name, title=title, start=i, end=j, **stats))
        (args.output / "sections.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print(len(items), "个章节，正文与 Word 资源引用已校验")


if __name__ == "__main__":
    main()
