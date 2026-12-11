"""Excel and PDF downloads of the daily report.

Excel runs from the first of the month through today. PDF is the single day.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PURPLE = '660066'
LILAC = 'F0E0F6'
PALE = 'F6EEF9'
WHITE = 'FFFFFF'
INK = '2A102A'
LINE = 'C9A8D4'

STAFF_ROWS = (
    ('management', 'Management'),
    ('lunch_managers', 'Lunch Managers'),
    ('breakfast_managers', 'Breakfast Managers'),
    ('kitchen_pass', 'Kitchen Pass'),
    ('bar', 'Bar'),
    ('bar_backs', 'Bar Backs'),
    ('waiters', 'Waiters'),
    ('runners', 'Runners'),
    ('hostess', 'Hostess'),
)
NOTES = (
    ('breakfast', 'Managers Breakfast Report', True),
    ('lunch', 'Managers Lunch Report', True),
    ('staff', 'Staff issues', False),
    ('bag_search', 'Bag Search', False),
    ('maintenance', 'Maintenance Issues', False),
    ('garden', 'Garden issues', False),
    ('lost_found', 'Lost and Found', False),
    ('cashup', 'Cash-up Issues', False),
)


def _text(value) -> str:
    if value is None:
        return ''
    return str(value).strip()


def _amount(value) -> str:
    raw = _text(value)
    if not raw:
        return ''
    try:
        amount = Decimal(raw)
    except (InvalidOperation, ValueError):
        return raw
    rendered = f'{amount:.2f}'
    if rendered.endswith('.00'):
        return rendered[:-3]
    return rendered


def _excel_value(value):
    raw = _text(value)
    if not raw:
        return None
    try:
        amount = Decimal(raw)
    except (InvalidOperation, ValueError):
        return raw
    if amount == amount.to_integral_value():
        return int(amount)
    return float(amount)


def _filename(day, extension: str, monthly=False) -> str:
    if monthly:
        return f'Lazio-Blu-Daily-Report-{day.strftime("%B-%Y")}.{extension}'
    return f'Lazio-Blu-Daily-Report-{day.isoformat()}.{extension}'


class _Sheet:
    def __init__(self, day, workbook=None, worksheet=None):
        self.wb = workbook or Workbook()
        self.ws = worksheet or self.wb.active
        self.ws.title = day.strftime('%d %b')[:31]
        self.row = 1
        self.columns = 9
        widths = (24, 16, 22, 16, 22, 16, 20, 16, 18)
        for index, width in enumerate(widths, 1):
            self.ws.column_dimensions[get_column_letter(index)].width = width
        self.ws.page_setup.orientation = 'landscape'
        self.ws.page_setup.fitToWidth = 1
        self.ws.page_setup.fitToHeight = 0
        self.ws.page_setup.paperSize = self.ws.PAPERSIZE_A4
        self.ws.sheet_properties.pageSetUpPr.fitToPage = True
        self.ws.page_setup.horizontalCentered = True
        self.ws.oddHeader.center.text = 'Lazio Blu Daily Report'
        self.border = Border(
            left=Side(style='thin', color=LINE),
            right=Side(style='thin', color=LINE),
            top=Side(style='thin', color=LINE),
            bottom=Side(style='thin', color=LINE),
        )
        self.purple = PatternFill('solid', fgColor=PURPLE)
        self.lilac = PatternFill('solid', fgColor=LILAC)
        self.pale = PatternFill('solid', fgColor=PALE)
        self.white = PatternFill('solid', fgColor=WHITE)
        self.white_font = Font(name='Calibri', bold=True, color=WHITE, size=11)
        self.label_font = Font(name='Calibri', bold=True, color='4A1248', size=10)
        self.value_font = Font(name='Calibri', color=INK, size=10)
        self.title_font = Font(name='Calibri', bold=True, color=PURPLE, size=18)

    def _paint(self, cell, fill, font, align='left', wrap=False):
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal=align, vertical='center', wrap_text=wrap)
        cell.border = self.border

    def add(self, values, *, fill=None, font=None, height=None, merge=None, aligns=None, wrap=False):
        padded = list(values) + [None] * (self.columns - len(values))
        for column, value in enumerate(padded, 1):
            cell = self.ws.cell(self.row, column, _excel_value(value) if value is not None else None)
            chosen = fill if not isinstance(fill, (list, tuple)) else (fill[column - 1] if column - 1 < len(fill) else self.white)
            chosen_font = font or self.value_font
            align = 'left'
            if aligns and column - 1 < len(aligns):
                align = aligns[column - 1]
            self._paint(cell, chosen or self.white, chosen_font, align, wrap)
        if merge:
            self.ws.merge_cells(
                start_row=self.row, start_column=merge[0],
                end_row=self.row, end_column=merge[1],
            )
        if height:
            self.ws.row_dimensions[self.row].height = height
        self.row += 1

    def band(self, text):
        self.add(
            [text], fill=self.purple, font=self.white_font,
            height=22, merge=(1, self.columns),
        )

    def gap(self):
        self.row += 1

    def save(self) -> bytes:
        buffer = BytesIO()
        self.wb.save(buffer)
        return buffer.getvalue()


def _pair_fills(sheet):
    return [sheet.lilac, sheet.white] * 4 + [sheet.white]


def _fill_day(sheet, day, report, calc, cashup_day):
    """Write one day's report onto a worksheet."""
    sheet.add(
        ['Lazio Blu Daily Report'],
        fill=sheet.white, font=sheet.title_font, height=28,
        merge=(1, sheet.columns), aligns=['center'],
    )
    sheet.add(
        ['DAY:', day.strftime('%A'), 'MONTH:', day.strftime('%B %Y'), 'REPORT COMPILED BY:', report.get('compiled_by') or ''],
        fill=[sheet.lilac, sheet.white, sheet.lilac, sheet.white, sheet.lilac, sheet.white, sheet.white, sheet.white, sheet.white],
        font=sheet.label_font, height=20,
    )
    sheet.add(
        ["ENSURE ALL TOTALS ARE ENTERED IN CORRECTLY AND THE FORMULA WILL CALCULATE (DON'T FORGET FUNCTIONS!!!!)"],
        fill=sheet.purple, font=sheet.white_font, height=22, merge=(1, sheet.columns), aligns=['center'],
    )
    headers = ['Entire Day', '', 'Lunch Summary', '', 'Breakfast Summary', '', 'Function Totals', '']
    sheet.add(headers, fill=sheet.purple, font=sheet.white_font, height=20, aligns=['center'] * 8)
    sheet.ws.merge_cells(start_row=sheet.row - 1, start_column=1, end_row=sheet.row - 1, end_column=2)
    sheet.ws.merge_cells(start_row=sheet.row - 1, start_column=3, end_row=sheet.row - 1, end_column=4)
    sheet.ws.merge_cells(start_row=sheet.row - 1, start_column=5, end_row=sheet.row - 1, end_column=6)
    sheet.ws.merge_cells(start_row=sheet.row - 1, start_column=7, end_row=sheet.row - 1, end_column=8)

    entire = report['entire']
    lunch = report['lunch']
    breakfast = report['breakfast']
    rows = [
        ['Total Covers:', entire.get('covers'), 'No. of Pax:', lunch.get('pax'), 'No. of Pax:', breakfast.get('pax'), 'Deposit Paid:', _amount(calc['func_deposit'])],
        ['Food Revenue:', entire.get('food'), 'Food Revenue:', lunch.get('food'), 'Food Revenue:', breakfast.get('food'), 'Total Pax', _amount(calc['func_pax'])],
        ['Bev Revenue:', entire.get('bev'), 'Bev Revenue:', lunch.get('bev'), 'Bev Revenue:', breakfast.get('bev'), 'Total Bill Amount', _amount(calc['func_bill'])],
        ['Miscellaneous', entire.get('misc'), 'Miscellaneous', lunch.get('misc'), 'Miscellaneous', breakfast.get('misc'), '', ''],
        ['Total Revenue:', entire.get('total'), 'Lunch Total:', lunch.get('total'), 'Breakfast Total:', breakfast.get('total'), '% of Turnover', _pct(calc['func_pct'])],
        ['Ave Spend / Head:', _amount(calc['entire_ave']), 'Ave spend / Head:', _amount(calc['lunch_ave']), 'Ave spend / Head:', _amount(calc['breakfast_ave']), 'Functions APH', _amount(calc['func_aph'])],
    ]
    right = ['left', 'right'] * 4 + ['left']
    for values in rows:
        sheet.add(values, fill=_pair_fills(sheet), font=sheet.label_font, aligns=right, height=18)

    sheet.gap()
    sheet.band('Functions Summary')
    functions = report['functions']
    sheet.add(
        [f'Function {index + 1}' for index in range(4) for _ in range(2)],
        fill=sheet.purple, font=sheet.white_font, aligns=['center'] * 8, height=18,
    )
    for start in (1, 3, 5, 7):
        sheet.ws.merge_cells(start_row=sheet.row - 1, start_column=start, end_row=sheet.row - 1, end_column=start + 1)
    for label, field in (
        ('Deposit Paid', 'deposit'),
        ('Number of Guests', 'guests'),
        ('Total Bill Amount', 'bill'),
        ('Table Number', 'table'),
        ('Contact Person', 'contact'),
    ):
        values = []
        for func in functions:
            values.extend([label, func.get(field)])
        sheet.add(values, fill=_pair_fills(sheet), font=sheet.label_font, aligns=right, height=18)

    sheet.gap()
    sheet.band('FOH Staff on duty')
    for key, label in STAFF_ROWS:
        names = [name for name in report['staff'].get(key, []) if _text(name)]
        sheet.add(
            [label, *names],
            fill=[sheet.lilac] + [sheet.white] * (sheet.columns - 1),
            font=sheet.label_font, height=18,
        )

    sheet.gap()
    info = report['info']
    sheet.band('General Info')
    sheet.add(
        ['Reservations (PAX)', 'Lunch', info.get('reservations_lunch'), 'Breakfast', info.get('reservations_breakfast'), 'Weather', info.get('weather'), 'Wind', info.get('wind')],
        fill=_pair_fills(sheet), font=sheet.label_font, height=18,
    )
    sheet.add(
        ['', 'Temperature', info.get('temperature'), 'Specials', info.get('specials')],
        fill=_pair_fills(sheet), font=sheet.label_font, height=18,
    )
    sheet.add(
        ['Walk ins (PAX)', 'Lunch', info.get('walkins_lunch'), 'Breakfast', info.get('walkins_breakfast')],
        fill=_pair_fills(sheet), font=sheet.label_font, height=18,
    )
    sheet.add(
        ['No shows (PAX)', 'Lunch', info.get('noshows_lunch'), 'Breakfast', info.get('noshows_breakfast')],
        fill=_pair_fills(sheet), font=sheet.label_font, height=18,
    )
    sheet.add(['Regulars', info.get('regulars')], fill=[sheet.lilac, sheet.white], font=sheet.label_font, merge=(2, sheet.columns), height=18)
    sheet.add(['Comments', info.get('comments')], fill=[sheet.lilac, sheet.white], font=sheet.label_font, merge=(2, sheet.columns), wrap=True, height=18)

    for key, label, tall in NOTES:
        text = _text(report['notes'].get(key))
        sheet.band(label)
        sheet.add(
            [text], fill=sheet.white, font=sheet.value_font,
            merge=(1, sheet.columns), wrap=True,
            height=_note_height(text, tall), aligns=['left'],
        )

    departments = ', '.join(
        f"{dept['name']} {_amount(dept['turnover'])}" for dept in cashup_day.get('departments') or []
    )
    cash_line = (
        f"Cash-up ({cashup_day.get('status') or 'No cash-up yet'}): "
        f"turnover {_amount(cashup_day.get('turnover'))}, "
        f"cash {_amount(cashup_day.get('cash'))}, "
        f"card {_amount(cashup_day.get('card'))}, "
        f"credit sale {_amount(cashup_day.get('credit_sale'))}"
    )
    if departments:
        cash_line = f'{cash_line}. {departments}'
    sheet.add([cash_line], fill=sheet.pale, font=sheet.value_font, merge=(1, sheet.columns), wrap=True, height=32)

    _excel_lines(sheet, 'Stock In/Out', ['Stock Item Name', 'Units Out', 'Units In', 'Reason'], report.get('stock') or [], ('item', 'units_out', 'units_in', 'reason'))
    _excel_lines(sheet, 'Beverage voids', ['Stock Item Name', 'Value', 'Employee', 'Manager', 'Reason for Void'], report.get('voids_bev') or [], ('item', 'value', 'employee', 'manager', 'reason'))
    _excel_lines(sheet, 'Food voids', ['Stock Item Name', 'Value', 'Employee', 'Manager', 'Reason for Void'], report.get('voids_food') or [], ('item', 'value', 'employee', 'manager', 'reason'))
    sheet.add(
        [f"Total Beverage Voids: {_amount(calc['voids_bev'])}    Total Food Voids: {_amount(calc['voids_food'])}    All voids: {_amount(calc['voids_all'])}"],
        fill=sheet.pale, font=sheet.label_font, merge=(1, sheet.columns), height=18,
    )
    _excel_lines(sheet, 'Beverage discounts', ['Stock Item Name', 'Discount given', 'Employee', 'Reason'], report.get('discounts_bev') or [], ('item', 'amount', 'employee', 'reason'))
    _excel_lines(sheet, 'Food discounts', ['Stock Item Name', 'Discount given', 'Employee', 'Reason'], report.get('discounts_food') or [], ('item', 'amount', 'employee', 'reason'))
    sheet.add(
        [f"Total Beverage Discounts: {_amount(calc['disc_bev'])}    Total Food Discounts: {_amount(calc['disc_food'])}    All discounts: {_amount(calc['disc_all'])}"],
        fill=sheet.pale, font=sheet.label_font, merge=(1, sheet.columns), height=18,
    )
    _excel_lines(sheet, 'Beverage promos', ['Stock Item Name', 'Promo Amount', 'Employee', 'Reason'], report.get('promos_bev') or [], ('item', 'amount', 'employee', 'reason'))
    _excel_lines(sheet, 'Food promos', ['Stock Item Name', 'Promo Amount', 'Employee', 'Reason'], report.get('promos_food') or [], ('item', 'amount', 'employee', 'reason'))
    _excel_lines(sheet, "Management Promo's", ['Item', 'Amount'], report.get('promos_mgmt') or [], ('item', 'amount'))
    sheet.add(
        [f"Total Management Promos: {_amount(calc['promo_mgmt'])}    All promos: {_amount(calc['promo_all'])}"],
        fill=sheet.pale, font=sheet.label_font, merge=(1, sheet.columns), height=18,
    )


def build_excel(day, report, calc, cashup_day) -> bytes:
    """Workbook of the daily report for one date."""
    sheet = _Sheet(day)
    _fill_day(sheet, day, report, calc, cashup_day)
    return sheet.save()


def build_month_excel(entries) -> bytes:
    """One workbook for a month, with a sheet for each day."""
    workbook = Workbook()
    for index, (day, report, calc, cashup_day) in enumerate(entries):
        worksheet = workbook.active if index == 0 else workbook.create_sheet()
        sheet = _Sheet(day, workbook, worksheet)
        _fill_day(sheet, day, report, calc, cashup_day)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _excel_lines(sheet, title, headers, rows, fields):
    if not rows:
        return
    sheet.gap()
    sheet.band(title)
    sheet.add(headers, fill=sheet.purple, font=sheet.white_font, height=18)
    for row in rows:
        sheet.add([row.get(field) for field in fields], fill=sheet.white, font=sheet.value_font, height=18)


def _note_height(text, tall):
    lines = max(1, text.count('\n') + 1 + len(text) // 110)
    return max(72 if tall else 36, lines * 15 + 8)


def _pct(value) -> str:
    if value is None:
        return ''
    return f'{Decimal(value):.1f}%'


def build_pdf(day, report, calc, cashup_day) -> bytes:
    """Landscape PDF of the daily report for one date."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=10 * mm, rightMargin=10 * mm, topMargin=8 * mm, bottomMargin=8 * mm,
        title=f'Lazio Blu Daily Report {day.strftime("%d %b %Y")}',
    )
    width = landscape(A4)[0] - 20 * mm
    story = [
        Paragraph('Lazio Blu Daily Report', _style('title', 16, PURPLE, 'center')),
        Spacer(1, 2 * mm),
        _meta_table(day, report, width),
        Spacer(1, 1.5 * mm),
        _banner(width),
        Spacer(1, 2 * mm),
        _revenue_table(report, calc, width),
        Spacer(1, 3 * mm),
        _section('Functions Summary', width),
        _function_table(report, width),
        Spacer(1, 3 * mm),
        _section('FOH Staff on duty', width),
        _staff_table(report, width),
        Spacer(1, 3 * mm),
        _section('General Info', width),
        _info_table(report, width),
    ]
    for key, label, _tall in NOTES:
        story.append(Spacer(1, 2 * mm))
        story.append(_section(label, width))
        story.append(_note_block(_text(report['notes'].get(key)), width))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(_escape(_cash_line(cashup_day)), _style('body', 8, INK)))
    story.extend(_pdf_lines(
        'Stock In/Out',
        ['Stock Item Name', 'Units Out', 'Units In', 'Reason'],
        report.get('stock') or [],
        ('item', 'units_out', 'units_in', 'reason'),
        width,
    ))
    story.extend(_pdf_lines('Beverage voids', ['Stock Item Name', 'Value', 'Employee', 'Manager', 'Reason'], report.get('voids_bev') or [], ('item', 'value', 'employee', 'manager', 'reason'), width))
    story.extend(_pdf_lines('Food voids', ['Stock Item Name', 'Value', 'Employee', 'Manager', 'Reason'], report.get('voids_food') or [], ('item', 'value', 'employee', 'manager', 'reason'), width))
    story.append(Paragraph(
        _escape(f"Total Beverage Voids: {_amount(calc['voids_bev'])}    Total Food Voids: {_amount(calc['voids_food'])}    All voids: {_amount(calc['voids_all'])}"),
        _style('sum', 8, PURPLE),
    ))
    story.extend(_pdf_lines('Beverage discounts', ['Stock Item Name', 'Discount given', 'Employee', 'Reason'], report.get('discounts_bev') or [], ('item', 'amount', 'employee', 'reason'), width))
    story.extend(_pdf_lines('Food discounts', ['Stock Item Name', 'Discount given', 'Employee', 'Reason'], report.get('discounts_food') or [], ('item', 'amount', 'employee', 'reason'), width))
    story.append(Paragraph(
        _escape(f"Total Beverage Discounts: {_amount(calc['disc_bev'])}    Total Food Discounts: {_amount(calc['disc_food'])}    All discounts: {_amount(calc['disc_all'])}"),
        _style('sum', 8, PURPLE),
    ))
    story.extend(_pdf_lines('Beverage promos', ['Stock Item Name', 'Promo Amount', 'Employee', 'Reason'], report.get('promos_bev') or [], ('item', 'amount', 'employee', 'reason'), width))
    story.extend(_pdf_lines('Food promos', ['Stock Item Name', 'Promo Amount', 'Employee', 'Reason'], report.get('promos_food') or [], ('item', 'amount', 'employee', 'reason'), width))
    story.extend(_pdf_lines("Management Promo's", ['Item', 'Amount'], report.get('promos_mgmt') or [], ('item', 'amount'), width))
    story.append(Paragraph(
        _escape(f"Total Management Promos: {_amount(calc['promo_mgmt'])}    All promos: {_amount(calc['promo_all'])}"),
        _style('sum', 8, PURPLE),
    ))
    doc.build(story)
    return buffer.getvalue()


def _style(name, size, color, align='left'):
    return ParagraphStyle(
        name, fontName='Helvetica-Bold' if name in {'title', 'band', 'sum'} else 'Helvetica',
        fontSize=size, leading=size + 2, textColor=colors.HexColor(f'#{color}'),
        alignment={'left': 0, 'center': 1, 'right': 2}[align],
    )


def _escape(value) -> str:
    return (
        _text(value)
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
        .replace('\n', '<br/>')
    )


def _section(text, width):
    table = Table([[text]], colWidths=[width])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(f'#{PURPLE}')),
        ('TEXTCOLOR', (0, 0), (-1, -1), colors.white),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    return table


def _banner(width):
    table = Table([[
        "ENSURE ALL TOTALS ARE ENTERED IN CORRECTLY AND THE FORMULA WILL CALCULATE (DON'T FORGET FUNCTIONS!!!!)"
    ]], colWidths=[width])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(f'#{PURPLE}')),
        ('TEXTCOLOR', (0, 0), (-1, -1), colors.white),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    return table


def _grid(data, width, header=False, label_columns=(), spans=(), value_align='RIGHT'):
    count = max(len(row) for row in data)
    data = [row + [''] * (count - len(row)) for row in data]
    table = Table(data, colWidths=[width / count] * count, repeatRows=1 if header else 0)
    style = [
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor(f'#{LINE}')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('TEXTCOLOR', (0, 0), (-1, -1), colors.HexColor(f'#{INK}')),
    ]
    if header:
        style.extend([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(f'#{PURPLE}')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        ])
    start = 1 if header else 0
    for column in label_columns:
        style.append(('BACKGROUND', (column, start), (column, -1), colors.HexColor(f'#{LILAC}')))
        style.append(('FONTNAME', (column, start), (column, -1), 'Helvetica-Bold'))
        style.append(('TEXTCOLOR', (column, start), (column, -1), colors.HexColor('#4A1248')))
    for column in range(count):
        if column not in label_columns:
            style.append(('ALIGN', (column, start), (column, -1), value_align))
    for start_col, end_col, row in spans:
        style.append(('SPAN', (start_col, row), (end_col, row)))
    table.setStyle(TableStyle(style))
    return table


def _meta_table(day, report, width):
    return _grid([[
        'DAY:', day.strftime('%A'),
        'MONTH:', day.strftime('%B %Y'),
        'REPORT COMPILED BY:', report.get('compiled_by') or '',
    ]], width, label_columns=(0, 2, 4))


def _revenue_table(report, calc, width):
    entire = report['entire']
    lunch = report['lunch']
    breakfast = report['breakfast']
    return _grid([
        ['Entire Day', '', 'Lunch Summary', '', 'Breakfast Summary', '', 'Function Totals', ''],
        ['Total Covers:', _text(entire.get('covers')), 'No. of Pax:', _text(lunch.get('pax')), 'No. of Pax:', _text(breakfast.get('pax')), 'Deposit Paid:', _amount(calc['func_deposit'])],
        ['Food Revenue:', _text(entire.get('food')), 'Food Revenue:', _text(lunch.get('food')), 'Food Revenue:', _text(breakfast.get('food')), 'Total Pax', _amount(calc['func_pax'])],
        ['Bev Revenue:', _text(entire.get('bev')), 'Bev Revenue:', _text(lunch.get('bev')), 'Bev Revenue:', _text(breakfast.get('bev')), 'Total Bill Amount', _amount(calc['func_bill'])],
        ['Miscellaneous', _text(entire.get('misc')), 'Miscellaneous', _text(lunch.get('misc')), 'Miscellaneous', _text(breakfast.get('misc')), '', ''],
        ['Total Revenue:', _text(entire.get('total')), 'Lunch Total:', _text(lunch.get('total')), 'Breakfast Total:', _text(breakfast.get('total')), '% of Turnover', _pct(calc['func_pct'])],
        ['Ave Spend / Head:', _amount(calc['entire_ave']), 'Ave spend / Head:', _amount(calc['lunch_ave']), 'Ave spend / Head:', _amount(calc['breakfast_ave']), 'Functions APH', _amount(calc['func_aph'])],
    ], width, header=True, label_columns=(0, 2, 4, 6), spans=((0, 1, 0), (2, 3, 0), (4, 5, 0), (6, 7, 0)))


def _function_table(report, width):
    functions = report['functions']
    rows = [[item for index in range(4) for item in (f'Function {index + 1}', '')]]
    for label, field in (
        ('Deposit Paid', 'deposit'),
        ('Number of Guests', 'guests'),
        ('Total Bill Amount', 'bill'),
        ('Table Number', 'table'),
        ('Contact Person', 'contact'),
    ):
        rows.append([item for func in functions for item in (label, _text(func.get(field)))])
    return _grid(rows, width, header=True, label_columns=(0, 2, 4, 6), spans=((0, 1, 0), (2, 3, 0), (4, 5, 0), (6, 7, 0)))


def _staff_table(report, width):
    rows = []
    for key, label in STAFF_ROWS:
        names = [_text(name) for name in report['staff'].get(key, []) if _text(name)]
        rows.append([label, *names])
    return _grid(rows, width, label_columns=(0,), value_align='LEFT')


def _info_table(report, width):
    info = report['info']
    return _grid([
        ['Reservations (PAX)', 'Lunch', _text(info.get('reservations_lunch')), 'Breakfast', _text(info.get('reservations_breakfast')), 'Weather', _text(info.get('weather'))],
        ['Wind', _text(info.get('wind')), 'Temperature', _text(info.get('temperature')), 'Specials', _text(info.get('specials')), ''],
        ['Walk ins (PAX)', 'Lunch', _text(info.get('walkins_lunch')), 'Breakfast', _text(info.get('walkins_breakfast')), '', '', ''],
        ['No shows (PAX)', 'Lunch', _text(info.get('noshows_lunch')), 'Breakfast', _text(info.get('noshows_breakfast')), '', '', ''],
        ['Regulars', _text(info.get('regulars')), '', '', '', '', ''],
        ['Comments', _text(info.get('comments')), '', '', '', '', ''],
    ], width, label_columns=(0,), value_align='LEFT')


def _note_block(text, width):
    table = Table([[Paragraph(_escape(text) or '&nbsp;', _style('note', 8, INK))]], colWidths=[width])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.white),
        ('BOX', (0, 0), (-1, -1), 0.4, colors.HexColor(f'#{LINE}')),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    return table


def _cash_line(cashup_day) -> str:
    departments = ', '.join(
        f"{dept['name']} {_amount(dept['turnover'])}" for dept in cashup_day.get('departments') or []
    )
    line = (
        f"Cash-up ({cashup_day.get('status') or 'No cash-up yet'}): "
        f"turnover {_amount(cashup_day.get('turnover'))}, "
        f"cash {_amount(cashup_day.get('cash'))}, "
        f"card {_amount(cashup_day.get('card'))}, "
        f"credit sale {_amount(cashup_day.get('credit_sale'))}"
    )
    if departments:
        line = f'{line}. {departments}'
    return line


def _pdf_lines(title, headers, rows, fields, width):
    if not rows:
        return []
    data = [headers]
    for row in rows:
        data.append([_text(row.get(field)) for field in fields])
    return [Spacer(1, 2 * mm), _section(title, width), _grid(data, width, header=True)]


def download_name(day, extension: str, monthly=False) -> str:
    return _filename(day, extension, monthly)
