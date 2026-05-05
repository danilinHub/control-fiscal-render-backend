from __future__ import annotations

from datetime import datetime
from io import BytesIO
from textwrap import wrap

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


REPORT_COLUMNS: list[tuple[str, str]] = [
    ("id", "ID"),
    ("expediente", "Expediente"),
    ("relacionado", "Relacionado"),
    ("tipo_proceso", "Módulo"),
    ("codigo_tipo", "Código"),
    ("estado", "Estado"),
    ("entidad_afectada", "Entidad afectada"),
    ("nit_entidad", "NIT entidad"),
    ("responsable", "Responsable"),
    ("responsable_email", "Correo responsable"),
    ("modulo_actual", "Tabla módulo"),
    ("referencia_modulo", "Referencia módulo"),
    ("fecha_hecho", "Fecha del hecho"),
    ("fecha_inicio", "Fecha de inicio"),
    ("fecha_caducidad", "Fecha de caducidad"),
    ("fecha_prescripcion", "Fecha de prescripción"),
    ("ultima_actualizacion", "Última actualización"),
]

TITLE_FILL = PatternFill("solid", fgColor="00248F")
SUBTITLE_FILL = PatternFill("solid", fgColor="B8EAFF")
HEADER_FILL = PatternFill("solid", fgColor="007BFF")
WHITE_FONT = Font(color="FFFFFF", bold=True)
TITLE_FONT = Font(color="FFFFFF", bold=True, size=16)
SUBTITLE_FONT = Font(color="00248F", bold=True, size=11)
SECTION_FONT = Font(color="00248F", bold=True, size=12)
BODY_FONT = Font(color="1F2937", size=10)
THIN_BORDER = Border(
    left=Side(style="thin", color="D1D5DB"),
    right=Side(style="thin", color="D1D5DB"),
    top=Side(style="thin", color="D1D5DB"),
    bottom=Side(style="thin", color="D1D5DB"),
)


def build_process_report_xlsx(
    *,
    rows: list[dict[str, str]],
    filters: list[tuple[str, str]],
    scope: str | None = None,
    generated_at: datetime | None = None,
) -> bytes:
    generated = generated_at or datetime.now()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Reporte procesos"

    total_columns = len(REPORT_COLUMNS)
    last_col = get_column_letter(total_columns)

    sheet.merge_cells(f"A1:{last_col}1")
    title_cell = sheet["A1"]
    title_cell.value = "Control Fiscal · Reporte de procesos"
    title_cell.fill = TITLE_FILL
    title_cell.font = TITLE_FONT
    title_cell.alignment = Alignment(horizontal="center", vertical="center")

    sheet.merge_cells(f"A2:{last_col}2")
    subtitle_cell = sheet["A2"]
    subtitle_cell.value = (
        f"Generado: {generated.strftime('%Y-%m-%d %H:%M')} · "
        f"Corte: {(scope or 'actual').strip() or 'actual'} · "
        f"Total registros: {len(rows)}"
    )
    subtitle_cell.fill = SUBTITLE_FILL
    subtitle_cell.font = SUBTITLE_FONT
    subtitle_cell.alignment = Alignment(horizontal="center", vertical="center")

    row_cursor = 4
    sheet[f"A{row_cursor}"] = "Filtros aplicados"
    sheet[f"A{row_cursor}"].font = SECTION_FONT
    row_cursor += 1

    for label, value in filters:
        sheet[f"A{row_cursor}"] = label
        sheet[f"A{row_cursor}"].font = SUBTITLE_FONT
        sheet[f"B{row_cursor}"] = value
        sheet[f"B{row_cursor}"].font = BODY_FONT
        row_cursor += 1

    row_cursor += 1
    header_row = row_cursor
    for col_index, (_, label) in enumerate(REPORT_COLUMNS, start=1):
        cell = sheet.cell(row=header_row, column=col_index, value=label)
        cell.fill = HEADER_FILL
        cell.font = WHITE_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER

    data_start = header_row + 1
    for row_index, row in enumerate(rows, start=data_start):
        for col_index, (key, _) in enumerate(REPORT_COLUMNS, start=1):
            value = row.get(key, "")
            cell = sheet.cell(row=row_index, column=col_index, value=value)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    sheet.freeze_panes = f"A{data_start}"
    sheet.auto_filter.ref = f"A{header_row}:{last_col}{max(data_start, sheet.max_row)}"

    for row_number in (1, 2):
        sheet.row_dimensions[row_number].height = 24

    for column_index, (key, label) in enumerate(REPORT_COLUMNS, start=1):
        values = [label]
        values.extend(str(row.get(key, "") or "") for row in rows[:400])
        max_length = max(len(item) for item in values) if values else len(label)
        width = min(max(max_length + 2, 14), 38)
        sheet.column_dimensions[get_column_letter(column_index)].width = width

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def build_process_report_pdf(
    *,
    rows: list[dict[str, str]],
    filters: list[tuple[str, str]],
    scope: str | None = None,
    generated_at: datetime | None = None,
) -> bytes:
    generated = generated_at or datetime.now()
    entries: list[tuple[str, str]] = [
        ("title", "Control Fiscal · Reporte de procesos"),
        (
            "meta",
            f"Generado: {generated.strftime('%Y-%m-%d %H:%M')} · "
            f"Corte: {(scope or 'actual').strip() or 'actual'} · "
            f"Total registros: {len(rows)}",
        ),
        ("space", ""),
        ("section", "Filtros aplicados"),
    ]

    for label, value in filters:
        entries.extend(("body", line) for line in _wrap_pdf_line(f"{label}: {value}", 88))

    entries.append(("space", ""))
    entries.append(("section", "Resumen"))
    if not rows:
        entries.append(("body", "No se encontraron procesos para este reporte."))
    else:
        entries.append(("body", f"Se incluyeron {len(rows)} procesos en el reporte."))

    for index, row in enumerate(rows, start=1):
        entries.append(("space", ""))
        entries.append(
            (
                "item_title",
                f"{index}. {row.get('expediente') or 'Sin expediente'} · {row.get('tipo_proceso') or 'Sin módulo'}",
            )
        )
        detail_lines = [
            f"Estado: {row.get('estado') or 'Sin estado'}",
            f"Entidad afectada: {row.get('entidad_afectada') or 'Sin entidad'}",
            f"NIT entidad: {row.get('nit_entidad') or 'Sin NIT'}",
            f"Responsable: {row.get('responsable') or 'Sin responsable'}",
            f"Correo responsable: {row.get('responsable_email') or 'Sin correo'}",
            f"Referencia módulo: {row.get('referencia_modulo') or 'Sin referencia'}",
            (
                "Fechas: "
                f"Hecho {row.get('fecha_hecho') or 'Sin dato'} · "
                f"Inicio {row.get('fecha_inicio') or 'Sin dato'} · "
                f"Caducidad {row.get('fecha_caducidad') or 'Sin dato'} · "
                f"Prescripción {row.get('fecha_prescripcion') or 'Sin dato'}"
            ),
        ]
        for detail in detail_lines:
            entries.extend(("body", line) for line in _wrap_pdf_line(detail, 90))

    pages = _paginate_pdf_entries(entries)
    return _render_pdf_document(pages)


def _wrap_pdf_line(text: str, width: int) -> list[str]:
    content = (text or "").strip()
    if not content:
        return [""]
    return wrap(content, width=width, break_long_words=False, break_on_hyphens=False) or [content]


def _paginate_pdf_entries(entries: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    style_heights = {
        "title": 28,
        "meta": 16,
        "section": 18,
        "item_title": 17,
        "body": 14,
        "space": 8,
    }
    max_height = 740
    current_height = 0
    current_page: list[tuple[str, str]] = []
    pages: list[list[tuple[str, str]]] = []

    for entry in entries:
        height = style_heights.get(entry[0], 14)
        if current_page and current_height + height > max_height:
            pages.append(current_page)
            current_page = []
            current_height = 0
        current_page.append(entry)
        current_height += height

    if current_page:
        pages.append(current_page)
    return pages or [[("body", "Reporte vacío")]]


def _render_pdf_document(pages: list[list[tuple[str, str]]]) -> bytes:
    content_streams = [_render_pdf_page_content(page) for page in pages]
    page_count = len(content_streams)

    object_ids: list[int] = [1, 2, 3, 4]
    next_id = 5
    page_object_ids: list[int] = []
    content_object_ids: list[int] = []
    for _ in range(page_count):
        page_object_ids.append(next_id)
        content_object_ids.append(next_id + 1)
        object_ids.extend([next_id, next_id + 1])
        next_id += 2

    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        4: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
    }

    kids = " ".join(f"{page_id} 0 R" for page_id in page_object_ids)
    objects[2] = (
        f"<< /Type /Pages /Count {page_count} /Kids [{kids}] "
        f"/MediaBox [0 0 595 842] >>"
    ).encode("latin-1")

    for page_id, content_id, stream in zip(page_object_ids, content_object_ids, content_streams, strict=True):
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("latin-1")
        objects[content_id] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"\nendstream"
        )

    pdf = bytearray()
    pdf.extend(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")

    offsets: dict[int, int] = {}
    for object_id in sorted(objects):
        offsets[object_id] = len(pdf)
        pdf.extend(f"{object_id} 0 obj\n".encode("latin-1"))
        pdf.extend(objects[object_id])
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {max(object_ids) + 1}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for object_id in range(1, max(object_ids) + 1):
        offset = offsets.get(object_id, 0)
        pdf.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))

    pdf.extend(
        (
            f"trailer\n<< /Size {max(object_ids) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF"
        ).encode("latin-1")
    )
    return bytes(pdf)


def _render_pdf_page_content(page_entries: list[tuple[str, str]]) -> bytes:
    commands: list[bytes] = []
    y = 790
    for style, text in page_entries:
        if style == "space":
            y -= 8
            continue
        if y < 54:
            break
        font_name, font_size, color, line_height = _pdf_style(style)
        commands.append(
            f"BT /{font_name} {font_size} Tf {color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg 48 {y} Td ".encode(
                "latin-1"
            )
            + _pdf_literal(text)
            + b" Tj ET"
        )
        y -= line_height
    return b"\n".join(commands)


def _pdf_style(style: str) -> tuple[str, int, tuple[float, float, float], int]:
    if style == "title":
        return ("F2", 16, (0.0, 0.141, 0.561), 24)
    if style == "section":
        return ("F2", 12, (0.0, 0.141, 0.561), 18)
    if style == "item_title":
        return ("F2", 11, (0.122, 0.227, 0.353), 17)
    if style == "meta":
        return ("F1", 10, (0.278, 0.322, 0.396), 16)
    return ("F1", 10, (0.122, 0.227, 0.353), 14)


def _pdf_literal(text: str) -> bytes:
    raw = (text or "").encode("latin-1", "replace")
    raw = raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    return b"(" + raw + b")"
