"""Package the reproducible offline runner and its referenced saved evidence.

Created 2026-10-10. Checks file existence and workspace containment; does not
access the robot, credentials, or unreferenced experiment files.
"""
import json
from pathlib import Path
import tarfile


def main():
    directory = Path(__file__).resolve().parent
    root = directory.parents[1]
    manifest = json.loads((directory / 'cases.json').read_text())
    paths = {directory / name for name in (
        'infer_saved.py', 'requirements.txt', 'cases.json', 'cluster_run.sh',
        'validate_cases.py', 'prepare_upload.py')}
    for case in manifest['cases']:
        paths.update(root / item['path'] for item in case['input']['images'])
        paths.update(root / item for item in case['evaluator_only']['records'])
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
