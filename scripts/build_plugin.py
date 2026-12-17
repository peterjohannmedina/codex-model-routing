"""Produce a self-contained marketplace and portable plugin with an explicit file allowlist."""
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def build(dest):
    source = ROOT / 'plugin'
    manifest = json.loads((source / 'plugin.json').read_text())
    name = manifest['name']
    base = dest / 'plugins' / name
    base.mkdir(parents=True, exist_ok=False)
    files = {f: source / f for f in ('plugin.json', 'mcp.json', 'uv.lock', 'pyproject.toml')}
    for module in ('mcp','runtime','decision','catalog','state','platform','installation','benchmark','outcomes'):
        path = f'scripts/routing_{module}.py'
        files[path] = ROOT / path
    for path in ('SKILL.md', 'assets/routing-packet.example.json', 'references/hybrid-routing.md'):
        files[f'skills/{name}/{path}'] = ROOT / path
    with zipfile.ZipFile(dest / (name + '.zip'), 'w', zipfile.ZIP_DEFLATED) as archive:
        for relative, original in files.items():
            target = base / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, target)
            archive.write(target, relative)
    market = dest / '.agents/plugins/marketplace.json'
    market.parent.mkdir(parents=True, exist_ok=True)
    market.write_text(json.dumps({'name':'hybrid-local', 'interface':{'displayName':'Hybrid Local'},
        'plugins':[{'name':name, 'source':{'source':'local','path':'./plugins/'+name},
                    'policy':{'installation':'AVAILABLE','authentication':'ON_INSTALL'},
                    'category':'Developer Tools'}]}, indent=2))
    return base


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    print(build(parser.parse_args().output))
