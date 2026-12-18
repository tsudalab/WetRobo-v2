"""Package offline runners and only the archived evidence referenced by cases.

Created 2026-10-10. Verifies file existence and workspace containment; no robot
access or credential files. Generated model outputs are not part of this bundle.
"""
import json
from pathlib import Path
import tarfile


def main():
    directory = Path(__file__).resolve().parent
    root = directory.parents[1]
    manifest = json.loads((directory / 'cases.json').read_text())
    paths = {directory / 'cases.json'}
    for pattern in ('*.py', '*.sh', '*requirements*.txt'):
        paths.update(directory.glob(pattern))

    def walk(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == 'path' and isinstance(child, str):
                    paths.add(root / child)
                elif key == 'records' and isinstance(child, list):
                    paths.update(root / item for item in child)
                else:
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(manifest)
    for path in paths:
        path.resolve().relative_to(root)
        if not path.is_file():
            raise FileNotFoundError(path)
    destination = directory / 'offline-inputs.tar.gz'
    with tarfile.open(destination, 'w:gz') as archive:
        for path in sorted(paths):
            archive.add(path, arcname=str(path.relative_to(root)), recursive=False)
    print(json.dumps({'archive': str(destination), 'files': len(paths),
                      'bytes': destination.stat().st_size}))


if __name__ == '__main__':
    main()
