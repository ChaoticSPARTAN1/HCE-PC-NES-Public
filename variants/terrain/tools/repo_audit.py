"""Check tracked source/history for private data. Reports paths, never matched values."""
import argparse
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args])


def findings(path, content):
    parts = pathlib.PurePosixPath(path).parts
    low = [p.lower() for p in parts]
    private = {'private', 'build', 'tools-local', 'references', 'worker-results', 'rom', 'roms', 'inputs', 'downloads', 'captures', '.claude', '.codex', 'original'}
    if (any(p in private or p.startswith(('.claude', '.codex')) for p in low)
        or (low and '.local.' in low[-1])
        or any(a in ('src','assets') and z=='gen' for a,z in zip(low,low[1:]))):
        yield 'private path'
    if low and (low[-1] in {'agents.md', 'claude.md', 'memory.md'} or low[-1].startswith(('handoff', 'claude-'))):
        yield 'assistant/local notes'
    if b'\0' in content[:8000]:
        yield 'binary content'
    text = content.decode('utf-8', 'replace')
    personal = [r'[A-Za-z]:[\\/]+' + r'Users[\\/]+[^\s/\\]+', r'/Users/' + r'[A-Za-z0-9][^\s/]*',
                r'/home/' + r'[A-Za-z0-9][^\s/]*',
                r'(?i)[\w.+-]+@(?:gmail|outlook|hotmail|yahoo)\.' + r'com\b']
    # Identity-specific patterns live only in local Git configuration.
    try:
        personal += git('config', '--get-all', 'privacy.forbiddenPattern').decode().splitlines()
    except subprocess.CalledProcessError:
        pass
    if any(re.search(p, text) for p in personal):
        yield 'personal identifier/path'
    secrets = [r'gh[pousr]_' + r'[A-Za-z0-9]{36}', r'github_pat_' + r'[A-Za-z0-9_]{40,}',
               r'sk-(?:proj-|ant-)?' + r'[A-Za-z0-9_-]{30,}', r'AKIA' + r'[A-Z0-9]{16}',
               r'-----BEGIN ' + r'(?:RSA |EC |OPENSSH )?PRIVATE KEY-----']
    if any(re.search(p, text) for p in secrets):
        yield 'possible credential'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--history', action='store_true')
    args = parser.parse_args()
    entries = {}
    if args.history:
        for commit in git('rev-list', '--all').decode().splitlines():
            for rec in git('ls-tree', '-r', '-z', commit).split(b'\0'):
                if rec:
                    meta, path = rec.split(b'\t', 1)
                    mode, kind, oid = meta.split()
                    if kind == b'blob':
                        entries[(oid.decode(), path.decode())] = None
    else:
        for path in git('ls-files', '-z').decode().split('\0'):
            if path:
                entries[('', path)] = None
    failures = []
    for oid, path in entries:
        data = git('cat-file', 'blob', oid) if oid else (ROOT / path).read_bytes()
        failures.extend((path, reason) for reason in findings(path, data))
    for path, reason in sorted(set(failures)):
        print(f'BLOCK {path}: {reason}')
    print(f'Audit: {len(entries)} file versions, {len(set(failures))} findings')
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
