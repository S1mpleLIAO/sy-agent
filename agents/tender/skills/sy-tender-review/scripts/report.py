"""Keep original XML nodes and OOXML resources. This is an internal excerpt, not redaction."""
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile
from word import W, ET


def indices(spans, chosen):
    # A chapter preamble continues until the first child heading. Keeping
    # only its title drops unnumbered introductory clauses and cover drawings.
    preambles = {span.start:span.stop for span in spans if span.start==span.parent}
    keep = set()
    for i in chosen:
        s = spans[i]
        keep.update(range(s.start,s.stop))
        if s.parent is not None:
            keep.update(range(s.parent,preambles[s.parent]))
    return sorted(keep)


def inherit(ends, keep):
    """Resolve links to previous headers/footers if their defining section was cut."""
    source, retained = {}, {}
    first = 0
    for end,pr in ends:
        if pr is None:
            continue
        refs = {(n.tag,n.get(W+'type')):n for n in pr
                if n.tag in (W+'headerReference',W+'footerReference')}
        source.update(refs)
        if any(first<=i<=end for i in keep):
            for k,n in source.items():
                if k not in refs and retained.get(k) is not n:
                    pr.insert(0,deepcopy(n))
            retained = source.copy()
        first = end+1


def export(doc, spans, chosen):
    keep = indices(spans, chosen)
    if not keep:
        raise ValueError('未选中任何章节')
    root = deepcopy(doc.root)
    body = root.find(W+'body')
    nodes = [n for n in body if n.tag!=W+'sectPr']
    last = body.find(W+'sectPr')
    # A paragraph's sectPr ends the running Word section. It may be outside
    # the selected excerpts. Carry that geometry and header/footer references.
    ends = [(i,pr) for i,n in enumerate(nodes)
            if (pr:=n.find(W+'pPr/'+W+'sectPr')) is not None]
    ends.append((len(nodes),last))
    inherit(ends,keep)
    for child in list(body):
        body.remove(child)
    section = 0
    previous = -1
    for i in keep:
        while ends[section][0]<i:
            end,pr = ends[section]
            if previous>=0 and previous<end and (section==0 or previous>ends[section-1][0]):
                p = ET.SubElement(body,W+'p')
                ET.SubElement(p,W+'pPr').append(deepcopy(pr))
            section+=1
        body.append(nodes[i])
        previous=i
    end,pr = ends[section]
    if end==previous:
        # Move the final break to the body to avoid an empty extra section.
        pr.getparent().remove(pr)
    if pr is not None:
        body.append(deepcopy(pr))
    xml = ET.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)
    result = BytesIO()
    with ZipFile(BytesIO(doc.data)) as source, ZipFile(result,'w') as target:
        for member in source.infolist():
            data = xml if member.filename=='word/document.xml' else source.read(member)
            target.writestr(member,data)
    return result.getvalue()

