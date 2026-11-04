"""Copy the Git allowlist into a new folder, without history or private state."""
import argparse
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--output', default='tmp/github-runtime')
args = parser.parse_args()
target = ROOT / args.output
target.mkdir(parents=True, exist_ok=False)
files = set()
for line in (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines():
    if line.startswith('!/'):
        name = line[2:]
        if (ROOT / name).is_file() and (name == 'README.md' or not name.lower().endswith('.md')):
            files.add(name)
for name in sorted(files):
    destination = target / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / name, destination)
print(f'Exportados {len(files)} archivos a {target}. Sin .git, secretos, modelos ni historial de consultas.')
