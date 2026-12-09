import csv
import json
import os
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from PIL import Image, ImageDraw, ImageFont

CSV_PATH = "RoadMap.csv"
OUT_DIR = "reports"
PAGES_BASE_URL = "https://sigmaperu.github.io/RoadMap"

CENTERS_ORDER = ["0374-ATE", "0780-ATE2", "0754-CHANCAY"]
CENTER_EMBED_COLORS = {
    "RESUMEN": 16292642,      # #f89b22
    "0374-ATE": 2627406,      # #28174E
    "0780-ATE2": 6953882,     # #6a1b9a
    "0754-CHANCAY": 16292642, # #f89b22
}
TRUCKS_EXCLUDED = {"FRT-001", "RES-CLI"}
LIMA_TZ = timezone(timedelta(hours=-5))

# Paleta visual
C_BG = "#f4f3f8"
C_WHITE = "#ffffff"
C_PURPLE = "#28174E"
C_VIOLET = "#6a1b9a"
C_ORANGE = "#f89b22"
C_ORANGE_DARK = "#c2410c"
C_BLUE = "#1d4ed8"
C_RED = "#c61c27"
C_TEXT = "#18181b"
C_MUTED = "#71717a"
C_BORDER = "#e4e4e7"
C_ZEBRA = "#faf9fc"
C_TOTAL_BG = "#efeaf7"


def clean_str(val):
    return str(val or "").strip()


def norm_key(text):
    s = unicodedata.normalize("NFKD", str(text or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def to_num(val):
    s = clean_str(val)
    if not s:
        return 0.0
    if "," in s and "." in s:
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def safe_div(a, b):
    return a / b if b else 0.0


def load_font(size, bold=False):
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def text_width(draw, text, font):
    bbox = draw.textbbox((0, 0), str(text), font=font)
    return bbox[2] - bbox[0]


def draw_right(draw, x_right, y, text, font, fill):
    draw.text((x_right - text_width(draw, text, font), y), str(text), font=font, fill=fill)


def draw_center(draw, x_left, x_right, y, text, font, fill):
    w = text_width(draw, text, font)
    draw.text((x_left + (x_right - x_left - w) / 2, y), str(text), font=font, fill=fill)


def find_col(headers_norm, candidates, fallback_idx):
    for cand in candidates:
        for idx, h in enumerate(headers_norm):
            if h == cand or cand in h:
                return idx
    return fallback_idx


def load_units_by_center(csv_path):
    with open(csv_path, "r", encoding="utf-8-sig", errors="replace") as f:
        lines = f.read().splitlines()

    if not lines:
        raise RuntimeError("RoadMap.csv está vacío.")

    delim = ";" if lines[0].count(";") > lines[0].count(",") else ","
    rows = [r for r in csv.reader(lines, delimiter=delim) if any(c.strip() for c in r)]
    headers_norm = [norm_key(h) for h in rows[0]]
    data = rows[1:]

    idx_fecha = find_col(headers_norm, ["deliverydate", "fecha"], 0)
    idx_centro = find_col(headers_norm, ["location", "centro", "cd"], 1)
    idx_placa = find_col(headers_norm, ["vehiclekey", "placa", "vehiculo"], 2)
    idx_cli = find_col(headers_norm, ["customeraccount", "codcliente", "cliente"], 3)
    idx_kg = find_col(headers_norm, ["weight", "peso", "kg"], 10)
    idx_soles = find_col(headers_norm, ["quantityvalorizacion", "valorizacion", "soles"], 11)
    idx_pedido = find_col(headers_norm, ["ordernumber", "orderid", "orderkey", "pedido", "nrodocumento"], None)

    fecha_op = (
        clean_str(data[0][idx_fecha]).split(" ")[0]
        if data and idx_fecha < len(data[0])
        else datetime.now(LIMA_TZ).strftime("%d/%m/%Y")
    )

    agg = defaultdict(lambda: {"clientes": set(), "kg": 0.0, "soles": 0.0})
    pedidos_set = set()
    pedidos_rows = 0

    for r in data:
        if len(r) <= max(idx_centro, idx_placa, idx_cli, idx_kg, idx_soles):
            continue
        centro = clean_str(r[idx_centro]).upper()
        placa = clean_str(r[idx_placa]).upper()
        if not centro or not placa or placa in TRUCKS_EXCLUDED:
            continue

        cli = clean_str(r[idx_cli])
        entry = agg[(centro, placa)]
        if cli:
            entry["clientes"].add(cli)
        entry["kg"] += to_num(r[idx_kg])
        entry["soles"] += to_num(r[idx_soles])

        pedidos_rows += 1
        if idx_pedido is not None and idx_pedido < len(r):
            ped = clean_str(r[idx_pedido])
            if ped:
                pedidos_set.add((centro, ped))

    total_pedidos = len(pedidos_set) if pedidos_set else pedidos_rows

    by_center = defaultdict(list)
    for (centro, placa), vals in agg.items():
        by_center[centro].append({
            "centro": centro,
            "placa": placa,
            "clientes": len(vals["clientes"]),
            "kg": vals["kg"],
            "soles": vals["soles"],
        })

    for centro in by_center:
        by_center[centro].sort(key=lambda x: x["placa"])

    return fecha_op, by_center, total_pedidos


def render_resumen_image(centers_summary, fecha_op, total_pedidos, out_path):
    width = 960
    outer_pad = 16
    card_x0, card_x1 = outer_pad, width - outer_pad
    inner_x0, inner_x1 = card_x0 + 20, card_x1 - 20

    header_h = 92
    sec1_title_h = 30
    kpi_h = 84
    pill_h = 38
    sec2_title_h = 30
    table_head_h = 38
    row_h = 38
    total_row_h = 42
    footer_h = 34

    n_rows = max(len(centers_summary), 1)
    height = (
        outer_pad + header_h + 16 + sec1_title_h + kpi_h + 12 + pill_h
        + 18 + sec2_title_h + table_head_h + (n_rows * row_h)
        + total_row_h + footer_h + outer_pad
    )

    img = Image.new("RGB", (width, height), C_BG)
    draw = ImageDraw.Draw(img)

    f_kicker = load_font(12, bold=True)
    f_title = load_font(22, bold=True)
    f_sub = load_font(13)
    f_sec = load_font(15, bold=True)
    f_kpi_lbl = load_font(11, bold=True)
    f_kpi_val = load_font(20, bold=True)
    f_kpi_sub = load_font(11)
    f_pill_lbl = load_font(11, bold=True)
    f_pill_val = load_font(13, bold=True)
    f_th = load_font(13, bold=True)
    f_td = load_font(13)
    f_td_b = load_font(13, bold=True)
    f_pct = load_font(11)
    f_foot = load_font(11)

    # Tarjeta base
    draw.rounded_rectangle(
        [card_x0, outer_pad, card_x1, height - outer_pad],
        radius=14, fill=C_WHITE, outline=C_BORDER, width=1,
    )

    # Cabecera morada
    hdr_y0, hdr_y1 = outer_pad, outer_pad + header_h
    draw.rounded_rectangle([card_x0, hdr_y0, card_x1, hdr_y1], radius=14, fill=C_PURPLE)
    draw.rectangle([card_x0, hdr_y1 - 14, card_x1, hdr_y1], fill=C_PURPLE)
    draw.rectangle([card_x0, hdr_y1 - 3, card_x1, hdr_y1], fill=C_ORANGE)

    draw.text((inner_x0, hdr_y0 + 14), "ROADMAP  •  DASHBOARD OPERATIVO", font=f_kicker, fill=C_ORANGE)
    draw.text((inner_x0, hdr_y0 + 34), "Resumen Diario de Distribución – Región Lima", font=f_title, fill=C_WHITE)
    draw.text(
        (inner_x0, hdr_y0 + 64),
        f"Fecha operativa: {fecha_op}  •  Consolidado Global y Despliegue por CD",
        font=f_sub, fill="#d4d4d8",
    )

    tot_u = sum(c["unidades"] for c in centers_summary)
    tot_cli = sum(c["clientes"] for c in centers_summary)
    tot_kg = sum(c["kg"] for c in centers_summary)
    tot_soles = sum(c["soles"] for c in centers_summary)

    tot_ton = tot_kg / 1000.0
    ticket_prom = safe_div(tot_soles, tot_cli)
    drop_size = safe_div(tot_kg, tot_cli)
    carga_prom = safe_div(tot_kg, tot_u)
    paradas_viaje = safe_div(tot_cli, tot_u)

    # Sección 1: KPIs
    sec1_y = hdr_y1 + 16
    draw.text((inner_x0, sec1_y), "1. Consolidado Región Lima (KPIs & PIs)", font=f_sec, fill=C_PURPLE)

    kpi_y0 = sec1_y + sec1_title_h
    kpi_y1 = kpi_y0 + kpi_h
    gap = 12
    box_w = (inner_x1 - inner_x0 - gap * 3) / 4

    kpis = [
        ("TONELAJE TOTAL", f"{tot_ton:,.2f} T", f"{tot_kg:,.0f} kg planificados", C_PURPLE, C_TEXT),
        ("VALORIZACIÓN", f"S/ {tot_soles:,.0f}", f"Ticket Prom: S/ {ticket_prom:,.0f}", C_RED, C_RED),
        ("COBERTURA", f"{tot_cli:,} cli.", f"{total_pedidos:,} pedidos totales", C_ORANGE, C_TEXT),
        ("FLOTA ACTIVA", f"{tot_u} viajes", "Excluye FRT-001 / RES-CLI", C_VIOLET, C_VIOLET),
    ]
    for i, (lbl, val, sub, accent, val_color) in enumerate(kpis):
        bx0 = inner_x0 + i * (box_w + gap)
        bx1 = bx0 + box_w
        draw.rounded_rectangle([bx0, kpi_y0, bx1, kpi_y1], radius=10, fill=C_WHITE, outline=C_BORDER, width=1)
        draw.rectangle([bx0 + 1, kpi_y0 + 1, bx1 - 1, kpi_y0 + 5], fill=accent)
        draw.text((bx0 + 12, kpi_y0 + 13), lbl, font=f_kpi_lbl, fill=C_MUTED)
        draw.text((bx0 + 12, kpi_y0 + 32), val, font=f_kpi_val, fill=val_color)
        draw.text((bx0 + 12, kpi_y0 + 60), sub, font=f_kpi_sub, fill=C_MUTED)

    # 3 Píldoras de PIs
    pill_y0 = kpi_y1 + 12
    pill_y1 = pill_y0 + pill_h
    pill_w = (inner_x1 - inner_x0 - gap * 2) / 3

    pills = [
        ("DROP SIZE GLOBAL:", f"{drop_size:,.1f} kg/cli", "#f3e8ff", C_VIOLET),
        ("CARGA PROM. / VIAJE:", f"{carga_prom:,.0f} kg", "#fff7ed", C_ORANGE_DARK),
        ("PARADAS / VIAJE:", f"{paradas_viaje:,.1f} cli/u", "#eff6ff", C_BLUE),
    ]
    for i, (lbl, val, bg, lbl_color) in enumerate(pills):
        px0 = inner_x0 + i * (pill_w + gap)
        px1 = px0 + pill_w
        draw.rounded_rectangle([px0, pill_y0, px1, pill_y1], radius=10, fill=bg)
        w_lbl = text_width(draw, lbl, f_pill_lbl)
        w_val = text_width(draw, val, f_pill_val)
        total_w = w_lbl + 8 + w_val
        start_x = px0 + (pill_w - total_w) / 2
        draw.text((start_x, pill_y0 + 12), lbl, font=f_pill_lbl, fill=lbl_color)
        draw.text((start_x + w_lbl + 8, pill_y0 + 10), val, font=f_pill_val, fill=C_TEXT)

    # Sección 2: Tabla comparativa por CD
    sec2_y = pill_y1 + 18
    draw.text((inner_x0, sec2_y), "2. Comparativo por Centro de Distribución", font=f_sec, fill=C_PURPLE)

    c_cd_l = inner_x0 + 12
    c_ton_r = inner_x0 + 309
    c_sol_r = inner_x0 + 432
    c_cli_r = inner_x0 + 516
    c_pla_r = inner_x0 + 590
    c_ds_r = inner_x0 + 700
    c_cp_r = inner_x0 + 784
    c_kp_r = inner_x1 - 12

    th_y0 = sec2_y + sec2_title_h
    th_y1 = th_y0 + table_head_h
    draw.rounded_rectangle([inner_x0, th_y0, inner_x1, th_y1], radius=8, fill=C_PURPLE)
    draw.rectangle([inner_x0, th_y1 - 8, inner_x1, th_y1], fill=C_PURPLE)

    th_ty = th_y0 + 11
    draw.text((c_cd_l, th_ty), "Centro", font=f_th, fill=C_WHITE)
    draw_right(draw, c_ton_r, th_ty, "Tonelaje", f_th, C_WHITE)
    draw_right(draw, c_sol_r, th_ty, "Soles", f_th, C_WHITE)
    draw_right(draw, c_cli_r, th_ty, "Clientes", f_th, C_WHITE)
    draw_right(draw, c_pla_r, th_ty, "Placas", f_th, C_WHITE)
    draw_right(draw, c_ds_r, th_ty, "Drop Size", f_th, C_WHITE)
    draw_right(draw, c_cp_r, th_ty, "Cli/Placa", f_th, C_WHITE)
    draw_right(draw, c_kp_r, th_ty, "Kg/Placa", f_th, C_WHITE)

    y = th_y1
    for idx, c in enumerate(centers_summary):
        bg = C_WHITE if idx % 2 == 0 else C_ZEBRA
        draw.rectangle([inner_x0, y, inner_x1, y + row_h], fill=bg)
        draw.line([inner_x0, y + row_h, inner_x1, y + row_h], fill=C_BORDER, width=1)

        ty = y + 11
        cd_ton = c["kg"] / 1000.0
        cd_pct = safe_div(c["kg"] * 100.0, tot_kg)
        cd_ds = safe_div(c["kg"], c["clientes"])
        cd_cp = safe_div(c["clientes"], c["unidades"])
        cd_kp = safe_div(c["kg"], c["unidades"])

        pct_str = f" ({cd_pct:.0f}%)"
        ton_str = f"{cd_ton:,.2f} T"
        w_pct = text_width(draw, pct_str, f_pct)

        draw.text((c_cd_l, ty), c["centro"], font=f_td_b, fill=C_PURPLE)
        draw_right(draw, c_ton_r, ty + 2, pct_str, f_pct, C_MUTED)
        draw_right(draw, c_ton_r - w_pct, ty, ton_str, f_td_b, C_TEXT)
        draw_right(draw, c_sol_r, ty, f"S/ {c['soles']:,.0f}", f_td, C_TEXT)
        draw_right(draw, c_cli_r, ty, f"{c['clientes']:,}", f_td, C_TEXT)
        draw_right(draw, c_pla_r, ty, f"{c['unidades']}", f_td_b, C_TEXT)
        draw_right(draw, c_ds_r, ty, f"{cd_ds:,.1f} kg", f_td_b, C_VIOLET)
        draw_right(draw, c_cp_r, ty, f"{cd_cp:,.1f}", f_td, C_TEXT)
        draw_right(draw, c_kp_r, ty, f"{cd_kp:,.0f} kg", f_td, C_TEXT)
        y += row_h

    # Fila TOTAL LIMA
    draw.rectangle([inner_x0, y, inner_x1, y + total_row_h], fill=C_TOTAL_BG)
    draw.line([inner_x0, y, inner_x1, y], fill=C_PURPLE, width=2)
    tty = y + 13
    tot_pct_str = " (100%)"
    w_tpct = text_width(draw, tot_pct_str, f_pct)

    draw.text((c_cd_l, tty), "TOTAL LIMA", font=f_td_b, fill=C_PURPLE)
    draw_right(draw, c_ton_r, tty + 2, tot_pct_str, f_pct, C_MUTED)
    draw_right(draw, c_ton_r - w_tpct, tty, f"{tot_ton:,.2f} T", f_td_b, C_PURPLE)
    draw_right(draw, c_sol_r, tty, f"S/ {tot_soles:,.0f}", f_td_b, C_PURPLE)
    draw_right(draw, c_cli_r, tty, f"{tot_cli:,}", f_td_b, C_PURPLE)
    draw_right(draw, c_pla_r, tty, f"{tot_u}", f_td_b, C_VIOLET)
    draw_right(draw, c_ds_r, tty, f"{drop_size:,.1f} kg", f_td_b, C_VIOLET)
    draw_right(draw, c_cp_r, tty, f"{paradas_viaje:,.1f}", f_td_b, C_PURPLE)
    draw_right(draw, c_kp_r, tty, f"{carga_prom:,.0f} kg", f_td_b, C_PURPLE)

    fy = y + total_row_h + 10
    hora_gen = datetime.now(LIMA_TZ).strftime("%H:%M")
    draw.text(
        (inner_x0, fy),
        f"Excluye FRT-001 y RES-CLI  •  Dashboard: {PAGES_BASE_URL}/dashboard.html  •  Generado: {hora_gen} hrs",
        font=f_foot, fill=C_MUTED,
    )

    img.save(out_path, format="PNG", optimize=True)


def render_center_image(centro, units, fecha_op, out_path):
    width = 920
    outer_pad = 16
    card_x0, card_x1 = outer_pad, width - outer_pad
    inner_x0, inner_x1 = card_x0 + 20, card_x1 - 20

    header_h, kpi_h, table_head_h = 84, 74, 38
    row_h, total_row_h, footer_h = 34, 40, 34

    n_rows = max(len(units), 1)
    height = (
        outer_pad + header_h + 16 + kpi_h + 16 + table_head_h
        + (n_rows * row_h) + total_row_h + footer_h + outer_pad
    )

    img = Image.new("RGB", (width, height), C_BG)
    draw = ImageDraw.Draw(img)

    f_kicker = load_font(12, bold=True)
    f_title = load_font(22, bold=True)
    f_sub = load_font(13)
    f_kpi_lbl = load_font(11, bold=True)
    f_kpi_val = load_font(19, bold=True)
    f_th = load_font(13, bold=True)
    f_td = load_font(13)
    f_td_b = load_font(13, bold=True)
    f_foot = load_font(11)

    draw.rounded_rectangle([card_x0, outer_pad, card_x1, height - outer_pad], radius=14, fill=C_WHITE, outline=C_BORDER, width=1)

    hdr_y0, hdr_y1 = outer_pad, outer_pad + header_h
    draw.rounded_rectangle([card_x0, hdr_y0, card_x1, hdr_y1], radius=14, fill=C_PURPLE)
    draw.rectangle([card_x0, hdr_y1 - 14, card_x1, hdr_y1], fill=C_PURPLE)
    draw.rectangle([card_x0, hdr_y1 - 3, card_x1, hdr_y1], fill=C_ORANGE)

    draw.text((inner_x0, hdr_y0 + 14), "ROADMAP  •  UNIDADES PLANIFICADAS POR CENTRO", font=f_kicker, fill=C_ORANGE)
    draw.text((inner_x0, hdr_y0 + 34), f"Centro {centro}", font=f_title, fill=C_WHITE)
    draw_right(draw, inner_x1, hdr_y0 + 24, f"Fecha operativa: {fecha_op}", f_sub, "#e4e4e7")
    draw_right(draw, inner_x1, hdr_y0 + 46, f"{len(units)} unidades activas", f_kicker, C_ORANGE)

    tot_u = len(units)
    tot_cli = sum(u["clientes"] for u in units)
    tot_kg = sum(u["kg"] for u in units)
    tot_soles = sum(u["soles"] for u in units)

    kpi_y0, kpi_y1 = hdr_y1 + 16, hdr_y1 + 16 + kpi_h
    gap = 12
    box_w = (inner_x1 - inner_x0 - gap * 3) / 4
    kpis = [
        ("UNIDADES", f"{tot_u} placas", C_PURPLE),
        ("CLIENTES", f"{tot_cli:,}", C_BLUE),
        ("KG PLANIFICADOS", f"{tot_kg:,.1f} kg", C_VIOLET),
        ("SOLES PLANIFICADOS", f"S/ {tot_soles:,.0f}", C_RED),
    ]
    for i, (lbl, val, accent) in enumerate(kpis):
        bx0 = inner_x0 + i * (box_w + gap)
        bx1 = bx0 + box_w
        draw.rounded_rectangle([bx0, kpi_y0, bx1, kpi_y1], radius=10, fill=C_ZEBRA, outline=C_BORDER, width=1)
        draw.rectangle([bx0 + 1, kpi_y0 + 1, bx1 - 1, kpi_y0 + 5], fill=accent)
        draw.text((bx0 + 12, kpi_y0 + 14), lbl, font=f_kpi_lbl, fill=C_MUTED)
        draw.text((bx0 + 12, kpi_y0 + 34), val, font=f_kpi_val, fill=accent)

    c_idx0, c_idx1 = inner_x0, inner_x0 + 50
    c_cd0 = c_idx1 + 8
    c_pl0 = inner_x0 + 225
    c_cl1 = inner_x0 + 515
    c_kg1 = inner_x0 + 685
    c_so1 = inner_x1 - 12

    th_y0, th_y1 = kpi_y1 + 16, kpi_y1 + 16 + table_head_h
    draw.rounded_rectangle([inner_x0, th_y0, inner_x1, th_y1], radius=8, fill=C_PURPLE)
    draw.rectangle([inner_x0, th_y1 - 8, inner_x1, th_y1], fill=C_PURPLE)

    th_ty = th_y0 + 11
    draw_center(draw, c_idx0, c_idx1, th_ty, "#", f_th, C_WHITE)
    draw.text((c_cd0, th_ty), "Centro", font=f_th, fill=C_WHITE)
    draw.text((c_pl0, th_ty), "Placa", font=f_th, fill=C_WHITE)
    draw_right(draw, c_cl1, th_ty, "N° Clientes", f_th, C_WHITE)
    draw_right(draw, c_kg1, th_ty, "Kg Planificados", f_th, C_WHITE)
    draw_right(draw, c_so1, th_ty, "Soles Planificados", f_th, C_WHITE)

    y = th_y1
    if not units:
        draw.rectangle([inner_x0, y, inner_x1, y + row_h], fill=C_WHITE)
        draw_center(draw, inner_x0, inner_x1, y + 9, "Sin unidades planificadas para este centro.", f_td, C_MUTED)
        y += row_h
    else:
        for idx, u in enumerate(units, 1):
            bg = C_WHITE if idx % 2 == 1 else C_ZEBRA
            draw.rectangle([inner_x0, y, inner_x1, y + row_h], fill=bg)
            draw.line([inner_x0, y + row_h, inner_x1, y + row_h], fill=C_BORDER, width=1)

            ty = y + 9
            draw_center(draw, c_idx0, c_idx1, ty, str(idx), f_td, C_MUTED)
            draw.text((c_cd0, ty), u["centro"], font=f_td, fill=C_TEXT)
            draw.text((c_pl0, ty), u["placa"], font=f_td_b, fill=C_PURPLE)
            draw_right(draw, c_cl1, ty, f"{u['clientes']:,}", f_td_b, C_TEXT)
            draw_right(draw, c_kg1, ty, f"{u['kg']:,.1f} kg", f_td_b, C_TEXT)
            draw_right(draw, c_so1, ty, f"S/ {u['soles']:,.0f}", f_td_b, C_RED)
            y += row_h

    draw.rectangle([inner_x0, y, inner_x1, y + total_row_h], fill=C_TOTAL_BG)
    draw.line([inner_x0, y, inner_x1, y], fill=C_PURPLE, width=2)
    tty = y + 12
    draw.text((c_cd0, tty), f"TOTAL {centro}", font=f_td_b, fill=C_PURPLE)
    draw.text((c_pl0, tty), f"{tot_u} unidades", font=f_td_b, fill=C_PURPLE)
    draw_right(draw, c_cl1, tty, f"{tot_cli:,}", f_td_b, C_PURPLE)
    draw_right(draw, c_kg1, tty, f"{tot_kg:,.1f} kg", f_td_b, C_PURPLE)
    draw_right(draw, c_so1, tty, f"S/ {tot_soles:,.0f}", f_td_b, C_RED)

    fy = y + total_row_h + 10
    hora_gen = datetime.now(LIMA_TZ).strftime("%H:%M")
    draw.text(
        (inner_x0, fy),
        f"Excluye FRT-001 y RES-CLI  •  Ordenado por Placa (A-Z)  •  Generado: {hora_gen} hrs",
        font=f_foot, fill=C_MUTED,
    )

    img.save(out_path, format="PNG", optimize=True)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    fecha_op, by_center, total_pedidos = load_units_by_center(CSV_PATH)
    now_lima = datetime.now(LIMA_TZ)
    version_tag = now_lima.strftime("%Y%m%d%H%M%S")

    ordered_centers = list(CENTERS_ORDER) + [c for c in sorted(by_center.keys()) if c not in CENTERS_ORDER]

    centers_summary = []
    center_embeds = []

    for cd in ordered_centers:
        units = by_center.get(cd, [])
        img_file = f"unidades_{cd}.png"
        render_center_image(cd, units, fecha_op, os.path.join(OUT_DIR, img_file))

        n_u = len(units)
        n_cli = sum(u["clientes"] for u in units)
        kg = sum(u["kg"] for u in units)
        soles = sum(u["soles"] for u in units)

        centers_summary.append({
            "centro": cd,
            "img_file": img_file,
            "unidades": n_u,
            "clientes": n_cli,
            "kg": round(kg, 2),
            "soles": round(soles, 2),
        })

        center_embeds.append({
            "title": f"📍 Centro {cd}",
            "description": f"**{n_u} unidades** • **{n_cli:,} clientes** • **{kg:,.1f} kg** • **S/ {soles:,.0f}**",
            "color": CENTER_EMBED_COLORS.get(cd, 2627406),
            "image": {
                "url": f"{PAGES_BASE_URL}/reports/{img_file}?v={version_tag}"
            },
            "footer": {
                "text": f"RoadMap Lima • Fecha operativa: {fecha_op}"
            }
        })

    # 4ta imagen: Resumen Diario de Distribución (Región Lima)
    resumen_file = "resumen_diario.png"
    render_resumen_image(centers_summary, fecha_op, total_pedidos, os.path.join(OUT_DIR, resumen_file))

    tot_u = sum(c["unidades"] for c in centers_summary)
    tot_cli = sum(c["clientes"] for c in centers_summary)
    tot_kg = sum(c["kg"] for c in centers_summary)
    tot_soles = sum(c["soles"] for c in centers_summary)

    resumen_embed = {
        "title": "📊 Resumen Diario de Distribución – Región Lima",
        "url": f"{PAGES_BASE_URL}/dashboard.html",
        "description": (
            f"**{tot_kg / 1000:,.2f} T** • **S/ {tot_soles:,.0f}** • "
            f"**{tot_cli:,} clientes** ({total_pedidos:,} pedidos) • **{tot_u} viajes**"
        ),
        "color": CENTER_EMBED_COLORS["RESUMEN"],
        "image": {
            "url": f"{PAGES_BASE_URL}/reports/{resumen_file}?v={version_tag}"
        },
        "footer": {
            "text": f"RoadMap Lima • Fecha operativa: {fecha_op}"
        }
    }

    discord_payload = {
        "username": "RoadMap Bot",
        "content": (
            f"🚛 **Resumen Diario y Unidades Planificadas – Región Lima** (`{fecha_op}`)\n"
            f"Consolidado: **{tot_u} viajes** • **{tot_cli:,} clientes** • **{tot_kg / 1000:,.2f} T** • **S/ {tot_soles:,.0f}**\n"
            f"🔗 [Abrir Dashboard Operativo]({PAGES_BASE_URL}/dashboard.html)"
        ),
        "embeds": [resumen_embed] + center_embeds,
    }
    with open(os.path.join(OUT_DIR, "unidades_discord_payload.json"), "w", encoding="utf-8") as f:
        json.dump(discord_payload, f, ensure_ascii=False, indent=2)

    estado = {
        "fecha": fecha_op,
        "actualizado": now_lima.strftime("%d/%m/%Y %H:%M"),
        "version": version_tag,
        "total_unidades": tot_u,
        "centros": (
            [{"centro": "RESUMEN", "img_file": resumen_file, "unidades": tot_u}]
            + [{"centro": c["centro"], "img_file": c["img_file"], "unidades": c["unidades"]} for c in centers_summary]
        ),
    }
    with open(os.path.join(OUT_DIR, "unidades_estado.json"), "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)

    print(f"OK: 4 imágenes (Resumen + 3 CDs) y payload Discord listos ({fecha_op}, {tot_u} viajes).")


if __name__ == "__main__":
    main()
