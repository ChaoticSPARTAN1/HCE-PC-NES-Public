"""Prepare one source-only installer bundle with both reviewed code variants."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from . import media

ROOT = Path(__file__).resolve().parents[1]
TEXT_EXTENSIONS = {'.py', '.lua', '.s', '.inc', '.cfg', '.md', '.txt', '.cmd', '.sh', '.json', '.yml', '.yaml'}


def _git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()


def _inventory(root, exclude_included=False):
    sys.path.insert(0, str(ROOT / 'tools'))
    import repo_audit
    result = []
    names = set(filter(None, _git(root, 'ls-files', '--cached', '--others', '--exclude-standard', '-z').split('\0')))
    for name in sorted(names):
        # A checkout can already include the reviewed variant. Package the
        # separately pinned source once and regenerate its manifest below.
        if exclude_included and (name == 'setup-sources.json' or name.startswith('variants/terrain/')):
            continue
        if name in {'docs/art/halo-box-mockup.jpg', 'docs/controls/8-bit-controller.svg',
                    'docs/controls/8-bit-controller-light-gun.svg', 'tools/assets/analyze_music.py'} or name.startswith('tools/ghidra/'):
            continue
        relative = Path(name)
        path = root / relative
        media.require_no_links(path)
        if (relative.is_absolute() or '..' in relative.parts or not path.resolve().is_relative_to(root)
            or not path.is_file() or path.stat().st_size > 8 << 20
            or (path.suffix.lower() not in TEXT_EXTENSIONS and name not in ('.gitignore', '.gitattributes', '.github/CODEOWNERS'))):
            raise media.InstallError('Unsupported file in source package: ' + name)
        data = path.read_bytes()
        header = '\n'.join(data.decode('utf-8', 'replace').splitlines()[:12]).lower()
        if (list(repo_audit.findings(name, data)) or '.local.' in path.name
            or name in ('tools/assets/audio_music.py', 'tools/assets/analyze_music.py', 'src/ui/data06.s', 'src/ui/data07.s')
            or (path.suffix.lower() not in ('.md', '.txt')
                and 'generated' in header and 'retail-derived' in header)):
            raise media.InstallError('Source privacy/content check failed: ' + name)
        result.append(dict(path=name, sha256=hashlib.sha256(data).hexdigest()))
    if len(result) > 2048 or sum((root / row['path']).stat().st_size for row in result) > 64 << 20:
        raise media.InstallError('Source package exceeds its size bound')
    return result


def package(main, terrain, terrain_commit, output, ctx=None):
    """Make a new local package; no download, game asset or prebuilt ROM input."""
    ctx = ctx or media.Context()
    main, terrain = Path(main), Path(terrain)
    media.require_no_links(main)
    media.require_no_links(terrain)
    main, terrain = main.resolve(strict=True), terrain.resolve(strict=True)
    if _git(terrain, 'rev-parse', 'HEAD') != terrain_commit or _git(terrain, 'status', '--porcelain'):
        raise media.InstallError('Terrain source must match the clean reviewed commit')
    inventories = {'main': _inventory(main, exclude_included=True), 'terrain': _inventory(terrain)}
    if not (terrain / 'tools/prepare_terrain_game.py').is_file():
        raise media.InstallError('Terrain source is missing its native preparation entry')
    out = media.check_output(output, [main, terrain])
    out.mkdir(parents=True, exist_ok=True)
    marker = out / 'INCOMPLETE'
    marker.write_text('Source package incomplete; no finished ROMs.\n')
    bundle = out / 'H-CE-NES-Setup'
    bundle.mkdir()
    files = []
    for variant, source in [('main', main), ('terrain', terrain)]:
        prefix = Path() if variant == 'main' else Path('variants/terrain')
        for record in inventories[variant]:
            ctx.check()
            data = (source / record['path']).read_bytes()
            if hashlib.sha256(data).hexdigest() != record['sha256']:
                raise media.InstallError('Source changed during package creation')
            relative = prefix / record['path']
            dest = bundle / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open('xb') as stream:
                stream.write(data)
            files.append(dict(path=relative.as_posix(), sha256=record['sha256']))
    from .core import build_status
    test_builds_enabled=build_status()['ready'] and build_status()['source_audio_ready']
    manifest = dict(schema='halo-nes-source-package/1', title='H CE NES',
        main_commit=_git(main, 'rev-parse', 'HEAD'), main_has_local_changes=bool(_git(main, 'status', '--porcelain')),
        terrain=dict(directory='variants/terrain', commit=terrain_commit, files=inventories['terrain']),
        files=files, includes_game_assets=False, includes_roms=False,
        installer_build_qualification_complete=False,
        installer_test_builds_enabled=test_builds_enabled,release_level='test',
        physical_hardware_accepted=False,navigation_route_quality_accepted=False)
    manifest_file = bundle / 'setup-sources.json'
    manifest_file.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    archive = out / 'H-CE-NES-Setup-source.zip'
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as writer:
        for record in files:
            ctx.check()
            data = (bundle / record['path']).read_bytes()
            if hashlib.sha256(data).hexdigest() != record['sha256']:
                raise media.InstallError('Packaged source changed before archive creation')
            writer.writestr('H-CE-NES-Setup/' + record['path'], data)
        writer.write(manifest_file, 'H-CE-NES-Setup/setup-sources.json')
    with archive.open('rb') as stream:
        archive_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    receipt = dict(schema='halo-nes-source-package-receipt/1', archive=archive.name,
        sha256=archive_digest,
        source_files=len(files), main_files=len(inventories['main']), terrain_files=len(inventories['terrain']),
        terrain_commit=terrain_commit, includes_roms=False, includes_game_assets=False,
        installer_build_qualification_complete=False, published=False)
    (out / 'source-package-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    marker.unlink()
    return receipt


def main():
    parser = argparse.ArgumentParser(description='Create a local source-only two-ROM setup package')
    parser.add_argument('--terrain-source', required=True)
    parser.add_argument('--terrain-commit', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(package(ROOT, args.terrain_source, args.terrain_commit, args.out), indent=2))
        return 0
    except (media.InstallError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(media.redact(str(exc)))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
