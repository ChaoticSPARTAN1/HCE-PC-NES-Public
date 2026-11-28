"""NES source validation and staging. No network, bundled game data or ROM download."""
import json
import hashlib
from pathlib import Path
import tempfile

from . import media

ROOT = Path(__file__).resolve().parents[1]


def bundled_terrain_source():
    """Resolve the source-only variant included in a reviewed setup package."""
    manifest = ROOT / 'setup-sources.json'
    if not manifest.exists():
        return None
    media.require_no_links(manifest)
    if manifest.stat().st_size > 1 << 20:
        raise media.InstallError('Source package manifest exceeds its size bound')
    data = json.loads(manifest.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise media.InstallError('Invalid source package manifest')
    terrain = data.get('terrain', {})
    if not isinstance(terrain, dict):
        raise media.InstallError('Invalid included terrain source record')
    if data.get('schema') != 'halo-nes-source-package/1' or terrain.get('directory') != 'variants/terrain':
        raise media.InstallError('Unsupported included terrain source manifest')
    root = ROOT / 'variants/terrain'
    inventory = terrain.get('files', [])
    if not isinstance(inventory, list) or not 1 <= len(inventory) <= 2048:
        raise media.InstallError('Incomplete included terrain source inventory')
    expected_names, actual_names = set(), set()
    total = 0
    for record in inventory:
        if not isinstance(record, dict) or not isinstance(record.get('path'), str) or not isinstance(record.get('sha256'), str):
            raise media.InstallError('Invalid included terrain inventory entry')
        relative = Path(record['path'])
        path = root / relative
        if relative.is_absolute() or '..' in relative.parts or not path.resolve().is_relative_to(root.resolve()):
            raise media.InstallError('Included terrain source path escaped its folder')
        media.require_no_links(path)
        if not path.is_file() or path.stat().st_size > 8 << 20:
            raise media.InstallError('Included terrain source file is missing or oversized')
        total += path.stat().st_size
        if total > 64 << 20 or relative.as_posix() in expected_names:
            raise media.InstallError('Duplicate or oversized included terrain inventory')
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != record['sha256']:
                raise media.InstallError('Included terrain source differs from its package receipt')
        expected_names.add(relative.as_posix())
    from . import recipe
    # Snapshot copies only executable source types; reject extra source files.
    for folder in recipe.SOURCE_DIRS:
        for path in (root / folder).rglob('*'):
            if path.is_file() and path.suffix.lower() in recipe.SOURCE_EXT:
                actual_names.add(path.relative_to(root).as_posix())
    if not actual_names.issubset(expected_names) or not (root / 'tools/prepare_terrain_game.py').is_file():
        raise media.InstallError('Unrecorded or incomplete included terrain source')
    return root


def inspect(xbox, pc, attest=False, ctx=None, workdir=None):
    if not attest:
        raise media.InstallError('Confirm that you own the supplied copies and may use these backups.')
    ctx = ctx or media.Context()
    _, xs, _ = media.collect_xbox(xbox, ctx)
    _, ps, info = media.collect_pc(pc, ctx, workdir)
    xr, errors = media.validate_maps(xs, 'xbox', (*media.XBOX_MAPS, 'ui'), ctx)
    pr, pe = media.validate_maps(ps, 'pc', (*media.ALL_MAPS, 'ui'), ctx)
    errors += pe
    for name, kind in [('bitmaps', 1), ('sounds', 2)]:
        if name not in ps:
            errors.append(f'pc: {name}.map missing')
        else:
            try:
                pr[name] = media.validate_bitmap_resources(ps[name], ctx, resource_kind=kind)
            except media.InstallError as exc:
                errors.append(f'pc: {name}.map invalid: {exc}')
    if errors:
        raise media.InstallError('\n'.join(errors))
    # Receipts contain logical identities and hashes, never source paths or serials.
    for records in (xr, pr):
        for record in records.values():
            record.pop('where', None)
    report = dict(schema='halo-nes-setup/1', state='validated', ownership_attested=True,
                  ownership_verified=False, sources={'xbox': xr, 'pc': pr},
                  rom_built=False, distribution_permission_verified=False,
                  build_status=build_status())
    return report, xs, ps


def build_status():
    # Native developer checkouts use the combined package-root installer.
    native_only=(ROOT/'tools/prepare_terrain_game.py').is_file()
    return dict(schema='halo-nes-setup-status/3',ready=not native_only,source_audio_ready=True,
        release_level='test',source_revision='2026-11-feedback',
        developer_playback_available=['original-source menu stream','explicit earlier-NES menu playback'],
        implemented=['bounded retail PC conversion and standard Windows cabinets',
        'fresh source UI, effect and announcer PCM extraction',
        'complete source menu waveform playback and source-backed effect packing',
        'all 19 map/navigation data checks and ROM hash/mapper validation',
        'main/native test recipes, three weapon modes and optional Zapper'],
        blockers=['Use the combined package-root installer to create test ROMs.'] if native_only else [],
        limitations=['Bot route quality is reported separately and remains under development.',
        'Native terrain covers Blood Gulch; the other 18 maps use Classic rendering.',
        'Map ambience and further source/map fidelity remain unfinished.',
        'Human listening and physical hardware acceptance remain pending.'])


def stage(xbox, pc, output, attest=False, ctx=None):
    if not attest:
        raise media.InstallError('Ownership attestation is required before staging.')
    ctx = ctx or media.Context()
    out = media.check_output(output, [xbox, pc, ROOT])
    out.mkdir(parents=True, exist_ok=True)
    marker = out / 'INCOMPLETE'
    marker.write_text('Source staging is incomplete. No finished ROM.\n', encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='halo-nes-media-') as work:
        report, xs, ps = inspect(xbox, pc, True, ctx, Path(work))
        for platform, sources in [('xbox', xs), ('pc', ps)]:
            dest = out / 'sources' / platform / 'maps'
            dest.mkdir(parents=True)
            for name, record in report['sources'][platform].items():
                ctx.check()
                src = sources[name]
                target = dest / (name + '.map')
                # Exactly one bounded extent is copied; no image-controlled paths.
                with src.open() as reader, target.open('xb') as writer:
                    left = src.size()
                    while left:
                        ctx.check()
                        block = reader.read(min(left, 1 << 20))
                        if not block:
                            raise media.InstallError('Source changed or was truncated while staging.')
                        writer.write(block)
                        left -= len(block)
                if media.sha256_file(target, ctx) != record['sha256']:
                    raise media.InstallError('Source changed between validation and staging.')
                ctx.emit('status', message=f'Staged {platform} {name}.map')
        report['state'] = 'staged'
        (out / 'source-receipt.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    marker.unlink()
    return report


def build(xbox, pc, output, attest=False, ctx=None, *, tools=None, definitions=None,
          cc65=None, terrain_source=None, variant='both', terrain_map='bloodgulch'):
    """Create source-bound ROMs in a new local folder, preserving all inputs."""
    if not attest:
        raise media.InstallError('Ownership attestation is required before building.')
    status=build_status()
    if not status['ready'] or not status['source_audio_ready']:
        raise media.InstallError('ROM generation is not qualified: '+' '.join(status['blockers']))
    if variant not in ('main','terrain','both') or terrain_map != 'bloodgulch':
        raise media.InstallError('Unsupported build selection.')
    prepared = ROOT / 'tools-local/developer-tools'
    if prepared.is_dir():
        tools = tools or prepared / 'converters'
        definitions = definitions or prepared / 'invader/src/tag/hek/definition'
        cc65 = cc65 or prepared / 'cc65/bin'
    if not tools or not definitions:
        raise media.InstallError('Select the reviewed converter tools and tag definitions.')
    if variant in ('terrain','both') and not terrain_source:
        terrain_source = bundled_terrain_source()
        if not terrain_source:
            raise media.InstallError('Select the reviewed terrain source project for the native build.')
    from . import recipe
    import sys
    sys.path.insert(0,str(ROOT/'tools/assets'))
    import pc_normalize
    ctx=ctx or media.Context();ctx.check()
    for path in (tools,definitions,cc65 or ROOT/'tools-local/cc65-src/bin',terrain_source):
        if path:media.require_no_links(path)
    pc_normalize.verify_toolchain(Path(tools),Path(definitions),ROOT/'config/pc-normalizer.lock.json')
    out=media.check_output(output,[xbox,pc,ROOT,tools,definitions,terrain_source])
    out.mkdir(parents=True,exist_ok=True)
    marker=out/'INCOMPLETE';marker.write_text('Build incomplete. No qualified finished products.\n',encoding='utf-8')
    stage(xbox,pc,out/'inputs',True,ctx)
    report=recipe.build_pair(out/'inputs',out,Path(tools),Path(definitions),
        Path(cc65 or ROOT/'tools-local/cc65-src/bin'),Path(terrain_source) if terrain_source else None,
        variant,terrain_map,ctx)
    (out/'build-receipt.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    ctx.check();marker.unlink()
    return report
