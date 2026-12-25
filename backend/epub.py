"""EPUB 3, with one spine document per manuscript heading."""
from datetime import datetime, timezone
from html import escape
import re
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

def xml(text):
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text))

def page(title, body):
    return f"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-CN" lang="zh-CN">
<head><title>{title}</title><link rel="stylesheet" type="text/css" href="book.css"/></head>
<body>{body}</body></html>"""

def write_epub(output, blocks):
    manifest, spine, roots, stack = [], [], [], []
    def toc(nodes):
        return "<ol>" + "".join(
            f'<li><a href="{path}">{title}</a>{toc(children) if children else ""}</li>'
            for path, title, children in nodes) + "</ol>"

    with ZipFile(output, "w", ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
        z.writestr("META-INF/container.xml", """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="EPUB/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>""")
        z.writestr("EPUB/book.css", """
body{line-height:1.8}h1{font-size:1.4em;margin:1.6em 0}
p{text-indent:2em;margin:0 0 .6em}nav li{margin:.5em 0}a{color:inherit}""")
        def finish():
            z.writestr("EPUB/" + path, page(title, "".join(body)))

        for level, text in blocks:
            if level is None:
                body.append("<p>" + (xml(text).replace("\n","<br/>") or "<br/>") + "</p>")
                continue
            if spine:
                finish()
            ident = f"part{len(spine)+1}"
            path, title = ident+".xhtml", xml(text)
            body = [f"<h1>{title}</h1>"]
            children = []
            del stack[level:]
            (stack[-1] if stack else roots).append((path,title,children))
            stack.append(children)
            manifest.append(f'<item id="{ident}" href="{path}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="{ident}"/>')
        finish()
        z.writestr("EPUB/nav.xhtml", page("目录", '<nav epub:type="toc"><h1>目录</h1>'+toc(roots)+'</nav>'))
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        z.writestr("EPUB/book.opf", f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="uid">urn:uuid:{uuid4()}</dc:identifier>
<dc:title>{roots[0][1]}</dc:title><dc:language>zh-CN</dc:language>
<meta property="dcterms:modified">{stamp}</meta></metadata>
<manifest><item id="nav" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>
<item id="style" href="book.css" media-type="text/css"/>{"".join(manifest)}</manifest>
<spine>{"".join(spine)}</spine></package>""")
