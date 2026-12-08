#!/usr/bin/env python3
"""Build preciosnew.pdf (the distributor price list) from the prices in index.html.

The app's PRODUCT_ROWS list is the only source of prices, so the PDF and the
quote tool can never disagree. Run it again after any price or product change:

    python3 tools/price_list/build_price_list.py

Needs Pillow and Playwright (Chromium). Product photos come from
assets/products/ or the Cloudinary links in index.html; downloads are cached in
tools/price_list/.cache/ (not committed).
"""

from __future__ import annotations

import base64
import html
import io
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
INDEX_HTML = ROOT / "index.html"
OUTPUT_PDF = ROOT / "preciosnew.pdf"
CACHE_DIR = Path(__file__).resolve().parent / ".cache"

LOGO_URL = "https://res.cloudinary.com/dsulhqvza/image/upload/v1761550208/mvvnatural_pbzwrl.png"
WHATSAPP_DISPLAY = "631 298 2043"
QUOTE_SITE = "mvvcotiza.com"

# Products added since the previous list (April 2026). They go in a
# "Nuevos" section at the top of the price table.
NEW_PRODUCTS = ["FULL BURNER GLP-1", "BYPASS PURIFY NIGHT"]

MONTHS_ES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

ROW_RE = re.compile(
    r"\['((?:[^'\\]|\\.)+)',\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)(?:,\s*'([^']*)')?\s*\]"
)


def read_products() -> list[dict]:
    source = INDEX_HTML.read_text(encoding="utf-8")
    start = source.index("const PRODUCT_ROWS = [")
    end = source.index("];", start)
    block = source[start:end]
    products = []
    for match in ROW_RE.finditer(block):
        name, *prices, image = match.groups()
        products.append({
            "name": name.replace("\\'", "'"),
            "prices": [int(p) for p in prices],
            "image": image or None,
        })
    if not products:
        sys.exit("No products found in index.html")
    return products


def fetch_bytes(url: str) -> bytes:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / re.sub(r"[^A-Za-z0-9._-]", "_", url)[-150:]
    if cache_file.exists():
        return cache_file.read_bytes()
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (price-list-builder)",
        "Accept": "image/png,image/*;q=0.8",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read()
    cache_file.write_bytes(data)
    return data


def load_image(ref: str) -> Image.Image:
    if ref.startswith("http"):
        data = fetch_bytes(ref)
        return Image.open(io.BytesIO(data))
    return Image.open(ROOT / ref)


def to_data_uri(image: Image.Image, max_w: int, max_h: int, palette: bool = True) -> str:
    image = image.convert("RGBA")
    bbox = image.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    if bbox:
        image = image.crop(bbox)
    image.thumbnail((max_w, max_h), Image.LANCZOS)
    buffer = io.BytesIO()
    if palette:
        image.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(buffer, "PNG", optimize=True)
    else:
        image.save(buffer, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def money(value: int) -> str:
    return f"${value:,}"


LEAF_SVG = (
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 4C11 4 5 8.5 5 15.5c0 1.6.4 3 1.1 4.2'
    'C7.5 13.6 11.3 10 16 8c-4 2.6-7 6.3-8.3 11.4C9 20 10.4 20.3 12 20.3 18 20.3 20 13 20 4z"/></svg>'
)


def product_row(product: dict, thumbs: dict, is_new: bool, row_index: int) -> str:
    name = html.escape(product["name"])
    thumb = thumbs.get(product["name"])
    if thumb:
        image_cell = f'<img src="{thumb}" alt="">'
    else:
        image_cell = f'<span class="no-photo">{LEAF_SVG}</span>'
    badge = '<span class="badge-new">Nuevo</span>' if is_new else ""
    public, p10, p30, p50, p100 = product["prices"]
    zebra = " zebra" if row_index % 2 else ""
    return (
        f'<tr class="product{zebra}">'
        f'<td class="thumb">{image_cell}</td>'
        f'<td class="name">{name}{badge}</td>'
        f'<td class="price public">{money(public)}</td>'
        f'<td class="price">{money(p10)}</td>'
        f'<td class="price">{money(p30)}</td>'
        f'<td class="price">{money(p50)}</td>'
        f'<td class="price">{money(p100)}</td>'
        "</tr>"
    )


def build_html(products: list[dict], thumbs: dict, logo_uri: str, today: date) -> str:
    month_label = f"{MONTHS_ES[today.month - 1].capitalize()} {today.year}"
    by_name = {p["name"]: p for p in products}
    missing_new = [n for n in NEW_PRODUCTS if n not in by_name]
    if missing_new:
        sys.exit(f"NEW_PRODUCTS not found in index.html: {missing_new}")

    rows = ['<tr class="section"><td colspan="7"><span class="section-label new">Nuevos</span></td></tr>']
    for i, name in enumerate(NEW_PRODUCTS):
        rows.append(product_row(by_name[name], thumbs, True, i))
    rows.append('<tr class="section"><td colspan="7"><span class="section-label">Catálogo completo</span></td></tr>')
    catalog = [p for p in products if p["name"] not in NEW_PRODUCTS]
    for i, product in enumerate(catalog):
        rows.append(product_row(product, thumbs, False, i))

    rules = [
        "No vender a menor costo que el establecido.",
        "Realizar mínimo 2 pedidos al mes.",
        "Fomentar una sana competencia.",
        "Si se le envían clientes, solo vender línea MVV Natural; de lo contrario, se negará la venta.",
        "Enviar credencial IFE / INE.",
        "Publicar en redes sociales y estados de WhatsApp mínimo 2 veces por semana.",
        "Una vez entregado el pedido a paquetería, nos deslindamos de responsabilidad; cualquier situación se trata directamente con la paquetería.",
        "Se recomienda comprar seguro de envío (pueden cotizar sin compromiso).",
        "Se puede pedir producto variado para alcanzar precios de mayoreo.",
        "Dejar su red social donde anuncian sus productos.",
    ]
    notes = [
        "El envío se cotiza según las piezas requeridas y el código postal.",
        "Después de cotizar y confirmar el pago, tu pedido se envía dentro de las 24 horas.",
        "Puedes ser mayorista o distribuidor con pedidos de 30 piezas en adelante.",
        "La venta de suplementos es responsabilidad de quien los recomienda y los usa.",
        "Precios sujetos a cambios sin previo aviso.",
        "Mayoristas: se pide de manera atenta que respeten el costo mínimo.",
    ]
    rules_html = "".join(
        f'<li><span class="rule-num">{i}</span><span>{html.escape(text)}</span></li>'
        for i, text in enumerate(rules, start=1)
    )
    notes_html = "".join(
        f'<li><span class="note-leaf">{LEAF_SVG}</span><span>{html.escape(text)}</span></li>' for text in notes
    )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Lista de precios MVV Natural · {month_label}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600;9..144,700&family=Outfit:wght@400;500;600;700&display=block" rel="stylesheet">
<style>
  :root {{
    --espresso: #2B2113;
    --espresso-2: #3E2F17;
    --gold: #B8860B;
    --dark-gold: #8F5F12;
    --light-gold: #D4AF37;
    --cream: #FBF5E6;
    --cream-2: #F4E9CF;
    --line: #EADDBB;
    --text: #3A2D14;
    --muted: #7A6431;
    --leaf: #4E7A2A;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  body {{ font-family: 'Outfit', 'Helvetica Neue', Arial, sans-serif; color: var(--text); font-size: 9pt; }}

  /* ---------- Portada / encabezado ---------- */
  .hero {{
    background: linear-gradient(135deg, var(--espresso) 0%, var(--espresso-2) 100%);
    border-radius: 14px;
    padding: 18px 22px 16px;
    color: #F6E7BE;
    display: flex;
    align-items: center;
    gap: 20px;
    position: relative;
    overflow: hidden;
  }}
  .hero::after {{
    content: "";
    position: absolute;
    right: -60px; top: -70px;
    width: 240px; height: 240px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(212,175,55,0.28), rgba(212,175,55,0) 70%);
  }}
  .hero-logo {{ width: 190px; flex: 0 0 auto; }}
  .hero-text {{ flex: 1; position: relative; z-index: 1; }}
  .hero h1 {{
    font-family: 'Fraunces', Georgia, serif;
    font-weight: 600;
    font-size: 27pt;
    line-height: 1;
    color: #F3D98B;
    letter-spacing: 0.01em;
  }}
  .hero .subtitle {{ margin-top: 6px; font-size: 10pt; color: #E9D7A6; }}
  .hero .subtitle strong {{ color: #FFF2CC; font-weight: 600; }}
  .hero-meta {{ position: relative; z-index: 1; text-align: right; flex: 0 0 auto; }}
  .pill {{
    display: inline-block;
    border: 1px solid rgba(243,217,139,0.55);
    color: #F3D98B;
    border-radius: 999px;
    padding: 4px 11px;
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }}
  .hero-meta .pill + .pill {{ margin-top: 6px; }}
  .pill.leaf {{ color: #CFE6B2; border-color: rgba(207,230,178,0.5); }}

  .how {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 8px;
    margin: 10px 0 12px;
  }}
  .how div {{
    background: var(--cream);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 8px 10px;
    font-size: 8.3pt;
    line-height: 1.35;
    color: var(--muted);
  }}
  .how strong {{ display: block; color: var(--text); font-size: 8.8pt; margin-bottom: 1px; }}

  /* ---------- Tabla de precios ---------- */
  table {{ width: 100%; border-collapse: separate; border-spacing: 0; }}
  thead {{ display: table-header-group; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  thead th {{
    background: var(--espresso);
    color: #F3D98B;
    font-weight: 600;
    font-size: 7.6pt;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    padding: 5px 8px;
    text-align: right;
    white-space: nowrap;
  }}
  thead tr.group th {{ padding-top: 7px; padding-bottom: 2px; font-size: 7pt; color: #CDB57A; }}
  thead tr.group th.mayoreo {{ text-align: center; border-bottom: 1px solid rgba(243,217,139,0.35); }}
  thead tr.group th:first-child {{ border-top-left-radius: 9px; }}
  thead tr.group th:last-child {{ border-top-right-radius: 9px; }}
  thead tr.cols th {{ padding-top: 3px; padding-bottom: 7px; }}
  thead th.left {{ text-align: left; }}
  thead th.public-col {{ color: #FFE7A3; }}

  td {{ padding: 2px 8px; border-bottom: 1px solid var(--line); vertical-align: middle; height: 29px; }}
  tr.zebra td {{ background: #FCF8EE; }}
  td.thumb {{ width: 40px; padding: 2px 4px 2px 8px; text-align: center; }}
  td.thumb img {{ height: 25px; max-width: 34px; object-fit: contain; display: block; margin: 0 auto; }}
  .no-photo {{
    display: inline-flex; align-items: center; justify-content: center;
    width: 22px; height: 22px; border-radius: 50%;
    background: var(--cream-2); border: 1px dashed #D9C58F;
  }}
  .no-photo svg {{ width: 12px; height: 12px; fill: var(--leaf); opacity: 0.75; }}
  td.name {{ font-weight: 600; font-size: 9pt; letter-spacing: 0.01em; color: var(--text); }}
  td.price {{
    text-align: right; white-space: nowrap; width: 66px;
    font-variant-numeric: tabular-nums; font-size: 9.2pt; color: #4A3A1A;
  }}
  td.price.public {{
    width: 74px; font-weight: 700; color: var(--dark-gold);
    background: rgba(212,175,55,0.10) !important;
  }}
  .badge-new {{
    display: inline-block; margin-left: 7px; padding: 1px 6px 1.5px;
    border-radius: 999px; background: var(--leaf); color: #fff;
    font-size: 6.6pt; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase;
    vertical-align: 1px;
  }}
  tr.section td {{ height: auto; padding: 11px 8px 4px; border-bottom: 1.5px solid var(--gold); background: none !important; }}
  .section-label {{
    font-family: 'Fraunces', Georgia, serif; font-weight: 600; font-size: 11pt; color: var(--dark-gold);
  }}
  .section-label.new {{ color: var(--leaf); }}

  /* ---------- Reglas ---------- */
  .rules-page {{ break-before: page; page-break-before: always; }}
  .rules-head {{
    display: flex; align-items: center; gap: 20px; margin-bottom: 16px;
    background: linear-gradient(135deg, var(--espresso) 0%, var(--espresso-2) 100%);
    border-radius: 14px; padding: 16px 22px;
  }}
  .rules-head img {{ width: 170px; }}
  .rules-head h2 {{ font-family: 'Fraunces', Georgia, serif; font-size: 22pt; font-weight: 600; color: #F3D98B; line-height: 1.1; }}
  .welcome {{
    background: var(--cream); border: 1px solid var(--line); border-left: 4px solid var(--gold);
    border-radius: 12px; padding: 13px 18px; font-size: 10.8pt; line-height: 1.5; color: var(--text);
  }}
  .welcome p + p {{ margin-top: 6px; }}
  h3 {{ font-family: 'Fraunces', Georgia, serif; font-weight: 600; font-size: 14pt; color: var(--dark-gold); margin: 14px 0 8px; }}
  ol.rules {{ list-style: none; display: grid; grid-template-columns: 1fr 1fr; gap: 7px 12px; }}
  ol.rules li {{
    display: flex; gap: 9px; align-items: flex-start;
    border: 1px solid var(--line); border-radius: 10px; padding: 8px 11px; background: #fff;
    font-size: 10pt; line-height: 1.4; break-inside: avoid;
  }}
  .rule-num {{
    flex: 0 0 22px; height: 22px; border-radius: 50%;
    background: linear-gradient(135deg, var(--dark-gold), var(--light-gold));
    color: #fff; font-weight: 700; font-size: 8.5pt;
    display: inline-flex; align-items: center; justify-content: center; margin-top: 1px;
  }}
  .notes {{
    margin-top: 14px; background: linear-gradient(135deg, #2F4A1C, #3F6326); color: #F1F7E8;
    border-radius: 12px; padding: 13px 18px;
  }}
  .notes h3 {{ color: #E4F2D2; margin: 0 0 8px; }}
  .notes ul {{ list-style: none; display: grid; gap: 6px; }}
  .notes li {{ display: flex; gap: 9px; align-items: flex-start; font-size: 10.4pt; line-height: 1.42; }}
  .note-leaf svg {{ width: 13px; height: 13px; fill: #B8DC8E; margin-top: 2px; }}
  .signoff {{ margin-top: 14px; text-align: center; color: var(--muted); font-size: 10.5pt; line-height: 1.6; }}
  .signoff strong {{ font-family: 'Fraunces', Georgia, serif; font-size: 12pt; color: var(--dark-gold); font-weight: 600; }}
  .contact {{
    margin-top: 12px; display: flex; justify-content: center; gap: 10px; flex-wrap: wrap;
  }}
  .contact span {{
    border: 1px solid var(--line); background: var(--cream); border-radius: 999px;
    padding: 5px 12px; font-size: 9pt; font-weight: 600; color: var(--text);
  }}
</style>
</head>
<body>
  <section class="hero">
    <img class="hero-logo" src="{logo_uri}" alt="MVV Natural">
    <div class="hero-text">
      <h1>Lista de Precios</h1>
      <div class="subtitle">Distribuidores y mayoristas · by <strong>Rita Valencia</strong> · Sucursal Nogales, Sonora</div>
    </div>
    <div class="hero-meta">
      <div class="pill">Vigente · {month_label}</div><br>
      <div class="pill leaf">100% Herbolario</div>
    </div>
  </section>

  <div class="how">
    <div><strong>El precio va por total de piezas</strong>Se suman todas las piezas del pedido para elegir la columna de precio.</div>
    <div><strong>Puedes combinar productos</strong>Los productos variados cuentan para llegar al precio de mayoreo.</div>
    <div><strong>Cotiza en línea</strong>{QUOTE_SITE} · Envía tu pedido a Rita por WhatsApp: {WHATSAPP_DISPLAY}</div>
  </div>

  <table>
    <thead>
      <tr class="group">
        <th class="left" colspan="2">Precio por pieza · pesos mexicanos (MXN)</th>
        <th class="public-col">Público</th>
        <th class="mayoreo" colspan="4">Mayoreo</th>
      </tr>
      <tr class="cols">
        <th></th>
        <th class="left">Producto</th>
        <th class="public-col">1 – 9 pzas</th>
        <th>10 – 29</th>
        <th>30 – 49</th>
        <th>50 – 99</th>
        <th>100 +</th>
      </tr>
    </thead>
    <tbody>
      {''.join(rows)}
    </tbody>
  </table>

  <section class="rules-page">
    <div class="rules-head">
      <img src="{logo_uri}" alt="MVV Natural" style="filter: none;">
      <h2>Bienvenidos a la familia<br>MVV Natural</h2>
    </div>
    <div class="welcome">
      <p>Estoy muy contenta de poder atenderles y de que formen parte de este hermoso proyecto.</p>
      <p>Bienvenidos a la familia MVV Natural, donde seguimos creciendo juntos con compromiso, respeto y visión.</p>
      <p>Para mantener un equipo ordenado y exitoso, les comparto nuestras reglas para distribuidores.</p>
    </div>

    <h3>Reglas MVV Natural</h3>
    <ol class="rules">{rules_html}</ol>

    <div class="notes">
      <h3>Importante</h3>
      <ul>{notes_html}</ul>
    </div>

    <div class="signoff">
      Gracias por su confianza. Seguimos creciendo juntos.<br>
      <strong>MVVNATURAL.MX · Sucursal Nogales, Sonora · by Rita</strong>
      <div class="contact">
        <span>WhatsApp {WHATSAPP_DISPLAY}</span>
        <span>Cotiza en {QUOTE_SITE}</span>
      </div>
    </div>
  </section>
</body>
</html>
"""


FOOTER_TEMPLATE = """
<div style="width:100%; padding:0 0.45in; font-family:Helvetica, Arial, sans-serif; font-size:7.5pt;
            color:#8F6A1E; display:flex; justify-content:space-between; align-items:center;">
  <span>MVV Natural · Lista de precios · {month_label}</span>
  <span>WhatsApp {phone} · {site}</span>
  <span>Página <span class="pageNumber"></span> de <span class="totalPages"></span></span>
</div>
"""


def main() -> None:
    products = read_products()
    print(f"{len(products)} products read from index.html")

    thumbs: dict[str, str] = {}
    for product in products:
        if not product["image"]:
            continue
        try:
            thumbs[product["name"]] = to_data_uri(load_image(product["image"]), 102, 75)
        except Exception as error:  # a broken photo should not stop the list
            print(f"  ! photo failed for {product['name']}: {error}")
    print(f"{len(thumbs)} product photos ready, {len(products) - len(thumbs)} without photo")

    logo_uri = to_data_uri(Image.open(io.BytesIO(fetch_bytes(LOGO_URL))), 760, 260, palette=False)
    today = date.today()
    month_label = f"{MONTHS_ES[today.month - 1].capitalize()} {today.year}"
    page_html = build_html(products, thumbs, logo_uri, today)

    debug_html = CACHE_DIR / "price_list.html"
    debug_html.write_text(page_html, encoding="utf-8")

    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_content(page_html, wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        fonts_ok = page.evaluate(
            "() => document.fonts.check('600 12px Fraunces') && document.fonts.check('600 12px Outfit')"
        )
        if not fonts_ok:
            sys.exit("Web fonts did not load; check the internet connection and try again.")
        page.pdf(
            path=str(OUTPUT_PDF),
            format="Letter",
            print_background=True,
            margin={"top": "0.42in", "bottom": "0.62in", "left": "0.45in", "right": "0.45in"},
            display_header_footer=True,
            header_template="<span></span>",
            footer_template=FOOTER_TEMPLATE.format(
                month_label=month_label, phone=WHATSAPP_DISPLAY, site=QUOTE_SITE
            ),
        )
        browser.close()

    print(f"Wrote {OUTPUT_PDF.relative_to(ROOT)} ({OUTPUT_PDF.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
