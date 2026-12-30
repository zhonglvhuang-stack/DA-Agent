"""后台独立生成只含值的流式 OOXML 工作簿。仅命中格有底色。"""

import re
from io import BytesIO
from xml.sax.saxutils import escape, quoteattr
from zipfile import ZIP_DEFLATED, ZipFile

XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml."
BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
FILLED, ALERT, REVIEW, SCORE = range(1, 5)
COLORS = {FILLED: "D2F3E6", ALERT: "FFE1D9", REVIEW: "FFF0CA"}


def styles():
    """输入三种标记色，输出默认样式和仅增加填充色的样式，不指定字体、对齐及数字格式。"""
    fills = [
        '<fill><patternFill patternType="none"/></fill>',
        '<fill><patternFill patternType="gray125"/></fill>',
    ]
    formats = ['<xf xfId="0"/>']
    for mark, color in COLORS.items():
        fills.append(
            f'<fill><patternFill patternType="solid"><fgColor rgb="FF{color}"/></patternFill></fill>'
        )
        formats.append(f'<xf xfId="0" fillId="{mark + 1}" applyFill="1"/>')
    return (
        XML
        + f'''<styleSheet xmlns="{MAIN}">
<fonts count="1"><font/></fonts>
<fills count="{len(fills)}">{"".join(fills)}</fills>
<borders count="1"><border/></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="{len(formats)}">{"".join(formats)}</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'''
    )


def column(n):
    """输入从 1 开始的列号，输出 Excel 列名。"""
    name = ""
    while n:
        n, digit = divmod(n - 1, 26)
        name = chr(65 + digit) + name
    return name


def cell(ref, value):
    """输入坐标、原值和样式，输出单元格。文本永远按字面量写入，禁止解释为公式。"""
    attrs = f'r="{ref}"'
    if isinstance(value, tuple):
        value, style = value
        attrs += f' s="{style}"'
    if value is None or value == "":
        return f"<c {attrs}/>"
    if isinstance(value, bool):
        return f'<c {attrs} t="b"><v>{int(value)}</v></c>'
    if isinstance(value, (int, float)):
        return f"<c {attrs}><v>{value}</v></c>"
    text = str(value)
    if len(text) > 32767 or BAD_XML.search(text):
        raise ValueError("单元格无法无损写入 Excel，停止导出")
    text = escape(text).replace("\r", "&#13;")
    return f'<c {attrs} t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def worksheet(stream, headers, records, first=1):
    """输入表头和带源行号的记录，输出普通网格页，不加筛选、冻结、尺寸或整页格式。"""
    letters = [column(i + 1) for i in range(len(headers))]
    stream.write((XML + f'<worksheet xmlns="{MAIN}"><sheetData>').encode())

    def write(n, row):
        """输入实际行号和单元格，输出无额外行属性的 XML。"""
        cells = "".join(
            cell(f"{col}{n}", v) for col, v in zip(letters, row, strict=True)
        )
        stream.write(f'<row r="{n}">{cells}</row>'.encode())

    write(first, headers)
    for n, row in records:
        write(n, row)
    stream.write(b"</sheetData></worksheet>")


def detail_sheet(stream, headers, widths, rows, styles):
    """输入明细表数据和专属样式索引，输出带筛选、冻结、表头和隔行底色的附表。"""
    columns = [column(i + 1) for i in range(len(headers))]
    cols = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(widths, 1)
    )
    stream.write(
        (
            XML
            + f'''<worksheet xmlns="{MAIN}"><sheetViews><sheetView workbookViewId="0" showGridLines="0">
<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>
<sheetFormatPr defaultRowHeight="21"/><cols>{cols}</cols><sheetData>'''
        ).encode()
    )

    def write(n, row, default):
        """输入附表行和默认样式，输出仅引用附表样式的单元格。"""
        cells = []
        for letter, v in zip(columns, row, strict=True):
            value, key = v if isinstance(v, tuple) else (v, default)
            cells.append(cell(f"{letter}{n}", (value, styles[key])))
        stream.write(
            f'<row r="{n}" ht="{32 if n == 1 else 21}" customHeight="1">{"".join(cells)}</row>'.encode()
        )

    n = 1
    write(1, headers, "header")
    for n, row in enumerate(rows, 2):
        write(n, row, "stripe" if n % 2 else "plain")
    stream.write(
        f'</sheetData><autoFilter ref="A1:{columns[-1]}{n}"/></worksheet>'.encode()
    )


def workbook(sheets):
    """输入按展示顺序排列的工作表定义，输出可供存储层直接落盘的 XLSX 字节。"""
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as z:
        names, links, types = [], [], []
        for i, (name, *spec) in enumerate(sheets, 1):
            path = f"worksheets/sheet{i}.xml"
            names.append(f'<sheet name={quoteattr(name)} sheetId="{i}" r:id="rId{i}"/>')
            links.append(
                f'<Relationship Id="rId{i}" Type="{REL}/worksheet" Target="{path}"/>'
            )
            types.append(
                f'<Override PartName="/xl/{path}" ContentType="{MIME}worksheet+xml"/>'
            )
            with z.open("xl/" + path, "w") as stream:
                worksheet(stream, *spec)
        z.writestr(
            "[Content_Types].xml",
            XML
            + f'''<Types xmlns="{PACKAGE}/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="{MIME}sheet.main+xml"/>
<Override PartName="/xl/styles.xml" ContentType="{MIME}styles+xml"/>{"".join(types)}</Types>''',
        )
        rels = XML + f'<Relationships xmlns="{PACKAGE}/relationships">'
        z.writestr(
            "_rels/.rels",
            rels
            + f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            rels
            + "".join(links)
            + f'<Relationship Id="styles" Type="{REL}/styles" Target="styles.xml"/></Relationships>',
        )
        z.writestr(
            "xl/workbook.xml",
            XML
            + f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>{"".join(names)}</sheets></workbook>',
        )
        z.writestr("xl/styles.xml", styles())
    return output.getvalue()
