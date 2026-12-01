#!/usr/bin/env python3
"""Run release steps without exposing private subprocess output to Actions logs."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile


PLUGINS = {
    'CritLuck': ('CritLuck/CritLuck.csproj', ['tests/CritLuck.MathChecks', 'tests/CritLuck.InspectChecks']),
    'PartyInitials': ('PartyInitials/PartyInitials.csproj', ['tests/PartyInitials.Checks']),
    'ClientLanguageOverride': ('ClientLanguageOverride.csproj', ['tests/ClientLanguageOverride.Checks']),
    'InfoBar': ('InfoBar/InfoBar.csproj', ['tests/InfoBar.Checks']),
}
HOST_KEY = 'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl\n'
PUBLIC_REPO = 'https://github.com/renasagi/dalamud-plugins'


class Rejected(Exception):
    pass


def quiet(args, **kwargs):
    """Child output is discarded, including failures; never emit its exception."""
    result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, check=False, **kwargs)
    if result.returncode:
        raise Rejected()


def policy():
    terms = [x.strip() for x in re.split('[,;\r\n]', os.environ.get('SANITIZER_FORBIDDEN_TERMS', '')) if x.strip()]
    if not terms or any(any(ord(c) < 32 for c in term) for term in terms):
        raise Rejected()
    return terms


def mask():
    for term in policy():
        value = term.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
        print('::add-mask::' + value, flush=True)


def plugin():
    value = os.environ.get('PLUGIN', '')
    if value not in PLUGINS:
        raise Rejected()
    return value


def inside(path, parent):
    path, parent = Path(path), Path(parent).resolve()
    resolved = path.resolve()
    if path.is_symlink() or resolved == parent or not resolved.is_relative_to(parent):
        raise Rejected()
    return resolved


def remove_tree(path, parent):
    # Resolve and check the boundary before any recursive deletion on Windows.
    resolved = inside(path, parent)
    if resolved.exists():
        def clear_readonly(function, filename, error):
            if not isinstance(error[1], PermissionError):
                raise error[1]
            target = inside(filename, parent)
            if target != resolved and not target.is_relative_to(resolved):
                raise Rejected()
            os.chmod(target, target.stat().st_mode | stat.S_IWUSR)
            function(filename)
        # Git pack files are read-only on Windows, including fresh clones.
        if sys.version_info >= (3, 12):
            shutil.rmtree(resolved, onexc=lambda fn, name, error: clear_readonly(fn, name, (None, error, None)))
        else:
            shutil.rmtree(resolved, onerror=clear_readonly)


def clone(workspace):
    name = plugin()
    url, key = os.environ.get('SOURCE_URL', ''), os.environ.get('SOURCE_KEY', '')
    expected = re.escape(name.lower())
    if not re.fullmatch(r'(?:git@github\.com:|ssh://git@github\.com/)renasagi/' + expected + r'(?:\.git)?', url) or not key.strip():
        raise Rejected()
    source = inside(workspace / 'source', workspace)
    if source.exists():
        raise Rejected()
    temp_root = Path(os.environ['RUNNER_TEMP']).resolve()
    temporary = Path(tempfile.mkdtemp(prefix='private-source-', dir=temp_root))
    try:
        key_path, known_hosts = temporary / 'source_key', temporary / 'known_hosts'
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', newline='\n') as handle:
            handle.write(key.rstrip() + '\n')
        if os.name == 'nt':
            user = os.environ['USERDOMAIN'] + '\\' + os.environ['USERNAME']
            quiet(['icacls', str(key_path), '/inheritance:r', '/grant:r', user + ':F'])
        known_hosts.write_text(HOST_KEY, encoding='utf-8')
        env = os.environ.copy()
        for variable in ['SOURCE_KEY', 'SOURCE_URL', 'GH_TOKEN', 'GITHUB_TOKEN', 'SANITIZER_FORBIDDEN_TERMS']:
            env.pop(variable, None)
        env['GIT_TERMINAL_PROMPT'] = '0'
        env['GIT_SSH_COMMAND'] = ('ssh -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes '
                                  '-o StrictHostKeyChecking=yes -o UserKnownHostsFile="' +
                                  known_hosts.as_posix() + '" -i "' + key_path.as_posix() + '"')
        quiet(['git', 'clone', '--quiet', '--depth', '1', '--no-tags', url, str(source)], env=env)
        remove_tree(source / '.git', source)
    finally:
        remove_tree(temporary, temp_root)
        os.environ.pop('SOURCE_KEY', None)
        os.environ.pop('SOURCE_URL', None)


def build(workspace):
    name = plugin()
    project, tests = PLUGINS[name]
    source = inside(workspace / 'source', workspace)
    if (source / '.git').exists():
        raise Rejected()
    env = os.environ.copy()
    for variable in ['SOURCE_KEY', 'SOURCE_URL', 'GIT_SSH_COMMAND', 'GH_TOKEN', 'GITHUB_TOKEN', 'SANITIZER_FORBIDDEN_TERMS']:
        env.pop(variable, None)
    env['DOTNET_CLI_TELEMETRY_OPTOUT'] = '1'
    properties = {
        'DebugType': 'none', 'DebugSymbols': 'false', 'EmbedUntrackedSources': 'false',
        'EmbedAllSources': 'false', 'EnableSourceLink': 'false', 'PublishRepositoryUrl': 'false',
        'GenerateRepositoryUrlAttribute': 'false', 'IncludeSourceRevisionInInformationalVersion': 'false',
        'EnableSourceControlManagerQueries': 'false', 'Deterministic': 'true',
        'DeterministicSourcePaths': 'false',
        'SignAssembly': 'false', 'PublicSign': 'false',
    }
    for item in [project, *tests]:
        quiet(['dotnet', 'restore', str(source / item), '--locked-mode', '--verbosity', 'quiet'], env=env)
        # Preserve each project's guarded path mapping, including its trailing separator.
        quiet(['dotnet', 'build', str(source / item), '--configuration', 'Release', '--no-restore',
               '--verbosity', 'quiet', *['-p:' + k + '=' + v for k, v in properties.items()]], env=env)
    for item in tests:
        quiet(['dotnet', 'run', '--project', str(source / item), '--configuration', 'Release', '--no-build'], env=env)
    result = subprocess.run(['dotnet', 'msbuild', str(source / project), '-p:Configuration=Release',
                             '-getProperty:TargetPath'], env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    if result.returncode:
        raise Rejected()
    target = inside(Path(result.stdout.strip()), source)
    if target.name != name + '.dll':
        raise Rejected()
    with zipfile.ZipFile(source / 'release-input.zip', 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for suffix in ('.dll', '.json', '.deps.json'):
            payload = inside(target.parent / (name + suffix), source)
            archive.write(payload, arcname=payload.name)


def sanitize(workspace, verify=False):
    policy()
    name = plugin()
    package = workspace / ('incoming/' + name + '.zip' if verify else 'source/release-input.zip')
    output = workspace / 'out' / (name + '.zip')
    inside(output, workspace)
    if output.exists():
        raise Rejected()
    quiet(['dotnet', 'build', 'tools/ReleaseSanitizer', '-c', 'Release', '--verbosity', 'quiet'], cwd=workspace)
    quiet(['dotnet', 'tools/ReleaseSanitizer/bin/Release/net10.0/ReleaseSanitizer.dll',
           str(package), str(output), PUBLIC_REPO], cwd=workspace)
    if verify and package.read_bytes() != output.read_bytes():
        output.unlink()
        raise Rejected()
    print('SHA256: ' + hashlib.sha256(output.read_bytes()).hexdigest())


def publish(workspace):
    name = plugin()
    tag = os.environ.get('RELEASE_TAG', '')
    if not re.fullmatch(re.escape(name.lower()) + r'-v\d+\.\d+\.\d+(?:\.\d+)?', tag):
        raise Rejected()
    if os.environ.get('GITHUB_REPOSITORY') != 'renasagi/dalamud-plugins':
        raise Rejected()
    asset = workspace / 'out' / (name + '.zip')
    if not asset.is_file():
        raise Rejected()
    with zipfile.ZipFile(asset) as archive:
        manifest = json.loads(archive.read(name + '.json'))
    version = manifest.get('AssemblyVersion', '')
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:\.\d+)?', version):
        raise Rejected()
    def version_tuple(value):
        parts = [int(part) for part in value.split('.')]
        return parts + [0] * (4 - len(parts))
    if version_tuple(version) != version_tuple(tag.split('-v')[1]):
        raise Rejected()
    quiet(['gh', 'release', 'create', tag, str(asset), '--repo', 'renasagi/dalamud-plugins',
           '--target', os.environ['GITHUB_SHA'], '--title', name + ' ' + tag.split('-v')[1],
           '--notes', '', '--latest=false'])


def main():
    try:
        workspace = Path(os.environ.get('GITHUB_WORKSPACE', '.')).resolve()
        if len(sys.argv) != 2:
            raise Rejected()
        action = sys.argv[1]
        if action == 'mask':
            mask()
        elif action == 'clone':
            clone(workspace)
        elif action == 'build':
            build(workspace)
        elif action in ('sanitize', 'verify'):
            sanitize(workspace, verify=action == 'verify')
        elif action == 'publish':
            publish(workspace)
        elif action == 'cleanup':
            remove_tree(workspace / 'source', workspace)
        else:
            raise Rejected()
        print('Release step completed.')
        return 0
    except Exception:
        print('Release step failed. Reproduce privately for diagnostics.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
