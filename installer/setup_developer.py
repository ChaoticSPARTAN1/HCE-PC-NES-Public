"""Prepare the project's local Windows developer tools from pinned upstream files."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'tools-local'
ENV = CACHE / 'nes-python-env'
TOOLS = CACHE / 'developer-tools'
LOCK = json.loads((ROOT / 'config/developer-tools.lock.json').read_bytes())
CONVERTER = json.loads((ROOT / 'config/pc-normalizer.lock.json').read_bytes())
ASSEMBLER = json.loads((ROOT / 'config/asset-tools.lock.json').read_bytes())


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def checked_bytes(path, data, expected):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('Upstream checksum mismatch: ' + path.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def download(dest, spec):
    print('Downloading ' + dest.name, flush=True)
    with urllib.request.urlopen(spec['url'], timeout=90) as stream:
        data = stream.read(spec['size'] + 1)
    if len(data) != spec['size']:
        raise ValueError('Unexpected download size: ' + dest.name)
    checked_bytes(dest, data, spec['sha256'])


def converter_tools(target):
    archive = LOCK['converter_archive']
    for name, entry in archive['members'].items():
        # Read only the bytes of this reviewed executable from the upstream release.
        start = entry['offset']
        end = start + entry['compressed'] - 1
        request = urllib.request.Request(archive['url'] + '?tool=' + name, headers={
            'Range': f'bytes={start}-{end}', 'Accept-Encoding': 'identity'})
        with urllib.request.urlopen(request, timeout=90) as response:
            if response.status != 206 or response.headers.get('Content-Range') != f'bytes {start}-{end}/{archive["size"]}':
                raise ValueError('Upstream did not serve the pinned tool range: ' + name)
            packed = response.read(entry['compressed'] + 1)
        inflater = zlib.decompressobj(-15)
        data = inflater.decompress(packed, entry['size'] + 1)
        if (len(packed) != entry['compressed'] or len(data) != entry['size']
                or not inflater.eof or inflater.unused_data or inflater.unconsumed_tail):
            raise ValueError('Incomplete converter tool: ' + name)
        checked_bytes(target / name, data, CONVERTER['tools'][name])


def win_text(data):
    return data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')


def prepare_layouts(archive, target):
    with zipfile.ZipFile(archive) as source:
        prefix = source.namelist()[0]
        layouts = {'src/tag/hek/definition/' + n: h for n, h in CONVERTER['definitions'].items()}
        layouts['include/invader/hek/fourcc.hpp'] = CONVERTER['fourcc_sha256']
        for name, expected in layouts.items():
            checked_bytes(target / name, win_text(source.read(prefix + name)), expected)
        name = 'src/bitmap/p8/p8_palette'
        checked_bytes(target / name, source.read(prefix + name), ASSEMBLER['p8_palette_sha256'])


def prepare_compiler(archive, target, work):
    src = work / 'src'
    with zipfile.ZipFile(archive) as source:
        prefix = source.namelist()[0]
        name = 'asminc/longbranch.mac'
        checked_bytes(target / name, win_text(source.read(prefix + name)),
                      ASSEMBLER['cc65_includes']['longbranch.mac'])
        for member in source.namelist():
            relative = Path(member.removeprefix(prefix))
            if (len(relative.parts) == 3 and relative.parts[0] == 'src'
                    and relative.parts[1] in ('ca65', 'ld65', 'common') and not member.endswith('/')):
                path = work / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(source.read(member))
    binary = ENV / 'Lib/site-packages/ziglang/zig.exe'
    (target / 'bin').mkdir()
    for name in ('ca65', 'ld65'):
        print('Compiling ' + name, flush=True)
        files = [p.relative_to(src).as_posix() for folder in ('common', name)
                 for p in sorted((src / folder).glob('*.c'))]
        output = target / 'bin' / (name + '.exe')
        subprocess.run([str(binary), 'cc', '-target', 'x86_64-windows-gnu', '-O2', '-g0',
                        '-s', '-Icommon', '-Wno-deprecated-non-prototype', *files, '-o', str(output)],
                       cwd=src, check=True, env={**os.environ, 'SOURCE_DATE_EPOCH': '0',
                                                           'ZIG_GLOBAL_CACHE_DIR': str(work/'zig-cache')})
        if digest(output) != ASSEMBLER['reproducible_cc65'][output.name]:
            raise ValueError('Compiled tool failed verification: ' + output.name)


def verify(tools):
    from installer import recipe
    sys.path.insert(0, str(ROOT / 'tools/assets'))
    import pc_normalize
    definitions = tools / 'invader/src/tag/hek/definition'
    pc_normalize.verify_toolchain(tools / 'converters', definitions, ROOT / 'config/pc-normalizer.lock.json')
    with tempfile.TemporaryDirectory() as temp:
        recipe.dependencies(definitions, Path(temp) / 'layouts', CONVERTER)
        recipe.compiler(tools / 'cc65/bin', Path(temp) / 'test')


def prepare():
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 12):
        raise ValueError('Use Start Setup.cmd for the pinned Windows x64 Python environment.')
    import msvcrt
    from installer import media
    media.require_no_links(CACHE)
    CACHE.mkdir(exist_ok=True)
    for path in (ENV, TOOLS, CACHE / 'developer-setup.lock'):
        media.require_no_links(path)
    python = ENV / 'Scripts/python.exe'
    marker = ENV / 'wheels.sha256'
    wheel_pin = hashlib.sha256(json.dumps(LOCK['wheels'], sort_keys=True).encode()).hexdigest()
    with (CACHE / 'developer-setup.lock').open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise ValueError('Another setup is preparing tools. Retry after it finishes.') from exc
        with tempfile.TemporaryDirectory(prefix='prepare-', dir=CACHE) as temp:
            work = Path(temp)
            if not python.is_file() or not marker.exists():
                subprocess.run([sys.executable, '-I', '-m', 'venv', str(ENV)], check=True)
            if not marker.exists() or marker.read_text() != wheel_pin:
                wheels = []
                for spec in LOCK['wheels']:
                    wheel = work / spec['filename']
                    download(wheel, spec)
                    wheels.append(str(wheel))
                subprocess.run([str(python), '-I', '-m', 'pip', '--isolated', '--disable-pip-version-check',
                                'install', '--no-index', '--no-deps', '--force-reinstall', *wheels], check=True)
                marker.write_text(wheel_pin)
            subprocess.run([str(python), '-I', '-c', 'import tkinter, numpy, scipy.ndimage, PIL.Image, matplotlib.cm'], check=True)
            if not TOOLS.exists():
                stage = work / 'ready'
                print('Preparing verified converters and tag layouts', flush=True)
                converter_tools(stage / 'converters')
                for key in ('layouts', 'cc65'):
                    download(work / (key + '.zip'), LOCK[key])
                prepare_layouts(work / 'layouts.zip', stage / 'invader')
                prepare_compiler(work / 'cc65.zip', stage / 'cc65', work)
                verify(stage)
                stage.rename(TOOLS)
            else:
                verify(TOOLS)
    return python


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    from installer.media import InstallError
    try:
        interpreter = prepare()
        if sys.argv[1:] == ['prepare']:
            print('Build tools verified. Start Setup.cmd opens the installer.')
        else:
            sys.exit(subprocess.call([str(interpreter), '-I', str(ROOT / 'installer/launch.py'), *sys.argv[1:]]))
    except (OSError, ValueError, RuntimeError, InstallError, subprocess.SubprocessError) as error:
        print('Setup could not finish:', error, file=sys.stderr)
        sys.exit(1)
