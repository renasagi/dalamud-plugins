"""Privacy regression checks using synthetic identifiers only; requires .NET 10."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import stat
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DOTNET = os.environ.get('DOTNET_EXE', 'dotnet')
TOOL = ROOT / 'tools/ReleaseSanitizer/bin/Release/net10.0/ReleaseSanitizer.dll'
REPO = 'https://github.com/renasagi/dalamud-plugins'
MARKER = 'SyntheticPrivateIdentifier'
spec = importlib.util.spec_from_file_location('private_build', ROOT / 'tools/private_build.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def build(args, cwd):
    result = subprocess.run([DOTNET, 'build', *args, '--verbosity', 'quiet'], cwd=cwd,
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError('Synthetic fixture build failed.')


class PackagePrivacy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='package-privacy-tests-')
        cls.root = Path(cls.temp.name)
        fixture = cls.root / 'fixture'
        fixture.mkdir()
        (fixture / 'global.json').write_bytes((ROOT / 'global.json').read_bytes())
        (fixture / 'Fixture.csproj').write_text('''<Project Sdk="Microsoft.NET.Sdk">
<PropertyGroup><TargetFramework>net10.0</TargetFramework><DebugType>none</DebugType>
<DebugSymbols>false</DebugSymbols><Company>Fixture</Company><Copyright></Copyright>
<IncludeSourceRevisionInInformationalVersion>false</IncludeSourceRevisionInInformationalVersion>
<Deterministic>true</Deterministic></PropertyGroup></Project>''')
        (fixture / 'Class.cs').write_text('public class Fixture { public static string Label => "Example"; }')
        build(['tools/ReleaseSanitizer', '-c', 'Release'], ROOT)
        build(['Fixture.csproj', '-c', 'Release'], fixture)
        cls.dll = (fixture / 'bin/Release/net10.0/Fixture.dll').read_bytes()
        build(['Fixture.csproj', '-c', 'Debug', '-p:DebugType=portable', '-p:DebugSymbols=true'], fixture)
        cls.debug_dll = (fixture / 'bin/Debug/net10.0/Fixture.dll').read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.case = Path(tempfile.mkdtemp(dir=self.root))
        self.manifest = {'Author': 'renasagi', 'InternalName': 'Fixture',
                         'AssemblyVersion': '1.0.0.0', 'RepoUrl': REPO}

    def package(self, entries=None, dll=None, comment=b''):
        source = self.case / 'input.zip'
        if entries is None:
            entries = [('Fixture.dll', self.dll if dll is None else dll),
                       ('Fixture.json', json.dumps(self.manifest).encode()),
                       ('Fixture.deps.json', b'{}')]
        with zipfile.ZipFile(source, 'w') as archive:
            for name, content in entries:
                archive.writestr(name, content)
            archive.comment = comment
        return source

    def run_tool(self, source, terms=MARKER, output=None):
        output = output or self.case / 'output.zip'
        env = os.environ.copy()
        if terms is None:
            env.pop('SANITIZER_FORBIDDEN_TERMS', None)
        else:
            env['SANITIZER_FORBIDDEN_TERMS'] = terms
        result = subprocess.run([DOTNET, str(TOOL), str(source), str(output), REPO],
                                env=env, capture_output=True, text=True)
        self.assertNotIn(MARKER, result.stdout + result.stderr)
        self.assertNotIn(str(self.case), result.stdout + result.stderr)
        return result, output

    def rejected(self, source, terms=MARKER):
        result, output = self.run_tool(source, terms)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(output.exists())
        self.assertFalse(list(self.case.glob('.audit-*.tmp')))

    def test_valid_package_is_normalized_without_changing_dll(self):
        result, output = self.run_tool(self.package(comment=MARKER.encode()))
        self.assertEqual(result.returncode, 0)
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(archive.read('Fixture.dll'), self.dll)
            self.assertFalse(archive.comment)
            for entry in archive.infolist():
                self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual((entry.create_system, entry.external_attr), (0, 0))
                self.assertFalse(entry.extra or entry.comment)
        result, repeated = self.run_tool(output, output=self.case / 'repeated.zip')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(repeated.read_bytes(), output.read_bytes())

    def test_missing_or_empty_policy_is_rejected(self):
        source = self.package()
        for value in (None, '', ' , ;\r\n '):
            with self.subTest(value=value):
                self.rejected(source, value)

    def test_private_nested_filename_is_never_logged(self):
        self.rejected(self.package([(MARKER + '/payload.dll', b'bad')]))

    def test_private_flat_filename_is_never_logged(self):
        self.rejected(self.package([(MARKER + '.dll', b'bad')]))

    def test_nonexistent_private_path_is_never_logged(self):
        self.rejected(self.case / MARKER / 'missing.zip')

    def test_invalid_json_private_property_is_never_logged(self):
        self.rejected(self.package([('Fixture.json', ('{"' + MARKER + '":').encode())]))

    def test_encoded_identifiers_are_rejected(self):
        for encoding in ('utf-8', 'utf-16le', 'utf-16be'):
            for offset in (0, 1):
                with self.subTest(encoding=encoding, offset=offset):
                    self.rejected(self.package(dll=self.dll + b'\x00' * offset + MARKER.encode(encoding)))

    def test_unicode_identifiers_are_rejected(self):
        term = '架空個人識別子'
        for encoding in ('utf-8', 'utf-16le', 'utf-16be'):
            with self.subTest(encoding=encoding):
                result, output = self.run_tool(self.package(dll=self.dll + term.encode(encoding)), terms=term)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn(term, result.stdout + result.stderr)
                self.assertFalse(output.exists())

    def test_normal_word_is_not_a_short_identifier(self):
        result, _ = self.run_tool(self.package(), terms='Exam')
        self.assertEqual(result.returncode, 0)

    def test_standalone_short_identifier_is_rejected(self):
        self.rejected(self.package(dll=self.dll + b'\0Exam\0'), terms='Exam')

    def test_symbol_metadata_still_rejects_identifier_fragments(self):
        self.rejected(self.package(), terms='Fixt')

    def test_json_still_rejects_identifier_fragments(self):
        self.manifest['Description'] = 'prefix' + MARKER + 'suffix'
        self.rejected(self.package())

    def test_json_escaped_identifier_is_rejected(self):
        value = ''.join('\\u%04x' % ord(c) for c in MARKER)
        data = json.dumps(self.manifest)[:-1] + ',"Description":"' + value + '"}'
        self.rejected(self.package([('Fixture.dll', self.dll), ('Fixture.json', data.encode()), ('Fixture.deps.json', b'{}')]))

    def test_private_json_property_name_is_rejected(self):
        self.manifest[MARKER] = 'value'
        self.rejected(self.package())

    def test_debug_metadata_is_rejected(self):
        self.rejected(self.package(dll=self.debug_dll))

    def test_duplicate_entries_are_rejected(self):
        self.rejected(self.package([('Fixture.dll', self.dll), ('fixture.dll', self.dll)]))

    def test_extra_file_is_rejected(self):
        self.rejected(self.package([('Extra.txt', b'anything')]))

    def test_wrong_manifest_author_is_rejected(self):
        self.manifest['Author'] = 'UnapprovedAuthor'
        self.rejected(self.package())

    def test_installed_manifest_is_rejected(self):
        self.manifest['WorkingPluginId'] = '00000000-0000-0000-0000-000000000001'
        self.rejected(self.package())

    def test_windows_runner_path_is_rejected(self):
        self.manifest['Description'] = 'D:\\a\\private-repo\\source.cs'
        self.rejected(self.package())

    def test_unix_path_is_rejected(self):
        self.manifest['Description'] = '/home/example/source.cs'
        self.rejected(self.package())

    def test_output_is_not_overwritten(self):
        output = self.case / 'output.zip'
        output.write_bytes(b'preserve-existing-file')
        result, _ = self.run_tool(self.package())
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(output.read_bytes(), b'preserve-existing-file')


class BuildPrivacy(unittest.TestCase):
    def test_all_plugins_package_only_their_three_release_files(self):
        self.assertEqual(set(helper.PLUGINS), {'CritLuck', 'PartyInitials', 'ClientLanguageOverride', 'InfoBar'})
        for name in helper.PLUGINS:
            with self.subTest(plugin=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                output = root / 'source/bin/Release'
                output.mkdir(parents=True)
                for suffix in ('.dll', '.json', '.deps.json', '.pdb'):
                    (output / (name + suffix)).write_bytes(b'synthetic fixture')
                def command(args, **kwargs):
                    self.assertNotIn('SOURCE_KEY', kwargs['env'])
                    self.assertNotIn('GH_TOKEN', kwargs['env'])
                    self.assertFalse(any(arg.startswith('-p:PathMap=') for arg in args))
                    if args[1] == 'build':
                        self.assertIn('-p:DeterministicSourcePaths=false', args)
                target = subprocess.CompletedProcess([], 0, stdout=str(output / (name + '.dll')))
                with mock.patch.dict(os.environ, {'PLUGIN': name, 'SOURCE_KEY': MARKER, 'GH_TOKEN': MARKER}), mock.patch.object(helper, 'quiet', side_effect=command), mock.patch.object(helper.subprocess, 'run', return_value=target):
                    helper.build(root)
                with zipfile.ZipFile(root / 'source/release-input.zip') as archive:
                    self.assertEqual(set(archive.namelist()), {name + suffix for suffix in ('.dll', '.json', '.deps.json')})

    def test_child_output_is_discarded_even_on_failure(self):
        script = 'import sys; print("' + MARKER + '"); print("' + MARKER + '", file=sys.stderr); sys.exit(1)'
        probe = ('import sys; sys.path.insert(0, "tools"); import private_build as p; '
                 'p.build=lambda _:p.quiet([sys.executable, "-c", ' + repr(script) + ']); '
                 'sys.argv=["private_build.py", "build"]; sys.exit(p.main())')
        result = subprocess.run([sys.executable, '-c', probe], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(MARKER, result.stdout + result.stderr)

    def test_main_does_not_print_exception_message(self):
        stream = io.StringIO()
        with mock.patch.object(sys, 'argv', ['private_build.py', 'clone']), mock.patch.object(helper, 'clone', side_effect=RuntimeError(MARKER)), contextlib.redirect_stderr(stream):
            self.assertEqual(helper.main(), 1)
        self.assertNotIn(MARKER, stream.getvalue())

    def test_each_policy_value_gets_a_mask(self):
        stream = io.StringIO()
        with mock.patch.dict(os.environ, {'SANITIZER_FORBIDDEN_TERMS': 'ExampleOne,ExampleTwo;Example%Three\nExampleFour'}), contextlib.redirect_stdout(stream):
            helper.mask()
        self.assertEqual(stream.getvalue().splitlines(), ['::add-mask::ExampleOne', '::add-mask::ExampleTwo', '::add-mask::Example%25Three', '::add-mask::ExampleFour'])

    def test_clone_cleans_credentials_after_success_and_failure(self):
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as directory:
                workspace = Path(directory) / 'workspace'
                temp = Path(directory) / 'temp'
                workspace.mkdir(); temp.mkdir()
                def fake_command(args, **kwargs):
                    if args[0] == 'icacls':
                        return
                    self.assertTrue(list(temp.rglob('source_key')))
                    self.assertNotIn('SOURCE_KEY', kwargs['env'])
                    self.assertNotIn('GH_TOKEN', kwargs['env'])
                    if fail:
                        raise helper.Rejected()
                    (workspace / 'source/.git').mkdir(parents=True)
                environment = {'PLUGIN': 'CritLuck', 'SOURCE_URL': 'git@github.com:renasagi/critluck.git', 'SOURCE_KEY': 'synthetic-test-key', 'RUNNER_TEMP': str(temp), 'GH_TOKEN': 'synthetic-token'}
                with mock.patch.dict(os.environ, environment), mock.patch.object(helper, 'quiet', side_effect=fake_command):
                    if fail:
                        with self.assertRaises(helper.Rejected):
                            helper.clone(workspace)
                    else:
                        helper.clone(workspace)
                    self.assertNotIn('SOURCE_KEY', os.environ)
                self.assertFalse(list(temp.iterdir()))
                self.assertFalse((workspace / 'source/.git').exists())

    def test_cleanup_refuses_outside_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            with self.assertRaises(helper.Rejected):
                helper.remove_tree(parent, parent)
            with self.assertRaises(helper.Rejected):
                helper.remove_tree(parent.parent, parent)

    def test_cleanup_removes_readonly_git_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata = root / 'source/.git'
            pack = metadata / 'objects/pack/example.pack'
            pack.parent.mkdir(parents=True)
            pack.write_bytes(b'synthetic-pack')
            pack.chmod(stat.S_IREAD)
            helper.remove_tree(metadata, root / 'source')
            self.assertFalse(metadata.exists())

    def test_release_tag_cannot_inject_commands(self):
        with mock.patch.dict(os.environ, {'PLUGIN': 'CritLuck', 'RELEASE_TAG': "critluck-v1.0.0'; echo secret"}), mock.patch.object(helper, 'quiet') as run:
            with self.assertRaises(helper.Rejected):
                helper.publish(ROOT)
            run.assert_not_called()

    def test_release_tag_must_match_manifest_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'out').mkdir()
            with zipfile.ZipFile(root / 'out/CritLuck.zip', 'w') as archive:
                archive.writestr('CritLuck.json', json.dumps({'AssemblyVersion': '2.0.0.0'}))
            environment = {'PLUGIN': 'CritLuck', 'RELEASE_TAG': 'critluck-v1.0.0', 'GITHUB_REPOSITORY': 'renasagi/dalamud-plugins'}
            with mock.patch.dict(os.environ, environment), mock.patch.object(helper, 'quiet') as run:
                with self.assertRaises(helper.Rejected):
                    helper.publish(root)
                run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
