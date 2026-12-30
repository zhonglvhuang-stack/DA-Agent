"""保留上传的 XLSX 包。只在命中坐标处修改单元格，其余工作表直接复制。"""

import posixpath
import re
from io import BytesIO
from xml.parsers import expat
from zipfile import ZIP_DEFLATED, ZipFile

from defusedxml.minidom import parseString
from openpyxl.utils.cell import column_index_from_string, range_boundaries

from agent.xlsx import (
    ALERT,
    COLORS,
    FILLED,
    MIME,
    REL,
    REVIEW,
    SCORE,
    column,
    detail_sheet,
)


def elements(parent, name):
    """输入 XML 父元素及局部名，输出直属元素，忽略格式缩进。"""
    return [c for c in parent.childNodes if c.localName == name]


def add(parent, local, **attrs):
    """输入父元素和属性，输出同命名空间下追加的节点。"""
    tag = f"{parent.prefix}:{local}" if parent.prefix else local
    child = parent.ownerDocument.createElementNS(parent.namespaceURI, tag)
    for k, v in attrs.items():
        child.setAttribute(k, str(v))
    parent.appendChild(child)
    return child


def extend_styles(root):
    """输入样式表，输出仅向表尾追加底色和派生样式的函数，不修改既有定义。"""
    (fills,) = elements(root, "fills")
    (formats,) = elements(root, "cellXfs")
    old = elements(formats, "xf")
    fill_count = len(elements(fills, "fill"))
    colors = {}
    cache = {}

    def highlight(base, style):
        """输入目标格原样式与治理颜色，输出保留字号、数字格式、边框和对齐的派生样式。"""
        if (base, style) not in cache:
            if style not in colors:
                colors[style] = fill_count + len(colors)
                fill = add(fills, "fill")
                pattern = add(fill, "patternFill", patternType="solid")
                add(pattern, "fgColor", rgb="FF" + COLORS[style])
                fills.setAttribute("count", str(fill_count + len(colors)))
            node = old[base].cloneNode(True)
            node.setAttribute("fillId", str(colors[style]))
            node.setAttribute("applyFill", "1")
            pos = len(old) + len(cache)
            formats.appendChild(node)
            formats.setAttribute("count", str(pos + 1))
            cache[base, style] = pos
        return cache[base, style]

    return highlight


def edit_cells(xml, changes, highlight):
    """输入已通过解析的 XML 和精确坐标白名单，输出只改动指定单元格片段的字节。"""
    if not changes:
        return xml
    # Expat 定位标签边界，避免整页重新序列化、丢失 Excel 扩展或修改命名空间前缀。
    parser = expat.ParserCreate()
    buffer = BytesIO()
    cursor = 0
    pending = {}
    row = 0
    current = None
    touched = 0
    prefix = ""
    col = 0
    row_style = 0
    column_styles = {}

    def emit(start, end, replacement):
        """输入替换区间，输出原样拷贝的前缀及变动片段。"""
        nonlocal cursor, touched
        if start < cursor:
            raise ValueError("单元格坐标重叠")
        buffer.write(xml[cursor:start])
        buffer.write(replacement)
        cursor = end
        touched += 1

    def insert_before(index):
        """输入下一列位置，输出原 XML 中省略的缺失格，其余空格保持稀疏。"""
        while pending and next(iter(pending)) < index:
            j = next(iter(pending))
            value, mark = pending.pop(j)
            style = highlight(row_style or column_styles.get(j, 0), mark)
            body = f"<{prefix}v>{value}</{prefix}v>" if mark == FILLED else ""
            new = f'<{prefix}c r="{column(j)}{row}" s="{style}">{body}</{prefix}c>'
            emit(parser.CurrentByteIndex, parser.CurrentByteIndex, new.encode())

    def start(tag, attrs):
        """输入起始标签及属性，输出目标格的位置与样式信息。"""
        nonlocal row, pending, prefix, current, col, row_style
        name = tag.split(":")[-1]
        if name == "col" and "style" in attrs:
            for j in range(int(attrs["min"]), min(int(attrs["max"]), 200) + 1):
                column_styles[j] = int(attrs["style"])
        elif name == "row":
            row = int(attrs.get("r", row + 1))
            pending = dict(sorted(changes.get(row, {}).items()))
            prefix = tag[:-3]
            col = 0
            row_style = int(attrs.get("s", 0))
        elif name == "c" and pending:
            ref = attrs.get("r")
            if ref and not re.fullmatch(f"[A-Z]{{1,3}}{row}", ref):
                raise ValueError("单元格坐标与源行不一致，停止导出")
            col = column_index_from_string(ref.rstrip("0123456789")) if ref else col + 1
            insert_before(col)
            if col in pending:
                base = int(attrs.get("s", row_style or column_styles.get(col, 0)))
                current = parser.CurrentByteIndex, pending.pop(col), base
        elif name == "mergeCell":
            left, first, right, last = range_boundaries(attrs["ref"])
            for n in range(first, min(last, 50001) + 1):
                for j, (_, mark) in changes.get(n, {}).items():
                    if (
                        left <= j <= right
                        and (n, j) != (first, left)
                        and mark == FILLED
                    ):
                        raise ValueError("禁止向合并区域的从属单元格写入补全值")

    def end(tag):
        """输入结束标签，输出对指定格的底色修改，只有补全模式替换值。"""
        nonlocal current
        if tag.split(":")[-1] == "row":
            insert_before(16385)
        if current is None or tag.split(":")[-1] != "c":
            return
        begin, (value, mark), base = current
        current = None
        opening = xml[begin : xml.index(b">", begin) + 1]
        new = re.sub(rb"""\s+s\s*=\s*(?:"[^"]*"|'[^']*')""", b"", opening)
        style = highlight(base, mark)
        new = new.replace(b"<" + tag.encode(), f'<{tag} s="{style}"'.encode(), 1)
        if mark != FILLED:
            emit(begin, begin + len(opening), new)
            return
        new = re.sub(rb"""\s+t\s*=\s*(?:"[^"]*"|'[^']*')""", b"", new)
        stop = (
            begin + len(opening)
            if opening.endswith(b"/>")
            else xml.index(b">", parser.CurrentByteIndex) + 1
        )
        new = new.removesuffix(b"/>").removesuffix(b">")
        emit(begin, stop, new + f"><{prefix}v>{value}</{prefix}v></{tag}>".encode())

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(xml, True)
    if touched != sum(len(row) for row in changes.values()):
        raise ValueError("导出变更数量与目标不符")
    buffer.write(xml[cursor:])
    return buffer.getvalue()


def detail_styles(root):
    """输入原样式表，输出独立附表样式索引，原有单元格的格式索引不变。"""
    (fonts,) = elements(root, "fonts")
    (fills,) = elements(root, "fills")
    (formats,) = elements(root, "cellXfs")
    num = elements(root, "numFmts")
    if num:
        numbers = num[0]
    else:
        numbers = add(root, "numFmts")
        root.insertBefore(numbers, fonts)
    existing = elements(numbers, "numFmt")
    used = {int(v.getAttribute("numFmtId")) for v in existing}
    score_fmt = next(i for i in range(164, 65536) if i not in used)
    add(numbers, "numFmt", numFmtId=score_fmt, formatCode="0.0000")
    numbers.setAttribute("count", str(len(existing) + 1))
    palette = {
        "plain": ("21394C", None, 0),
        "header": ("FFFFFF", "164766", 0),
        "stripe": ("21394C", "F1F6FA", 0),
        FILLED: ("07674F", COLORS[FILLED], 4),
        ALERT: ("992F23", COLORS[ALERT], 0),
        REVIEW: ("8A4D04", COLORS[REVIEW], 0),
        SCORE: ("164766", "E4EFFA", score_fmt),
    }
    font_id, fill_id, fmt_id = (
        len(elements(fonts, "font")),
        len(elements(fills, "fill")),
        len(elements(formats, "xf")),
    )
    indices = {}
    for key, (fg, bg, number) in palette.items():
        font = add(fonts, "font")
        if key in ("header", ALERT, FILLED):
            add(font, "b")
        add(font, "sz", val=10)
        add(font, "color", rgb="FF" + fg)
        add(font, "name", val="Helvetica Neue")
        if bg:
            pattern = add(add(fills, "fill"), "patternFill", patternType="solid")
            add(pattern, "fgColor", rgb="FF" + bg)
        xf = add(
            formats,
            "xf",
            fontId=font_id,
            fillId=fill_id if bg else 0,
            numFmtId=number,
            borderId=0,
            xfId=0,
            applyFont=1,
            applyFill=1,
            applyAlignment=1,
            applyNumberFormat=1,
        )
        align = add(xf, "alignment", vertical="center")
        if key == "header":
            align.setAttribute("horizontal", "center")
            align.setAttribute("wrapText", "1")
        indices[key] = fmt_id
        font_id += 1
        fill_id += int(bool(bg))
        fmt_id += 1
    for group, count in [(fonts, font_id), (fills, fill_id), (formats, fmt_id)]:
        group.setAttribute("count", str(count))
    return indices


def target_path(table, old, links):
    """输入选表信息与工作簿关系，输出唯一可写的工作表路径。"""
    (selected,) = [
        s for s in old if s.getAttribute("name") == table.sheets[table.sheet_index]
    ]
    paths = {
        s: posixpath.normpath(
            posixpath.join("xl", links[s.getAttributeNS(REL, "id")])
        ).lstrip("/")
        for s in old
    }
    target = paths[selected]
    if (
        not target.startswith("xl/worksheets/")
        or list(paths.values()).count(target) != 1
    ):
        raise ValueError("工作表位置异常")
    return target


def with_details(raw, sheets, table=None, changes=None):
    """输入源工作簿、附表和可选标记，输出原有页不重排、附表在末尾的副本。"""
    result = BytesIO()
    with ZipFile(BytesIO(raw)) as src, ZipFile(result, "w", ZIP_DEFLATED) as dest:
        metadata = [
            "xl/workbook.xml",
            "xl/_rels/workbook.xml.rels",
            "xl/styles.xml",
            "[Content_Types].xml",
        ]
        if len(set(src.namelist())) != len(src.namelist()):
            raise ValueError("工作簿内文件重复，无法唯一定位目标表")
        docs = {p: parseString(src.read(p), forbid_dtd=True) for p in metadata}
        book, rels, style, types = [d.documentElement for d in docs.values()]
        (group,) = elements(book, "sheets")
        old = elements(group, "sheet")
        names = {s.getAttribute("name").casefold() for s in old}
        links = {
            r.getAttribute("Id"): r.getAttribute("Target")
            for r in elements(rels, "Relationship")
        }
        changed = {}
        if changes:
            target = target_path(table, old, links)
            changed[target] = edit_cells(
                src.read(target), changes, extend_styles(style)
            )
        indices = detail_styles(style)
        number = max(int(s.getAttribute("sheetId")) for s in old)
        for label, headers, widths, rows in sheets:
            number += 1
            while (
                f"gov{number}" in links
                or f"xl/worksheets/gov{number}.xml" in src.namelist()
            ):
                number += 1
            name = label
            suffix = 1
            while name.casefold() in names:
                suffix += 1
                name = f"{label} ({suffix})"
            names.add(name.casefold())
            key = f"gov{number}"
            path = f"worksheets/{key}.xml"
            item = add(group, "sheet", name=name, sheetId=number)
            item.setAttribute("xmlns:r", REL)
            item.setAttributeNS(REL, "r:id", key)
            add(rels, "Relationship", Id=key, Type=REL + "/worksheet", Target=path)
            add(
                types,
                "Override",
                PartName="/xl/" + path,
                ContentType=MIME + "worksheet+xml",
            )
            with dest.open("xl/" + path, "w") as stream:
                detail_sheet(stream, headers, widths, rows, indices)
        changed.update({p: doc.toxml(encoding="utf-8") for p, doc in docs.items()})
        for entry in src.infolist():
            body = changed.get(entry.filename)
            dest.writestr(entry.filename, src.read(entry) if body is None else body)
    return result.getvalue()
