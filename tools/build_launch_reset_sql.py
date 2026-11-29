"""Build the complete, manually run launch reset; never part of normal activation."""
import argparse
from pathlib import Path

from build_activation_sql import ROOT, SOURCES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    sources = [*SOURCES, 'supabase/admin/reset-launch-20261129.sql']
    header = (
        '-- QRANDURID: KOPEERI JA KAIVITA TERVE FAIL SUPABASE SQL EDITORIS\n'
        '-- Uuendab manguserveri ja lahtestab koigi mangijate edenemise uhe korra.\n'
        '-- Kontod, sisselogimine ja kasutatud QR-koodid jaavad alles.\n'
        '-- Enne lahtestamist salvestatakse privaatne varukoopia.\n'
        '-- Sama faili korduv kaivitamine ei nulli uut edenemist.\n\n'
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(header + '\n\n'.join((ROOT / source).read_text() for source in sources))
    print(f'Built {args.output}')


if __name__ == '__main__':
    main()
