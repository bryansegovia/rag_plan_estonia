"""Prepare only public files for Cloudflare Pages (no API or secrets)."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
target = ROOT / 'dist'
target.mkdir(exist_ok=True)
for name in ('index.html', 'styles.css', 'app.js', 'config.js'):
    shutil.copy2(ROOT / 'libertad-estonia' / name, target / name)
shutil.copytree(ROOT / 'libertad-estonia/assets', target / 'assets', dirs_exist_ok=True)
(target / 'documents').mkdir(exist_ok=True)
shutil.copy2(ROOT / 'documents/PlanEstonia.pdf', target / 'documents/PlanEstonia.pdf')
print('Frontend estático preparado en dist/; /api requiere el backend.')
