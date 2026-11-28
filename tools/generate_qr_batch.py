"""Generate private printable vouchers and a public-safe hash-only SQL seed.

Install tools/requirements.txt, then run with --output OUTSIDE the checkout.
QR tokens are bearer vouchers. Never publish the PNGs, PDF or manifest to Git.
"""
import argparse
import hashlib
import json
from pathlib import Path
import secrets
import zipfile
from urllib.parse import urlparse
import qrcode
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader


def generate(output, seed_path, base_url, count=30):
    checkout = Path(__file__).resolve().parents[1]
    output = Path(output).resolve()
    if output == checkout or checkout in output.parents:
        raise ValueError('Private QR output must be outside the public checkout')
    url = urlparse(base_url)
    if url.scheme != 'https' or not url.netloc or url.query or url.fragment:
        raise ValueError('Use the HTTPS game URL without query or fragment')
    if not 1 <= count <= 1000:
        raise ValueError('Count must be between 1 and 1000')
    seed_path = Path(seed_path)
    if seed_path.exists() or output.exists():
        raise ValueError('Refusing to overwrite an existing batch')
    output.mkdir(parents=True)
    (output / 'codes').mkdir()
    batch = 'qr-' + secrets.token_hex(8)
    entries = []
    rows = []
    for index in range(1, count + 1):
        token = secrets.token_hex(32)
        link = base_url.rstrip('/') + '/#redeem=' + token
        label = f'{index:02d}'
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
        qr.add_data(link)
        qr.make(fit=True)
        qr.make_image(fill_color='black', back_color='white').save(output / 'codes' / f'qr-{label}.png')
        entries.append({'label': label, 'url': link})
        digest = hashlib.sha256(token.encode()).hexdigest()
        rows.append(f"('{digest}', '{batch}', '{label}')")
    (output / 'manifest.json').write_text(json.dumps({'batch': batch, 'codes': entries}, indent=2))
    pdf = canvas.Canvas(str(output / 'qrandurid-30-qr.pdf'), pagesize=A4)
    width, height = A4
    for index, entry in enumerate(entries):
        slot = index % 6
        x = 30 + (slot % 2) * (width / 2)
        y = height - 45 - (slot // 2) * 260
        pdf.setFont('Helvetica-Bold', 14)
        pdf.drawString(x, y, 'QRandurid / ' + entry['label'])
        image = output / 'codes' / f"qr-{entry['label']}.png"
        pdf.drawImage(ImageReader(str(image)), x, y - 215, width=205, height=205)
        pdf.setFont('Helvetica', 10)
        pdf.drawString(x, y - 230, '5 juhuslikku kohta. Ainult uhe korra.')
        if slot == 5 or index == count - 1:
            pdf.showPage()
    pdf.save()
    seed_path.parent.mkdir(parents=True, exist_ok=True)
    seed_path.write_text('-- Hash-only voucher batch. Apply AFTER the community QR migration.\n'
                         '-- Re-running does not reactivate spent codes.\n'
                         'begin;\ninsert into public.qrandurid_qr_codes(token_hash, batch, label) values\n' +
                         ',\n'.join(rows) + '\non conflict (token_hash) do nothing;\ncommit;\n')
    archive = output.with_suffix('.zip')
    if archive.exists():
        raise ValueError('Archive already exists')
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED) as zipped:
        for path in sorted(output.rglob('*')):
            if path.is_file():
                zipped.write(path, path.relative_to(output))
    print(f'Generated {count} private QR images, printable PDF and manifest: {output}')
    print(f'Private ZIP: {archive}')
    print(f'Hash-only SQL: {seed_path}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--seed-sql', required=True)
    parser.add_argument('--base-url', default='https://qrandurid.github.io/qrandurid/')
    parser.add_argument('--count', type=int, default=30)
    args = parser.parse_args()
    generate(args.output, args.seed_sql, args.base_url, args.count)
