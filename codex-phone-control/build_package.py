"""Build a public installer ZIP from an allowlisted, secret-free source tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import zipfile

from phone_control import is_distributable


def public_files(root):
    root = Path(root).resolve()
    result = []
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root)
        if any(part.startswith('.') for part in relative.parts) or not is_distributable(str(relative)):
            continue
        if path.is_symlink():
            raise ValueError('Symlinks are not permitted in the distribution.')
        if path.is_file():
            path.resolve().relative_to(root)
            result.append(path)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--forbid-text', action='append', default=[])
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    output = Path(args.output).resolve()
    if output.exists():
        raise ValueError('Output already exists. Choose a new versioned filename.')
    files = [p for p in public_files(root) if p.name != 'SHA256SUMS.json']
    forbidden = [Path.home().name, *args.forbid_text]
    text_suffixes = {'.py', '.ps1', '.cmd', '.md', '.yaml', '.yml', '.json', '.txt'}
    for path in files:
        if path.suffix.lower() in text_suffixes:
            text = path.read_text(encoding='utf-8')
            if any(value and value in text for value in forbidden):
                raise ValueError(f'Personal identifier found in {path.relative_to(root)}')
        if path.suffix == '.whl':
            with zipfile.ZipFile(path) as wheel:
                for name in wheel.namelist():
                    if name.endswith(('.py', '.md', '.json', 'METADATA')):
                        content = wheel.read(name).decode('utf-8', errors='replace')
                        if any(value and value in content for value in forbidden):
                            raise ValueError('Personal identifier found inside a wheel.')
    hashes = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    manifest = root / 'SHA256SUMS.json'
    manifest.write_text(json.dumps({'format': 1, 'files': hashes}, indent=2) + '\n', encoding='utf-8')
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'x', compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in [*files, manifest]:
            bundle.write(path, arcname='CodexPhoneControl/' + path.relative_to(root).as_posix())
    print(json.dumps({'zip': str(output), 'files': len(files) + 1, 'bytes': output.stat().st_size, 'sha256': hashlib.sha256(output.read_bytes()).hexdigest()}))


if __name__ == '__main__':
    main()
