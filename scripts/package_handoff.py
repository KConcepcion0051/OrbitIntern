"""Build the coworker test ZIP from an explicit source allowlist."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent.parent
FILES = (
    "Start-OrbitIntern.cmd", "TESTING.md", "README.md", ".env.example", ".gitignore",
    "pytest.ini", "requirements.txt", "requirements.runtime.txt", "requirements.lock.txt",
    "scripts/check_sources.py", "scripts/smoke_ui.py", "scripts/package_handoff.py",
)
SOURCE_TYPES = {
    "src": {".py", ".html", ".js", ".css", ".svg"},
    "manifests": {".json"},
    "tests": {".py"},
}


def main():
    archive = ROOT / "dist" / "OrbitIntern-Tester.zip"
    archive.parent.mkdir(exist_ok=True)
    files = [ROOT / name for name in FILES]
    for directory, extensions in SOURCE_TYPES.items():
        files.extend(path for path in (ROOT / directory).rglob("*")
                     if path.is_file() and path.suffix in extensions and not path.is_symlink())
    with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
        for path in sorted(files):
            bundle.write(path, Path("OrbitIntern") / path.relative_to(ROOT))
    print(archive)


if __name__ == "__main__":
    main()
