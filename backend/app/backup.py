"""Portable backups of local ArtemisView data and scripts."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path, PurePosixPath

CHUNK_SIZE = 1024 * 1024
MAX_UNCOMPRESSED = 16 * 1024**3
MAX_FILES = 500_000


def _copy_and_hash(source, target):
    digest = hashlib.sha256()
    while True:
        chunk = source.read(CHUNK_SIZE)
        if not chunk:
            break
        digest.update(chunk)
        target.write(chunk)
    return digest.hexdigest()


def create_backup(root: Path, destination: Path) -> dict:
    root = root.resolve()
    destination = destination.resolve()
    database = root / "data" / "tradingview.db"
    if not database.is_file():
        raise ValueError("Base de données introuvable")
    if destination.exists():
        raise FileExistsError("L'archive de destination existe déjà")
    if destination.is_relative_to(root / "data") or destination.is_relative_to(root / "scripts"):
        raise ValueError("L'archive doit être créée en dehors des dossiers data et scripts")
    if not destination.parent.is_dir():
        raise ValueError("Le dossier de destination n'existe pas")
    files = []
    for dirname in ("data", "scripts"):
        folder = root / dirname
        if folder.is_symlink():
            raise ValueError(f"Dossier symbolique non pris en charge : {dirname}")
        if not folder.exists():
            continue
        for path in folder.rglob("*"):
            if path.is_symlink():
                raise ValueError(f"Lien symbolique non pris en charge : {path.relative_to(root)}")
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path == database or path.name in ("tradingview.db-wal", "tradingview.db-shm"):
                continue
            files.append(path)
    manifest = {"format": 1, "files": {}}
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".artemis-backup-") as temp:
        db_copy = Path(temp) / "tradingview.db"
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as source, closing(sqlite3.connect(db_copy)) as target:
            source.backup(target)
            if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("La sauvegarde SQLite a échoué au contrôle d'intégrité")
        with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            try:
                for path, name in [(db_copy, "data/tradingview.db")] + [(p, p.relative_to(root).as_posix()) for p in sorted(files)]:
                    with path.open("rb") as source, archive.open(name, "w", force_zip64=True) as target:
                        manifest["files"][name] = _copy_and_hash(source, target)
                archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True, indent=2))
            except Exception:
                archive.close()
                destination.unlink(missing_ok=True)
                raise
    return {"archive": str(destination), "files": len(manifest["files"])}


def restore_backup(archive_path: Path, destination: Path) -> dict:
    archive_path = archive_path.resolve()
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError("Le dossier de destination existe déjà")
    if not destination.parent.is_dir():
        raise ValueError("Le dossier parent de destination n'existe pas")
    with zipfile.ZipFile(archive_path) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if (len(entries) > MAX_FILES or sum(e.file_size for e in entries) > MAX_UNCOMPRESSED
                or len(names) != len(set(names))):
            raise ValueError("Archive trop volumineuse ou noms dupliqués")
        try:
            if archive.getinfo("manifest.json").file_size > 64 * 1024 * 1024:
                raise ValueError("Manifeste trop volumineux")
            manifest = json.loads(archive.read("manifest.json"))
        except (KeyError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("Manifeste absent ou invalide") from exc
        files = manifest.get("files") if isinstance(manifest, dict) else None
        if not isinstance(manifest, dict) or manifest.get("format") != 1 or not isinstance(files, dict) or set(files) != set(names) - {"manifest.json"}:
            raise ValueError("Contenu de l'archive différent du manifeste")
        if "data/tradingview.db" not in files:
            raise ValueError("Base de données absente de l'archive")
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".artemis-restore-") as temporary:
            staging = Path(temporary) / "restored"
            staging.mkdir()
            seen = set()
            for name, digest in files.items():
                path = PurePosixPath(name)
                if (name != path.as_posix() or path.is_absolute() or any(part in ("", ".", "..") or ":" in part or "\\" in part for part in path.parts)
                        or not path.parts or path.parts[0] not in ("data", "scripts")):
                    raise ValueError("Chemin dangereux dans l'archive")
                folded = name.casefold()
                if folded in seen:
                    raise ValueError("Chemins en conflit dans l'archive")
                seen.add(folded)
                output = staging.joinpath(*path.parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as source, output.open("xb") as target:
                    actual = _copy_and_hash(source, target)
                if actual != digest:
                    raise ValueError(f"Empreinte invalide : {name}")
            with closing(sqlite3.connect((staging / "data" / "tradingview.db").resolve().as_uri() + "?mode=ro", uri=True)) as db:
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Base restaurée invalide")
            os.rename(staging, destination)
    return {"directory": str(destination), "files": len(files)}
