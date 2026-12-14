"""Create and restore local ArtemisView backups."""

import argparse
import json
from pathlib import Path
from app.backup import create_backup, restore_backup


def main():
    parser = argparse.ArgumentParser(description="Sauvegarde locale ArtemisView")
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("create", help="Créer une archive dans un nouveau fichier")
    create.add_argument("archive", type=Path)
    restore = sub.add_parser("restore", help="Restaurer dans un nouveau dossier")
    restore.add_argument("archive", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.action == "create":
        result = create_backup(Path(__file__).resolve().parents[1], args.archive)
    else:
        result = restore_backup(args.archive, args.destination)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
