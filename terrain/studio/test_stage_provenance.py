"""Regression checks: a failed Build can never Stage/Test a stale native executable."""
from __future__ import annotations

import tempfile
import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from lifecycle import driver


def fixture_resources(target):
    """Actual authored assets, plus test-only data closure hashes."""
    data = driver.build_runtime_data(target)
    data.mkdir(parents=True)
    for name, source in driver.minecraft_data.authored_runtime_sources(driver.REPO / 'data', driver.DATA).items():
        output = data / name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, output)
    return {p.relative_to(data).as_posix(): driver.sha(p) for p in data.rglob('*') if p.is_file()}


class StageProvenanceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {'CINTER_CRAFTMASTER_SAVES_ROOT': temp.name})
        env.start()
        self.addCleanup(env.stop)

    def test_mac_native_configuration_uses_one_sdk_for_configure_and_compile(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sdk = root / 'Xcode.app/SDKs/MacOSX27.0.sdk'
            cc, cxx = root / 'clang', root / 'clang++'
            for path in (sdk / 'usr/include/stdio.h', sdk / 'usr/lib/libc++.tbd', cc):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            cxx.symlink_to(cc)
            with (patch.dict(os.environ, {'DEVELOPER_DIR': str(root / 'Xcode.app'),
                                         'SDKROOT': '/wrong/sdk', 'CPATH': '/wrong/include',
                                         'CPLUS_INCLUDE_PATH': '/wrong/cxx', 'CXXFLAGS': '-I/wrong'}),
                  patch.object(driver.subprocess, 'check_output', side_effect=[str(sdk), str(cc), str(cxx)]) as probe):
                env, config = driver.mac_native_cmake_configuration()
                for call in probe.call_args_list:
                    self.assertNotIn('CPATH', call.kwargs['env'])
                    self.assertNotIn('CPLUS_INCLUDE_PATH', call.kwargs['env'])
                    self.assertNotIn('CXXFLAGS', call.kwargs['env'])
                self.assertEqual(env['SDKROOT'], str(sdk))
                self.assertEqual(env['DEVELOPER_DIR'], str(root / 'Xcode.app'))
                self.assertEqual(os.environ['SDKROOT'], '/wrong/sdk')
                self.assertEqual(config, {'CMAKE_OSX_SYSROOT': str(sdk),
                                         'CMAKE_C_COMPILER': str(cc), 'CMAKE_CXX_COMPILER': str(cxx)})
            fields = {key + ':PATH': value for key, value in config.items()}
            self.assertTrue(driver.mac_cmake_cache_matches(fields, config))
            fields['ZLIB_INCLUDE_DIR:PATH'] = str(sdk / 'usr/include')
            self.assertTrue(driver.mac_cmake_cache_matches(fields, config))
            fields['ZLIB_INCLUDE_DIR:PATH'] = '/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk/usr/include'
            self.assertFalse(driver.mac_cmake_cache_matches(fields, config))
            fields.pop('ZLIB_INCLUDE_DIR:PATH')
            fields['CMAKE_OSX_SYSROOT:PATH'] = '/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk'
            self.assertFalse(driver.mac_cmake_cache_matches(fields, config))

    def test_host_chat_agent_build_and_offline_guest_copy(self):
        from lifecycle import runtime_api
        from zipfile import ZipFile
        java = shutil.which('java')
        if not java or not Path(java).resolve().with_name('javac').is_file():
            self.skipTest('JDK required for portable agent compilation')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'ChatAgent.java'
            actual = driver.REPO.parent/'CinterForgeServer/ServerSDK/Java/ChatAgent.java'
            shutil.copy2(actual, source)
            with (patch.object(driver, 'ROOT', root),
                  patch.object(runtime_api, 'server_sdk_members', return_value={'Java/ChatAgent.java': source}),
                  patch.object(driver.platform, 'system', return_value='Linux'),
                  patch.object(driver.java_runtime, 'verify_jdk', return_value=Path(java).resolve()),
                  patch.object(driver.minecraft_data, 'build_data')):
                driver.dispatch(['build', 'data'])
                jar, receipt = driver.host_chat_agent_paths()
                self.assertTrue(receipt.is_file())
                with ZipFile(jar) as archive:
                    member = archive.read('cinterforge/nativechat/ChatAgent.class')
                    self.assertEqual(member[:8], bytes.fromhex('cafebabe0000003d'))
                dest = root/'guest.jar'
                with (patch.dict(os.environ, {'CINTER_CRAFTMASTER_REFERENCE_ROOT': '/craftmaster-reference'}),
                      patch.object(driver.java_runtime, 'verify_jdk', side_effect=AssertionError('Guest JDK must not be used')),
                      patch.object(driver, 'compile_chat_agent', side_effect=AssertionError('Guest compile'))):
                    driver.copy_host_chat_agent(source, dest)
                    self.assertEqual(dest.read_bytes(), jar.read_bytes())
                    source.write_bytes(source.read_bytes()+b'\n// Changed')
                    with self.assertRaisesRegex(RuntimeError, 'does not match'):
                        driver.copy_host_chat_agent(source, dest)
                    shutil.copy2(actual, source)
                    jar.write_bytes(b'corrupt')
                    with self.assertRaisesRegex(RuntimeError, 'does not match'):
                        driver.copy_host_chat_agent(source, dest)
                    receipt.unlink()
                    with self.assertRaisesRegex(RuntimeError, 'Missing host Java chat agent'):
                        driver.copy_host_chat_agent(source, dest)

    def test_invalid_explicit_leveldb_checkout_invalidates_setup_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt = root / 'Setup/mac.json'
            driver.write_json(receipt, {'schema': 'cinterforge.craftmaster.setup.v1'})
            with (patch.object(driver, 'ROOT', root),
                  patch.dict(os.environ, {'CINTER_LEVELDB_SOURCE': str(root / 'missing')}),
                  patch.object(driver, 'setup_minecraft_data', return_value=(None, {})) as java_setup):
                with self.assertRaisesRegex(RuntimeError, 'Incomplete LevelDB source checkout'):
                    driver.setup('mac')
                java_setup.assert_called_once()
                self.assertFalse(receipt.exists())

    def test_native_setup_acquires_bedrock_and_records_existing_receipt(self):
        from data import CinterForgeLifecycleBedrock as bedrock
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            env = {k: v for k, v in os.environ.items() if k not in (
                'CINTER_CRAFTMASTER_REFERENCE_ROOT', 'CINTER_CRAFTMASTER_SKIP_WORLD_SETUP',
                'CINTER_CRAFTMASTER_DATA_OFFLINE')}
            for host in ('mac', 'linux', 'win'):
                with self.subTest(host=host):
                    provider = 'win' if host == 'win' else 'linux'
                    archive = bedrock.bedrock_archive_path(root, provider)
                    archive.parent.mkdir(parents=True, exist_ok=True)
                    archive.write_bytes(b'fixture')
                    with (patch.dict(os.environ, env, clear=True),
                          patch.object(driver, 'BUILDS', root),
                          patch.object(driver, 'ROOT', root/'CinterForgeCraftMaster'),
                          patch.object(driver, 'native_target', return_value=host),
                          patch.object(driver, 'asset_check'),
                          patch.object(driver, 'setup_minecraft_data', return_value=(None, {})),
                          patch.object(driver, 'leveldb_source', return_value=root/'leveldb'),
                          patch.object(driver.shutil, 'which', return_value='/fixture/tool'),
                          patch.object(driver, 'command_output', return_value='fixture cmake'),
                          patch.object(driver, 'toolchain_path', return_value=None),
                          patch.object(driver, 'provision_mac_libarchive', return_value={}),
                          patch.object(bedrock, 'require_bedrock_eula') as consent,
                          patch.object(bedrock, 'prepare_official_bedrock_archive', return_value=archive) as acquire,
                          patch.object(driver, 'setup_runtime_env', return_value={'fixture': 'RuntimeEnv'}) as runtime,
                          patch.object(driver, 'setup_standalone_host', return_value={'fixture': 'hosting'}) as hosting,
                          patch.object(driver, 'setup_worlds')):
                        driver.dispatch(['setup', host])
                        runtime.assert_called_once_with(host, offline=False)
                        hosting.assert_called_once_with(host, offline=False)
                        self.assertEqual(driver.read_setup_receipt(host)['server_bedrock_hosting'], {'fixture': 'hosting'})
                        self.assertEqual(driver.read_setup_receipt(host)['server_runtime_env'], {'fixture': 'RuntimeEnv'})
                        consent.assert_called_once_with(root, host, app='CinterForgeCraftMaster', interactive=None)
                        acquire.assert_called_once_with(root, provider, system=host, app='CinterForgeCraftMaster')
                        self.assertEqual(driver.read_setup_receipt(host)['bedrock_archive'],
                            {'target': provider, 'archive': str(archive), 'sha256': driver.sha(archive)})
                        with self.assertRaisesRegex(ValueError, 'Expected target'):
                            driver.dispatch(['setup', 'bedrock'])

    def test_bedrock_setup_respects_offline_delegated_and_foreign_paths(self):
        from data import CinterForgeLifecycleBedrock as bedrock
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); archive = root/'fixture.zip'; archive.touch()
            env = {k: v for k, v in os.environ.items() if k not in (
                'CINTER_CRAFTMASTER_REFERENCE_ROOT', 'CINTER_CRAFTMASTER_SKIP_WORLD_SETUP')}
            with (patch.dict(os.environ, env, clear=True),
                  patch.object(driver, 'BUILDS', root),
                  patch.object(driver, 'native_target', return_value='mac'),
                  patch.object(bedrock, 'require_bedrock_eula') as consent,
                  patch.object(bedrock, 'prepare_official_bedrock_archive') as acquire,
                  patch.object(bedrock, 'official_bedrock_archive', return_value=archive) as verify):
                self.assertIsNone(driver.setup_bedrock_host('win', offline=False))
                with patch.dict(os.environ, {'CINTER_CRAFTMASTER_SKIP_WORLD_SETUP': '1'}):
                    self.assertIsNone(driver.setup_bedrock_host('mac', offline=False))
                with patch.dict(os.environ, {'CINTER_CRAFTMASTER_REFERENCE_ROOT': '/fixture'}):
                    self.assertIsNone(driver.setup_bedrock_host('mac', offline=True))
                consent.assert_not_called(); acquire.assert_not_called(); verify.assert_not_called()
                self.assertEqual(driver.setup_bedrock_host('mac', offline=True)['target'], 'linux')
                consent.assert_called_once_with(root, 'mac', app='CinterForgeCraftMaster', interactive=False)
                verify.assert_called_once_with(root, 'linux'); acquire.assert_not_called()
                consent.side_effect = RuntimeError('Bedrock EULA not accepted')
                with self.assertRaisesRegex(RuntimeError, 'not accepted'):
                    driver.setup_bedrock_host('mac', offline=False)
                acquire.assert_not_called()

    def _runtime_fixture(self, root, target='linux', arch='x64'):
        from zipfile import ZipFile
        import json
        archive, staged, publication = driver._runtime_env_paths(target, arch)
        archive.parent.mkdir(parents=True, exist_ok=True)
        exe = 'python/python.exe' if target == 'win' else 'python/bin/cinter-python'
        with ZipFile(archive, 'w') as z:
            z.writestr(exe, 'fixture only; not an executable')
            z.writestr('manifest.json', json.dumps({
                'schema': 'cinterforge.python-environment.candidate.v1',
                'version': driver.SERVER_RUNTIME_VERSION, 'profile': 'RuntimeEnv',
                'inputs': {'platform': target, 'arch': arch}, 'files': {exe: {}}}))
        digest, size = driver.sha(archive), archive.stat().st_size
        test = {'schema': 'cinterforge.python-environment.test.v1', 'version': driver.SERVER_RUNTIME_VERSION,
                'platform': target, 'arch': arch, 'profile': 'RuntimeEnv', 'archive_sha256': digest,
                'bytes': size, 'scope': 'relocated environment execution', 'result': 'pass',
                'standalone_endstone_accepted': False, 'test_producer_sha256': 'a'*64,
                'native_status': {'limitations': ['fixture only']}, 'passed_probes': ['fixture only']}
        doc = {'schema': 'cinterforge.python-environment.distribution.v1', 'version': driver.SERVER_RUNTIME_VERSION,
               'channel': 'beta', 'platform': target, 'arch': arch,
               'scope': 'tested Python environments; not standalone Endstone',
               'artifacts': {'RuntimeEnv': {'key': f'{driver.SERVER_RUNTIME_PREFIX}/Environments/{target}/{arch}/{digest}/RuntimeEnv.zip',
                                           'bytes': size, 'sha256': digest, 'test': test}}}
        return archive, staged, publication, doc

    def test_runtime_env_local_owner_and_offline_start(self):
        from data import CinterForgeJava
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); repo = root/'craftmaster'; repo.mkdir()
            owner = root/'CinterForgeServer'
            producer = owner/'cf/build_cinterforge/runtime/developer_runtime_bundle.py'
            for path in (owner/'Cinter', owner/'requirements.txt', owner/'cf/io/CinterIO.py', producer):
                path.parent.mkdir(parents=True, exist_ok=True); path.write_text('fixture')
            with (patch.object(driver, 'REPO', repo), patch.object(driver, 'BUILDS', root/'Builds'),
                  patch.object(driver, 'ROOT', root/'Builds/Applications/CinterForgeCraftMaster'),
                  patch.object(driver, 'native_target', return_value='linux'),
                  patch.object(CinterForgeJava, 'native_target', return_value=('linux', 'x64')),
                  patch.object(driver.urllib.request, 'urlopen', side_effect=AssertionError('no download'))):
                archive, staged, publication, doc = self._runtime_fixture(root)
                test = doc['artifacts']['RuntimeEnv']['test']
                receipt_path = staged.with_suffix('.test.json')
                test['test_producer_sha256'] = driver.sha(producer)
                original = archive.read_bytes()
                # Exercise the real CraftMaster Setup/Start adapter with a
                # simulated owner boundary. The owner archive repair itself is
                # covered in Server's existing environment receipt test.
                def owner_repair(repo, operation, target, offline):
                    self.assertEqual((repo, operation, target), (owner, 'prepare_runtimeenv', 'linux'))
                    staged.parent.mkdir(parents=True, exist_ok=True)
                    archive.write_bytes(original)
                    shutil.copyfile(archive, staged)
                    driver.write_json(receipt_path, test)
                with patch.object(driver, '_prepare_server_dependency', side_effect=owner_repair) as prepare:
                    entry = driver.setup_runtime_env('linux', offline=False)
                    prepare.assert_called_once_with(owner, 'prepare_runtimeenv', 'linux', False)
                    self.assertEqual(entry['origin'], 'local-server-test')
                    self.assertFalse(publication.exists())
                    driver.write_json(driver.ROOT/'Setup/linux.json', {'schema': 'cinterforge.craftmaster.setup.v1',
                        'version': driver.VERSION, 'target': 'linux', 'server_runtime_env': entry})
                    self.assertEqual(driver.verified_runtime_env('linux'), archive)
                    prepare.reset_mock()
                    producer.write_text('changed')
                    self.assertEqual(driver.setup_runtime_env('linux', offline=True), entry)
                    prepare.assert_not_called()
                    # The reported Build/receipt mismatch must recover in
                    # Setup; Start stays read-only and rejects the mismatch.
                    archive.write_bytes(b'interrupted generated ZIP')
                    with self.assertRaisesRegex(RuntimeError, 'size/SHA-256 mismatch'):
                        driver.verified_runtime_env('linux')
                    prepare.assert_not_called()
                    self.assertEqual(driver.setup_runtime_env('linux', offline=False), entry)
                    prepare.assert_called_once_with(owner, 'prepare_runtimeenv', 'linux', False)
                # A failed/no-op owner preparation is not a successful Setup.
                staged.write_bytes(b'corrupt stage')
                with patch.object(driver, '_prepare_server_dependency') as prepare:
                    with self.assertRaisesRegex(RuntimeError, 'Build and Stage differ'):
                        driver.setup_runtime_env('linux', offline=False)
                    prepare.assert_called_once()
                # Unsafe paths never reach the repair boundary.
                staged.unlink(); staged.symlink_to(archive)
                with patch.object(driver, '_prepare_server_dependency') as prepare:
                    with self.assertRaisesRegex(RuntimeError, 'Unsafe generated'):
                        driver.setup_runtime_env('linux', offline=False)
                    prepare.assert_not_called()

    def test_runtime_env_published_only_correct_target_and_hash(self):
        from data import CinterForgeJava
        import io, json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); repo = root/'craftmaster'; repo.mkdir()
            for target, native_arch, arch in (('mac', 'aarch64', 'arm64'), ('linux', 'x64', 'x64'), ('win', 'x64', 'x64')):
                with (self.subTest(target=target), patch.object(driver, 'REPO', repo),
                      patch.object(driver, 'BUILDS', root/'Builds'), patch.object(driver, 'native_target', return_value=target),
                      patch.object(CinterForgeJava, 'native_target', return_value=(target, native_arch))):
                    archive, _, publication, doc = self._runtime_fixture(root, target, arch)
                    payload = archive.read_bytes(); archive.unlink()
                    urls = []
                    def response(request, **kwargs):
                        url = request.full_url; urls.append(url)
                        self.assertEqual(request.get_header('User-agent'), 'CinterForgeCraftMaster/0.2')
                        self.assertEqual(request.get_header('Cache-control'), 'no-cache')
                        self.assertEqual(request.get_header('Accept'), '*/*')
                        return io.BytesIO(json.dumps(doc).encode() if url.endswith('/manifest.json') else payload)
                    with patch.object(driver.urllib.request, 'urlopen', side_effect=response):
                        entry = driver.setup_runtime_env(target, offline=False)
                    self.assertEqual(entry['origin'], 'published-beta')
                    self.assertEqual(len(urls), 2)
                    self.assertTrue(urls[1].endswith('/RuntimeEnv.zip'))
                    self.assertNotIn('CinterEnv', ''.join(urls))
                    self.assertTrue(publication.is_file())
                    urls.clear()
                    with patch.object(driver.urllib.request, 'urlopen', side_effect=response):
                        self.assertEqual(driver.setup_runtime_env(target, offline=False), entry)
                    self.assertEqual(len(urls), 1)  # manifest refresh, no archive download
                    with patch.object(driver.urllib.request, 'urlopen', side_effect=AssertionError('offline')):
                        self.assertEqual(driver.setup_runtime_env(target, offline=True), entry)
                        archive.write_bytes(b'bad')
                        with self.assertRaisesRegex(RuntimeError, 'size/SHA-256 mismatch'):
                            driver.setup_runtime_env(target, offline=True)
                    doc['artifacts']['RuntimeEnv']['key'] = 'wrong/path.zip'
                    with self.assertRaisesRegex(RuntimeError, 'publication key'):
                        driver._runtime_env_publication(doc, target, arch)

    def test_runtime_env_cdn_reports_exact_failed_request_and_preserves_bytes(self):
        from data import CinterForgeJava
        from urllib.error import HTTPError
        import io, json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); repo = root/'craftmaster'; repo.mkdir()
            with (patch.object(driver, 'REPO', repo), patch.object(driver, 'BUILDS', root/'Builds'),
                  patch.object(driver, 'native_target', return_value='mac'),
                  patch.object(CinterForgeJava, 'native_target', return_value=('mac', 'arm64'))):
                archive, _, publication, doc = self._runtime_fixture(root, 'mac', 'arm64')
                payload = archive.read_bytes(); archive.unlink()
                manifest_url = driver.SERVER_RUNTIME_CDN + driver.SERVER_RUNTIME_PREFIX + '/Environments/mac/arm64/manifest.json'
                archive_url = driver.SERVER_RUNTIME_CDN + doc['artifacts']['RuntimeEnv']['key']
                for blocked in (manifest_url, archive_url):
                    def response(request, **kwargs):
                        url = request.full_url
                        if url == blocked:
                            raise HTTPError(url, 403, 'Forbidden', {'CF-Ray': 'fixture-ray', 'CF-Mitigated': 'challenge'}, None)
                        return io.BytesIO(json.dumps(doc).encode())
                    with patch.object(driver.urllib.request, 'urlopen', side_effect=response):
                        with self.assertRaises(RuntimeError) as error:
                            driver.setup_runtime_env('mac', offline=False)
                    self.assertIn('HTTP 403: ' + blocked, str(error.exception))
                    self.assertIn('CF-Ray=fixture-ray', str(error.exception))
                    self.assertIn('CF-Mitigated=challenge', str(error.exception))
                    self.assertFalse(publication.exists())
                    self.assertFalse(archive.exists())
                # Interrupted stream bytes are retained, not installed as an archive.
                class Interrupted(io.BytesIO):
                    def read(self, size=-1):
                        if self.tell():
                            raise OSError('interrupted fixture')
                        return super().read(12)
                def broken(request, **kwargs):
                    return io.BytesIO(json.dumps(doc).encode()) if request.full_url == manifest_url else Interrupted(payload)
                with patch.object(driver.urllib.request, 'urlopen', side_effect=broken):
                    with self.assertRaisesRegex(OSError, 'interrupted fixture'):
                        driver.setup_runtime_env('mac', offline=False)
                self.assertTrue(any(p.read_bytes() == payload[:12] for p in archive.parent.glob('RuntimeEnv.zip-*')))
                self.assertFalse(archive.exists())
                self.assertFalse(publication.exists())
                def good(request, **kwargs):
                    return io.BytesIO(json.dumps(doc).encode() if request.full_url == manifest_url else payload)
                with patch.object(driver.urllib.request, 'urlopen', side_effect=good):
                    self.assertEqual(driver.setup_runtime_env('mac', offline=False)['origin'], 'published-beta')
                self.assertEqual(archive.read_bytes(), payload)
                self.assertTrue(publication.is_file())

    def test_runtime_env_skips_delegated_foreign_and_compiler_guest(self):
        with (patch.object(driver, 'native_target', return_value='linux'),
              patch.object(driver, '_runtime_env_arch', side_effect=AssertionError('must not acquire'))):
            self.assertIsNone(driver.setup_runtime_env('win', offline=False))
            with patch.dict(os.environ, {'CINTER_CRAFTMASTER_SKIP_WORLD_SETUP': '1'}):
                self.assertIsNone(driver.setup_runtime_env('linux', offline=False))
            with patch.dict(os.environ, {'CINTER_CRAFTMASTER_REFERENCE_ROOT': '/fixture'}):
                self.assertIsNone(driver.setup_runtime_env('linux', offline=True))

    def test_sdk_freshness_blocks_old_native_build(self):
        from lifecycle import runtime_sdk
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # The ordinary sibling Builds layout needs no Assets override.
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(runtime_sdk.distribution(root/'Builds'),
                                 root/'Builds/Applications/CinterForgeCraftMaster/RuntimeSDK/Stage/RuntimeSDK')
            source = root/'README.md'
            source.write_bytes(b'old')
            with (patch.object(runtime_sdk, 'build_members', return_value={'README.md': b'new'}),
                  patch.object(runtime_sdk, 'release_members', return_value={'README.md': source})):
                with self.assertRaisesRegex(ValueError, 'RuntimeSDK Stage is stale'):
                    runtime_sdk.require_current(root)
                source.write_bytes(b'new')
                self.assertEqual(runtime_sdk.require_current(root), {'README.md': source})
            receipt = root/'Build/linux/receipt.json'
            driver.write_json(receipt, {'schema': 'cinterforge.craftmaster.build.v2'})
            with (patch.object(driver, 'ROOT', root),
                  patch.object(driver, 'validate_setup', return_value={}),
                  patch.object(runtime_sdk, 'build', side_effect=ValueError('ServerSDK Stage is stale'))):
                with self.assertRaisesRegex(ValueError, 'ServerSDK Stage is stale'):
                    driver.build('linux')
                self.assertFalse(receipt.exists())

    def test_missing_java_agent_is_rejected_before_craftmaster_compilation(self):
        from lifecycle import runtime_sdk
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sdk = root/'Stage/ServerSDK'
            sdk.mkdir(parents=True)
            (sdk/'__init__.py').write_bytes(b'')
            (sdk/'Manifest.json').write_text(json.dumps({
                'schema': 'cinterforge.server-sdk.v1',
                'files': {'__init__.py': hashlib.sha256(b'').hexdigest()}}))
            with (patch.dict(os.environ, {'CINTERFORGE_SERVER_SDK_ROOT': str(sdk)}),
                  patch.object(runtime_sdk, 'REPO', root/'CraftMaster')):
                with self.assertRaisesRegex(ValueError, 'Incomplete ServerSDK Stage: .*ChatAgent.java'):
                    runtime_sdk.server_reference(root)
                # Reproduce an internally consistent old Stage plus the new agent.
                (sdk/'Java').mkdir()
                (sdk/'Java/ChatAgent.java').write_text('agent')
                (sdk/'Java/Events.py').write_text('# obsolete parser\n')
                (sdk/'Manifest.json').write_text(json.dumps({
                    'schema': 'cinterforge.server-sdk.v1',
                    'files': {p.relative_to(sdk).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in sdk.rglob('*') if p.is_file() and p.name != 'Manifest.json'}}))
                with self.assertRaisesRegex(ValueError, 'lacks native_chat_event'):
                    runtime_sdk.server_reference(root)

    def test_normal_build_and_stage_use_sealed_sdk_without_manual_stage(self):
        from lifecycle import runtime_sdk
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            builds = root/'Builds'
            # Use the actual owner SDK sources, but no pre-existing RuntimeSDK
            # distribution in this fixture. The Server owner is already staged.
            server = driver.BUILDS/'Applications/CinterForgeServer/ServerSDK/Stage/ServerSDK'
            shutil.copytree(server, builds/'Applications/CinterForgeServer/ServerSDK/Stage/ServerSDK')
            from data.craftu_construct import canonical_lobby
            projects = canonical_lobby(driver.REPO, driver.BUILDS).parent
            with (patch.dict(os.environ, {'CINTERFORGE_PROJECTS_ROOT': str(projects)}),
                  patch.object(driver, 'ROOT', root/'CraftMaster'),
                  patch.object(driver, 'BUILDS', builds),
                  patch.object(driver, 'validate_setup', return_value={}),
                  patch.object(driver.minecraft_data, 'build_data'),
                  patch.object(driver.minecraft_data, 'stage_build_resources',
                               side_effect=RuntimeError('stop before native compiler')) as assemble):
                for target in ('mac', 'linux', 'win'):
                    with self.assertRaisesRegex(RuntimeError, 'stop before native compiler'):
                        driver.build(target)
                artifact = runtime_sdk.artifact(builds)
                self.assertEqual(assemble.call_args.kwargs['runtime_sdk'], artifact)
                members = runtime_sdk.release_members(builds, root=artifact)
                self.assertFalse(runtime_sdk.distribution(builds).exists())
                # Stage may publish the sealed native copy even when standalone
                # Build has subsequently changed. No authored-source reads.
                sealed = root/'sealed'
                shutil.copytree(artifact, sealed)
                shutil.rmtree(artifact)
                with patch.object(runtime_sdk, 'source_members', side_effect=AssertionError('source read during Stage')):
                    runtime_sdk.stage(builds, source=sealed)
                self.assertEqual((runtime_sdk.distribution(builds)/'Manifest.json').read_bytes(),
                                 (sealed/'Manifest.json').read_bytes())
                self.assertGreater(len(members), 20)

    def test_runtime_sdk_stage_cleans_replaced_copy_and_rolls_back(self):
        from lifecycle import runtime_sdk
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sealed = root/'sealed'
            sealed.mkdir()
            def write_release(data):
                (sealed/'README.md').write_bytes(data)
                (sealed/'Manifest.json').write_text(json.dumps({
                    'schema': 'cinterforge.runtime-sdk.v1',
                    'files': {'README.md': hashlib.sha256(data).hexdigest()}}))
            builds = root/'Builds'
            dest = runtime_sdk.distribution(builds)
            write_release(b'first')
            self.assertTrue(runtime_sdk.stage(builds, source=sealed)['changed'])
            write_release(b'second')
            real_replace = os.replace
            def fail_promotion(src, dst):
                if Path(src).name == 'RuntimeSDK' and Path(dst) == dest.absolute():
                    raise OSError('simulated failed SDK promotion')
                return real_replace(src, dst)
            with patch.object(runtime_sdk.os, 'replace', side_effect=fail_promotion):
                with self.assertRaisesRegex(OSError, 'simulated failed SDK promotion'):
                    runtime_sdk.stage(builds, source=sealed)
            self.assertEqual((dest/'README.md').read_bytes(), b'first')
            self.assertTrue(runtime_sdk.stage(builds, source=sealed)['changed'])
            self.assertEqual((dest/'README.md').read_bytes(), b'second')
            self.assertEqual(list(dest.parent.iterdir()), [dest])
            self.assertFalse(runtime_sdk.stage(builds, source=sealed)['changed'])

    def test_restage_retires_old_product_before_cleanup(self):
        from lifecycle import runtime_sdk
        import errno
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root/'native'
            binary.write_bytes(b'new product')
            old = root/'Stage/mac'
            old.mkdir(parents=True)
            (old/'old.txt').write_text('previous product')
            receipt = {'sha256': driver.sha(binary), 'resources': {}, 'converter_linked': True}
            real_rmtree = shutil.rmtree
            attempts = []
            def busy_retired_tree(path, *args, **kwargs):
                if Path(path).parent == old.parent and Path(path) != old:
                    attempts.append(Path(path))
                    raise OSError(errno.ENOTEMPTY, 'simulated Finder interference')
                return real_rmtree(path, *args, **kwargs)
            with (patch.object(driver, 'ROOT', root), patch.object(driver, 'BUILDS', root),
                  patch.object(driver, 'valid_build', return_value=(binary, receipt)),
                  patch.object(driver, 'asset_check'), patch.object(runtime_sdk, 'stage'),
                  patch.object(driver, 'acceptance_root', return_value=root/'Acceptance'),
                  patch.object(driver.shutil, 'rmtree', side_effect=busy_retired_tree),
                  patch.object(driver.time, 'sleep')):
                driver.stage('mac')
            self.assertEqual((old/'bin/native').read_bytes(), b'new product')
            self.assertFalse((old/'old.txt').exists())
            self.assertEqual(len(attempts), 6)
            self.assertTrue((attempts[0]/'Previous/old.txt').is_file())

    def test_failed_build_invalidates_previous_success_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt = root / 'Build/linux/receipt.json'
            driver.write_json(receipt, {'schema': 'cinterforge.craftmaster.build.v2'})
            with (patch.object(driver, 'ROOT', root),
                  patch.object(driver, 'validate_setup', side_effect=RuntimeError('compile prerequisites absent'))):
                with self.assertRaisesRegex(RuntimeError, 'compile prerequisites absent'):
                    driver.build('linux')
                self.assertFalse(receipt.exists())
                with self.assertRaisesRegex(RuntimeError, 'No successful current Build'):
                    driver.stage('linux')
                with self.assertRaisesRegex(RuntimeError, 'No staged application'):
                    driver.validate_staged('linux')

    def test_stage_copies_product_and_test_ignores_authoring_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'Build/linux'
            output.mkdir(parents=True)
            binary = output / 'CinterForgeCraftMaster'
            binary.write_bytes(b'test-native-build')
            receipt = {'schema': 'cinterforge.craftmaster.build.v2',
                       'version': driver.VERSION, 'platform': 'linux',
                       'filename': binary.name, 'converter_linked': True,
                       'sha256': driver.sha(binary), 'bytes': binary.stat().st_size}
            receipt['resources'] = fixture_resources('linux')
            driver.write_json(output / 'receipt.json', receipt)
            with (patch.object(driver, 'ROOT', root), patch.object(driver, 'BUILDS', root),
                  patch.object(driver, 'verify_magic')):
                driver.stage('linux')
                staged_binary, _ = driver.validate_staged('linux')
                self.assertEqual(driver.sha(staged_binary), receipt['sha256'])
                # Test/host only need their staged product, not source or the Build tree.
                build_data = driver.build_runtime_data('linux')
                (build_data / '.DS_Store').write_bytes(b'Finder metadata')
                (build_data / 'unexpected.json').write_text('{}')
                with patch.object(driver.minecraft_data, 'authored_runtime_sources', side_effect=AssertionError('source scan')), \
                     patch.object(driver, 'valid_build', side_effect=AssertionError('Build audit')):
                    self.assertEqual(driver.validate_staged('linux')[0], staged_binary)
                # Extra files were not declared Build inputs and must not enter Stage.
                self.assertFalse((root/'Stage/linux/data/unexpected.json').exists())
                from html.parser import HTMLParser
                from urllib.parse import urlsplit, unquote
                import json
                site = root / 'RuntimeSDK/Distribution/craftu'
                staged_data = root / 'Stage/linux/data'
                self.assertTrue((site / 'index.html').is_file())
                self.assertEqual((site / 'offline-assets.js').read_bytes(),
                                 (staged_data / 'craftu/offline-assets.js').read_bytes())
                self.assertIn("'./java_object_resources/'", (site / 'site.js').read_text())
                self.assertIn("img.src='./'+catalog", (site / 'site.js').read_text())
                for pack in ('java_object_resources', 'java_object_datapack', 'bedrock_craftu_resources'):
                    files = {p.relative_to(staged_data / pack): driver.sha(p)
                             for p in (staged_data / pack).rglob('*') if p.is_file()}
                    self.assertEqual(files, {p.relative_to(site / pack): driver.sha(p)
                                             for p in (site / pack).rglob('*') if p.is_file()})
                catalog = json.loads((site / 'item-artwork.json').read_text())['records']
                for row in catalog.values():
                    self.assertTrue((site / row['texture']).is_file(), row['texture'])
                class Links(HTMLParser):
                    def __init__(self):
                        super().__init__(); self.paths = []
                    def handle_starttag(self, tag, attrs):
                        self.paths.extend(value for key, value in attrs if key in ('src', 'href') and value)
                for page in (staged_data / 'craftu').rglob('*.html'):
                    exported = site / page.relative_to(staged_data / 'craftu')
                    parser = Links(); parser.feed(exported.read_text(encoding='utf-8'))
                    for link in parser.paths:
                        url = urlsplit(link)
                        if url.scheme or url.netloc or not url.path:
                            continue
                        target = (exported.parent / unquote(url.path)).resolve()
                        self.assertTrue(target.is_relative_to(site), link)
                        self.assertTrue(target.exists(), link)
                (site / 'stale-export.txt').write_text('old')
                accepted_path = driver.acceptance_root('linux') / 'acceptance.json'
                accepted = {'schema':'cinterforge.craftmaster.acceptance.v1', 'target':'linux',
                            'version':driver.VERSION, 'binary_sha256':receipt['sha256'],
                            'resources':receipt['resources'], 'result':{'status':'PASS'}}
                driver.write_json(accepted_path, accepted)
                driver.stage('linux')
                self.assertEqual(__import__('json').loads(accepted_path.read_text()), accepted)
                self.assertFalse((site / 'stale-export.txt').exists())
                binary.write_bytes(b'new native build')
                receipt.update(sha256=driver.sha(binary), bytes=binary.stat().st_size)
                driver.write_json(output/'receipt.json', receipt)
                driver.stage('linux')
                self.assertFalse(accepted_path.exists())
                # A staged product remains independently testable after the authoring Build is removed.
                (output / 'receipt.json').unlink()
                self.assertEqual(driver.validate_staged('linux')[0], staged_binary)

    def test_package_requires_native_and_incremental_acceptance_and_exact_stage(self):
        from zipfile import ZipFile
        import stat
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage = root / 'Stage/linux'
            binary = stage / 'bin/CinterForgeCraftMaster'
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'\x7fELF' + b'fixture' * 300)
            binary.chmod(0o755)
            data = stage / 'data'
            data.mkdir()
            (data / 'fixture.json').write_text('{}')
            files = {p.relative_to(stage).as_posix(): driver.sha(p) for p in stage.rglob('*') if p.is_file()}
            driver.write_json(stage / 'manifest.json', {'schema': 'cinterforge.craftmaster.stage.v1',
                'platform': 'linux', 'version': driver.VERSION, 'files': files})
            with patch.object(driver, 'ROOT', root), patch.object(driver, 'validate_staged', return_value=(binary, data)):
                receipt = driver.acceptance_root('linux') / 'acceptance.json'
                with self.assertRaisesRegex(RuntimeError, 'acceptance has not passed'):
                    driver.package('linux')
                accepted = {'schema': 'cinterforge.craftmaster.acceptance.v1', 'target': 'linux',
                            'version': driver.VERSION, 'binary_sha256': driver.sha(binary),
                            'resources': {'fixture.json': files['data/fixture.json']},
                            'result': {'status': 'PASS'}}
                driver.write_json(receipt, accepted)
                with self.assertRaisesRegex(RuntimeError, 'acceptance is stale'):
                    driver.package('linux')
                accepted['result']['incremental'] = {'status': 'PASS'}
                driver.write_json(receipt, accepted)
                # Only declared members are packed. Finder and unrelated files are ignored.
                (stage / 'unlisted').write_text('not part of Stage')
                for folder in (stage, binary.parent, data):
                    (folder / '.DS_Store').write_bytes(b'Finder metadata')
                accepted['resources']['.DS_Store'] = driver.sha(data / '.DS_Store')
                driver.write_json(receipt, accepted)
                result = driver.package('linux')
                (stage / 'unexpected.dll').write_bytes(b'extra')
                (stage / '.DS_Store').unlink()
                (stage / '.DS_Store').symlink_to(binary)
                result = driver.package('linux')
                # Declared linked or changed files still cannot be distributed.
                (data / 'fixture.json').unlink()
                (data / 'fixture.json').symlink_to(binary)
                with self.assertRaisesRegex(RuntimeError, 'unsafe staged package member'):
                    driver.package('linux')
                (data / 'fixture.json').unlink()
                (data / 'fixture.json').write_text('changed')
                with self.assertRaisesRegex(RuntimeError, 'Stage changed during packaging'):
                    driver.package('linux')
                (data / 'fixture.json').write_text('{}')
                result = driver.package('linux')
                archive = root / 'Distribution' / result['filename']
                self.assertEqual(driver.sha(archive), result['sha256'])
                with ZipFile(archive) as package:
                    self.assertEqual(set(package.namelist()), {'CinterForgeCraftMaster/' + name for name in files} | {'CinterForgeCraftMaster/manifest.json'})
                    mode = package.getinfo('CinterForgeCraftMaster/bin/CinterForgeCraftMaster').external_attr >> 16
                    self.assertTrue(mode & stat.S_IXUSR)

    def test_named_deployment_without_construction_content(self):
        from lifecycle import deployment
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage = root/'Stage/linux'
            binary = stage/'bin/CinterForgeCraftMaster'
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'\x7fELF'+b'fixture'*300)
            binary.chmod(0o755)
            data = stage/'data'
            data.mkdir()
            (data/'fixture.json').write_text('{}')
            files = {p.relative_to(stage).as_posix():driver.sha(p) for p in stage.rglob('*') if p.is_file()}
            driver.write_json(stage/'manifest.json', {'schema':'cinterforge.craftmaster.stage.v1',
                'platform':'linux','version':driver.VERSION,'files':files,'build_sha256':driver.sha(binary)})
            with patch.object(driver,'ROOT',root), patch.object(driver,'validate_staged',return_value=(binary,data)), \
                    patch.object(driver,'asset_check'), patch.object(driver,'verify_magic'), \
                    patch.object(driver,'verify_stage_inventory'):
                result = driver.package('linux',deployment=True)
                remote = root/'Remote'; remote.mkdir()
                deployment.extract(root/'Distribution'/result['filename'],remote,lambda _:None)
                _, installed = deployment._stage(remote)
                self.assertFalse((installed/'craftu_construction').exists())
                (installed/'fixture.json').write_text('corrupted')
                with self.assertRaisesRegex(RuntimeError,'Deployed Stage checksum mismatch'):
                    deployment._stage(remote)

    def test_routine_test_runs_fixture_without_source_or_user_world_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage = root/'Stage/linux'; binary = stage/'bin/CinterForgeCraftMaster'
            binary.parent.mkdir(parents=True); binary.write_bytes(b'\x7fELF'+b'x'*2048)
            (stage/'data').mkdir()
            files = {'bin/'+binary.name: driver.sha(binary), 'data/fixture.json': 'f'*64}
            driver.write_json(stage/'manifest.json', {'schema':'cinterforge.craftmaster.stage.v1',
                'platform':'linux','version':driver.VERSION,'files':files})
            results = root/'Acceptance'; results.mkdir()
            def run(*args, **kwargs):
                result = {'status':'PASS'}
                driver.write_json(results/'IncrementalResult.json', result)
                driver.write_json(results/'TestResult.json', {'status':'PASS','incremental':result})
            with patch.object(driver,'ROOT',root), patch.object(driver,'native_target',return_value='linux'), \
                 patch.object(driver,'acceptance_root',return_value=results), \
                 patch.object(driver,'run_command',side_effect=run) as smoke, \
                 patch.object(driver,'valid_build',side_effect=AssertionError('Build audit')), \
                 patch.object(driver,'asset_check',side_effect=AssertionError('resource audit')), \
                 patch.object(driver,'discover_java_worlds',side_effect=AssertionError('user save scan')), \
                 patch.object(Path,'rglob',side_effect=AssertionError('recursive filesystem scan')):
                driver.test('linux')
                smoke.assert_called_once()
                accepted=driver.json.loads((results/'acceptance.json').read_text())
                self.assertEqual(accepted['result']['status'],'PASS')
                self.assertEqual(accepted['resources'],{'fixture.json':'f'*64})

    def test_cross_target_integrity_skip_does_not_erase_valid_native_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt = driver.acceptance_root('win') / 'acceptance.json'
            driver.write_json(receipt, {'existing': 'native test fixture receipt'})
            with patch.object(driver, 'validate_staged', return_value=(root/'bin', root/'data')), patch.object(driver, 'native_target', return_value='mac'):
                driver.test('win')
                self.assertEqual(__import__('json').loads(receipt.read_text()), {'existing': 'native test fixture receipt'})


if __name__ == '__main__':
    unittest.main()


class HostingDispatchTest(unittest.TestCase):
    def test_local_commands_reuse_verified_owner(self):
        binary, data, world = Path('/native/bin'), Path('/native/data'), Path('/saves/Candlewood')
        with (patch.object(driver, 'validate_staged', return_value=(binary, data)) as staged,
              patch.object(driver, 'discover_java_worlds', return_value=[{'name': 'Candlewood'}]) as scan,
              patch.object(driver, 'select_java_world', return_value=(world, ['overworld'], 'Candlewood')) as select,
              patch.object(driver, 'convert_selected_world', return_value={'mcworld': 'world.mcworld', 'viewer': 'map.htm'}) as convert):
            driver.dispatch(['worlds', 'local'])
            scan.assert_called_once_with(binary)
            driver.dispatch(['convert', 'Candlewood'])
            select.assert_called_once_with(binary, 'Candlewood')
            convert.assert_called_once_with(binary, data, world, ['overworld'], 'Candlewood')
            self.assertEqual(staged.call_count, 2)

    def test_java_start_launches_without_runtime_hash_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            world = root / 'saves' / 'Candlewood'; world.mkdir(parents=True)
            binary = root / 'bin'; data = root / 'data'
            server = root / 'Server/Java'; server.mkdir(parents=True)
            jar = server / f'minecraft_server_{driver.minecraft_data.JAVA_VERSION}.jar'
            jar.write_bytes(b'edited local jar')
            runtime = driver.java_runtime._root(server, 'linux', 'x64')
            java = runtime/'Runtime/jdk/bin/java'
            java.parent.mkdir(parents=True); java.write_bytes(b'edited local java')
            driver.minecraft_data.json_write(runtime/'Runtime.json', {'java':'jdk/bin/java','java_sha256':'0'*64})
            with (patch.object(driver, 'ROOT', root), patch.object(driver, 'native_target', return_value='linux'),
                  patch.object(driver, 'staged_paths', return_value=(binary, data)),
                  patch.object(driver, 'validate_staged', side_effect=AssertionError('no stage verification at launch')),
                  patch.object(driver, 'select_java_world', return_value=(world, ['overworld'], 'Candlewood')),
                  patch.object(driver.java_runtime, 'native_target', return_value=('linux', 'x64')),
                  patch.object(driver.java_runtime, 'verify_jdk', side_effect=AssertionError('no JDK verification at launch')),
                  patch.object(driver.minecraft_data, 'digest', side_effect=AssertionError('no runtime hashing')),
                  patch.object(driver.java_runtime, 'provision_jdk') as acquire,
                  patch.object(driver.minecraft_data, '_download') as download,
                  patch.object(driver, 'run_command') as launch):
                driver.dispatch(['start', 'java', 'Candlewood'])
                command = launch.call_args.args[0]
                self.assertEqual(command[2:4], [str(data / 'java_server.py'), 'serve'])
                self.assertEqual(command[command.index('--world')+1], str(world))
                self.assertEqual(command[command.index('--java')+1], str(java))
                self.assertEqual(command[command.index('--server-jar')+1], str(jar))
                self.assertNotIn('--check', command)
                acquire.assert_not_called(); download.assert_not_called()

    def test_native_java_setup_uses_owner_and_reuses_reference_jar(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); java = root / 'jdk/bin/java'
            reference = root / 'reference'; reference.mkdir()
            jar = reference / f'minecraft_server_{driver.minecraft_data.JAVA_VERSION}.jar'
            jar.write_bytes(b'fixture')
            server = root / 'Server/Java'
            driver.minecraft_data.require_java_eula(server, interactive=True, input_fn=lambda _: 'accept')
            def setup_data(*args, **kwargs):
                self.assertEqual(os.environ['CINTER_CRAFTMASTER_JAVA'], str(java))
                return {'java': 'verified'}
            with (patch.object(driver, 'ROOT', root), patch.object(driver, 'native_target', return_value='linux'),
                  patch.object(driver.java_runtime, 'native_target', return_value=('linux', 'x64')),
                  patch.object(driver.java_runtime, 'provision_jdk', return_value=java) as provision,
                  patch.object(driver.minecraft_data, 'setup_data', side_effect=setup_data),
                  patch.object(driver.minecraft_data, 'java_root', return_value=reference),
                  patch.object(driver.minecraft_data, 'SERVER_SHA1', driver.minecraft_data.digest(jar, 'sha1')),
                  patch.object(driver.minecraft_data, '_download') as download,
                  patch.dict(os.environ, {'CINTER_CRAFTMASTER_JAVA': 'previous'})):
                _, result = driver.setup_minecraft_data('linux', offline=False)
                self.assertEqual(result, {'java': 'verified'})
                self.assertEqual(os.environ['CINTER_CRAFTMASTER_JAVA'], 'previous')
                self.assertEqual((server/jar.name).read_bytes(), jar.read_bytes())
                provision.assert_called_once_with(server, 'linux', 'x64', driver.minecraft_data, execute=True)
                download.assert_not_called()

    def test_unfinished_modes_fail_before_touching_world(self):
        with patch.object(driver, 'validate_staged') as staged:
            with self.assertRaisesRegex(RuntimeError, 'Standalone Bedrock hosting'):
                driver.dispatch(['start', 'bedrock', 'Candlewood', '--pack', 'Pack'])
            with self.assertRaisesRegex(RuntimeError, 'Explicit Java datapack selection'):
                driver.dispatch(['start', 'java', 'Candlewood', '--pack', 'Pack'])
            staged.assert_not_called()

    def test_bedrock_start_dispatch_and_existing_conversion_selection(self):
        from types import SimpleNamespace
        with patch.object(driver, 'start_bedrock_world') as launch:
            driver.dispatch(['start', 'bedrock', 'Candlewood'])
            launch.assert_called_once_with('Candlewood')
        native = {'name': 'Candlewood', 'folder': 'Native', 'path': '/saves/Native', 'root': '/saves'}
        manager = SimpleNamespace(list_worlds=lambda: {'worlds': [native]})
        with patch.object(driver, 'select_java_world') as java:
            self.assertEqual(driver.select_bedrock_source(manager, 'Candlewood', Path('/bin'), Path('/data')), native)
            java.assert_not_called()
        with tempfile.TemporaryDirectory() as temp:
            world = Path(temp) / 'Candlewood'
            archive = world / 'CinterForge/Worlds/Candlewood/Candlewood.mcworld'
            archive.parent.mkdir(parents=True); archive.touch()
            manager.list_worlds = lambda: {'worlds': []}
            with (patch.object(driver, 'select_java_world', return_value=(world, ['overworld'], 'Candlewood')),
                  patch.object(driver, 'verify_converted_world', side_effect=AssertionError('Playback must not validate Atlas')) as verify,
                  patch.object(driver, 'convert_selected_world') as convert,
                  patch.object(driver, 'install_converted_bedrock_world', return_value=world/'CinterForge/Bedrock/Candlewood') as install):
                record = driver.select_bedrock_source(manager, 'Candlewood', Path('/bin'), Path('/data'))
                verify.assert_not_called(); convert.assert_not_called()
                install.assert_called_once_with(archive, 'Candlewood')
                self.assertEqual(record['folder'], 'Candlewood')

    def test_standalone_archive_rejects_aliases_and_paths(self):
        from zipfile import ZipFile
        import io
        for names in (['a', 'A'], ['../outside'], ['a//b'], ['C:/absolute'], ['a\\b'], ['dir/']):
            buffer = io.BytesIO()
            with ZipFile(buffer, 'w') as archive:
                for name in names:
                    archive.writestr(name, b'fixture')
            with ZipFile(buffer) as archive:
                with self.assertRaisesRegex(RuntimeError, 'Unsafe standalone deployment member'):
                    driver._deployment_members(archive)


    def test_linux_standalone_archive_retains_case_distinct_names_but_rejects_unsafe_members(self):
        import io
        from zipfile import ZipFile, ZipInfo
        names = ('python/share/terminfo/2/2621A', 'python/share/terminfo/2/2621a')
        buffer = io.BytesIO()
        with ZipFile(buffer, 'w') as archive:
            for name in names:
                archive.writestr(name, name.encode())
        with ZipFile(buffer) as archive:
            self.assertEqual(tuple(driver._deployment_members(archive, case_sensitive=True)), names)
            with self.assertRaisesRegex(RuntimeError, 'Unsafe standalone deployment member'):
                driver._deployment_members(archive)
        for name in ('../outside', 'a//b', 'C:/absolute', 'a\\b', 'dir/'):
            buffer = io.BytesIO()
            with ZipFile(buffer, 'w') as archive:
                archive.writestr(name, b'unsafe')
            with ZipFile(buffer) as archive:
                with self.assertRaisesRegex(RuntimeError, 'Unsafe standalone deployment member'):
                    driver._deployment_members(archive, case_sensitive=True)
        buffer = io.BytesIO()
        with ZipFile(buffer, 'w') as archive:
            archive.writestr(names[0], b'first')
            with self.assertWarns(UserWarning):
                archive.writestr(names[0], b'duplicate')
        with ZipFile(buffer) as archive:
            with self.assertRaisesRegex(RuntimeError, 'Unsafe standalone deployment member'):
                driver._deployment_members(archive, case_sensitive=True)
        buffer = io.BytesIO()
        with ZipFile(buffer, 'w') as archive:
            info = ZipInfo('python/share/terminfo/2/2621a')
            info.create_system = 3
            info.external_attr = 0o120777 << 16
            archive.writestr(info, b'../outside')
        with ZipFile(buffer) as archive:
            with self.assertRaisesRegex(RuntimeError, 'Unsafe standalone deployment member'):
                driver._deployment_members(archive, case_sensitive=True)


class HostedRuntimeTest(unittest.TestCase):
    def test_runtime_extraction_preserves_exact_files_and_modes(self):
        import hashlib
        import json
        from zipfile import ZipFile, ZipInfo
        for target, arch in (('mac', 'arm64'), ('linux', 'x64'), ('win', 'x64')):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                archive = root / 'RuntimeEnv.zip'
                data = b'fixture launcher bytes'
                member = 'python/python.exe' if target == 'win' else 'python/bin/cinter-python'
                library = 'python/lib/fixture.dat'
                metadata = ('python/.DS_Store', 'python/lib/.DS_Store')
                payloads = {member: data, library: b'fixture library bytes',
                            **{name: b'original Finder metadata' for name in metadata}}
                # Only exercise distinct Linux paths on a case-sensitive test
                # filesystem. The archive-only test covers other hosts too.
                probe = root / 'CaseProbe'
                probe.touch()
                case_sensitive = not (root / 'caseprobe').exists()
                probe.unlink()
                linux_names = ()
                if target == 'linux' and case_sensitive:
                    linux_names = ('python/share/terminfo/2/2621A', 'python/share/terminfo/2/2621a')
                    payloads.update({name: name.encode() for name in linux_names})
                manifest = {'schema': 'cinterforge.python-environment.candidate.v1',
                            'version': driver.SERVER_RUNTIME_VERSION, 'profile': 'RuntimeEnv',
                            'inputs': {'platform': target, 'arch': arch},
                            'files': {name: {'sha256': hashlib.sha256(payload).hexdigest(),
                                             'size': len(payload), 'mode': 0o755 if name == member else 0o644}
                                      for name, payload in payloads.items()}}
                def seal():
                    with ZipFile(archive, 'w') as package:
                        for name, payload in payloads.items():
                            info = ZipInfo(name); info.create_system = 3
                            info.external_attr = (0o100000 | manifest['files'][name]['mode']) << 16
                            package.writestr(info, payload)
                        package.writestr('manifest.json', json.dumps(manifest))
                    return {'schema': 'cinterforge.python-environment.test.v1', 'version': driver.SERVER_RUNTIME_VERSION,
                            'platform': target, 'arch': arch, 'profile': 'RuntimeEnv',
                            'archive_sha256': driver.sha(archive), 'bytes': archive.stat().st_size,
                            'scope': 'relocated environment execution', 'result': 'pass',
                            'standalone_endstone_accepted': False, 'native_status': {'limitations': []},
                            'passed_probes': ['fixture'], 'test_producer_sha256': 'a' * 64}
                test = seal()
                with (patch.object(driver, '_runtime_env_arch', return_value=arch),
                      patch.object(driver, 'read_setup_receipt', return_value={'server_runtime_env': {'test': test}}),
                      patch.object(driver, 'ROOT', root/'Builds/Applications/CinterForgeCraftMaster')):
                    scratch = root/'extracted'; scratch.mkdir()
                    result = driver.extract_host_runtime(archive, target, scratch)
                    self.assertEqual(result.read_bytes(), data)
                    self.assertEqual((scratch/library).read_bytes(), payloads[library])
                    for name in linux_names:
                        self.assertEqual((scratch/name).read_bytes(), payloads[name])
                    for name in metadata:
                        self.assertFalse((scratch/name).exists())
                    if os.name != 'nt':
                        self.assertEqual(result.stat().st_mode & 0o777, 0o755)
                    original_extract = driver.extract_host_runtime
                    def finder_during_extract(path, host, pending):
                        result = original_extract(path, host, pending)
                        for name in metadata:
                            (pending/name).write_bytes(b'Finder rewrote during extraction')
                        return result
                    with patch.object(driver, 'extract_host_runtime', side_effect=finder_during_extract):
                        cached = driver.cached_host_runtime(archive, target)
                    cache = driver.ROOT/'Intermediates/HostedRuntime'/target/arch/test['archive_sha256']
                    for name in linux_names:
                        self.assertEqual((cache/name).read_bytes(), payloads[name])
                    (cache/'.DS_Store').write_bytes(b'Unlisted Finder metadata')
                    (cache/metadata[0]).unlink()
                    (cache/metadata[1]).write_bytes(b'Finder modified on restart')
                    with patch.object(driver, 'extract_host_runtime', side_effect=AssertionError('must reuse')):
                        self.assertEqual(driver.cached_host_runtime(archive, target), cached)
                    self.assertEqual(cached.read_bytes(), data)
                    cached.write_bytes(b'corrupt')
                    self.assertEqual(driver.cached_host_runtime(archive, target), cached)
                    self.assertEqual(cached.read_bytes(), data)
                    self.assertEqual(len(list(cache.parent.glob('*-rejected-*'))), 1)
                    if os.name != 'nt':
                        (cache/metadata[1]).symlink_to(scratch/library)
                        self.assertEqual(driver.cached_host_runtime(archive, target), cached)
                        self.assertFalse((cache/metadata[1]).exists())
                        self.assertEqual((scratch/library).read_bytes(), payloads[library])
                        self.assertEqual(len(list(cache.parent.glob('*-rejected-*'))), 2)
                    manifest['files'][metadata[1]]['sha256'] = '0' * 64
                    test.update(seal())
                    with self.assertRaisesRegex(RuntimeError, 'archive metadata SHA mismatch'):
                        driver.extract_host_runtime(archive, target, root/'bad-metadata')
                    with self.assertRaisesRegex(RuntimeError, 'archive metadata SHA mismatch'):
                        driver.cached_host_runtime(archive, target)
                    manifest['files'][metadata[1]]['sha256'] = hashlib.sha256(payloads[metadata[1]]).hexdigest()
                    manifest['files'][member]['sha256'] = '0' * 64
                    test.update(seal())
                    with self.assertRaisesRegex(RuntimeError, 'member SHA mismatch'):
                        driver.extract_host_runtime(archive, target, root/'bad')

    def test_hosted_atlas_uses_actual_source_not_matching_title(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            saves = root/'saves'; world = saves/'Java name'; world.mkdir(parents=True)
            (world/'level.dat').touch()
            converted = world/'CinterForge/Bedrock/Export'; converted.mkdir(parents=True)
            scratch = root/'scratch'; scratch.mkdir()
            with patch.object(driver, 'java_saves_root', return_value=saves):
                self.assertEqual(driver.hosted_atlas_source({'path': str(converted)}, scratch),
                                 (world/'CinterForge', 'Java name', 'Export'))
                unrelated = root/'native/Export'; unrelated.mkdir(parents=True)
                self.assertEqual(driver.hosted_atlas_source({'path': str(unrelated)}, scratch),
                                 (scratch/'NoAtlas', 'Export', 'Export'))

    def test_hosted_atlas_real_http_and_readonly_metadata(self):
        import http.client
        import json
        import socket
        from data.preview import TestPreview
        from lifecycle.world_artifacts import viewer_html
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve(); name = 'World'
            world = root/'Worlds'/name; world.mkdir(parents=True)
            html = viewer_html(name)
            (world/'World.htm').write_text(html, encoding='utf-8')
            (world/'World.pff').write_bytes(b'packed range fixture')
            thumbnail = (driver.REPO/'docs/images/atlas-village.png').read_bytes()
            (world/'World.png').write_bytes(thumbnail)
            maps = root/'Maps'/name; maps.mkdir(parents=True)
            uuid = '00000000-0000-0000-0000-000000000001'
            (maps/'MapPlayers.json').write_text(json.dumps({'players': [{'uuid':uuid}]}))
            with TestPreview(root, name, name, browser=False, hosted=True,
                             hosted_name='Candlewood & <Friends>', hosted_edition='java') as preview:
                preview.complete()
                self.assertEqual(preview.server.server_address[0], '0.0.0.0')
                conn = http.client.HTTPConnection('127.0.0.1', preview.server.server_port, timeout=5)
                def get(path, headers=None):
                    conn.request('GET', path, headers=headers or {})
                    response = conn.getresponse(); return response.status, response.read()
                status, report = get('/')
                self.assertEqual(status, 200)
                self.assertIn(b'<h1>CinterForge CraftMaster</h1>', report)
                self.assertIn(b'id="worlds"', report)
                self.assertIn(b'class="admin-panel"', report)
                self.assertIn(b'class="status-bar"', report)
                self.assertNotIn(b'Java Worlds</h2>', report)
                self.assertNotIn(b'Bedrock Worlds</h2>', report)
                self.assertIn(b'Current World', report)
                self.assertIn(b'data-hosted', report)
                self.assertIn(b'cf-world-grid', report)
                self.assertNotIn(str(root).encode(), report)
                assets = driver.REPO/'data/BedrockReport'
                self.assertEqual(get('/css/card-frames.css'), (200, (assets/'css/card-frames.css').read_bytes()))
                self.assertEqual(get('/cards/WorldCard.png'), (200, (assets/'cards/WorldCard.png').read_bytes()))
                self.assertEqual(get('/client/minecraft/CinterForgeBedrockReport.js'),
                                 (200, (assets/'client/minecraft/CinterForgeBedrockReport.js').read_bytes()))
                status, raw = get('/api/bedrock/report')
                self.assertEqual(status, 200)
                inventory = json.loads(raw)
                self.assertEqual(inventory['current_world'], 'Candlewood & <Friends>')
                self.assertEqual(inventory['worlds'], [])
                self.assertEqual(len(inventory['java_worlds']), 1)
                self.assertEqual(inventory['java_worlds'][0]['atlas_url'], '/World')
                self.assertTrue(inventory['java_worlds'][0]['thumbnail'])
                self.assertNotIn(str(root).encode(), raw)
                conn.request('GET', '/api/bedrock/world/icon?id=hosted')
                response = conn.getresponse()
                self.assertEqual(response.status, 302)
                self.assertEqual(response.getheader('Location'), '/Worlds/World/World.png'); response.read()
                self.assertEqual(get('/api/bedrock/world/icon?id=other')[0], 404)
                self.assertEqual(get('/api/bedrock/world/download?id=hosted')[0], 404)
                conn.request('POST', '/api/bedrock/stop', '{}')
                response = conn.getresponse(); self.assertEqual(response.status, 405); response.read()
                self.assertEqual(get('/Worlds/World/World.png'), (200, thumbnail))
                conn.request('GET', '/World')
                response = conn.getresponse()
                self.assertEqual(response.status, 302)
                self.assertEqual(response.getheader('Location'), '/Worlds/World/World.htm')
                response.read()
                self.assertEqual(get('/Worlds/World/World.htm'), (200, html.encode()))
                self.assertEqual(get('/Worlds/World/World.pff', {'Range': 'bytes=0-5'}), (206, b'packed'))
                self.assertEqual(json.loads(get('/Maps/World/MapCapabilities.json')[1]), {'editable': False})
                self.assertEqual(json.loads(get('/Maps/World/MapPlayers.json')[1])['players'][0]['number'], 1)
                self.assertEqual(get('/Maps/World/Profiles/'+uuid+'.json')[0], 404)
                self.assertFalse((maps/'Profiles').exists())
                self.assertFalse((maps/'MapAnnotations.json').exists())
                self.assertEqual(get('/Maps/Other/MapPlayers.json')[0], 404)
                port = preview.server.server_port
                with patch('data.preview.socket.gethostname', return_value='HOPE-BUILDER.local'):
                    for host in ('localhost', '127.0.0.1', 'HOPE-BUILDER', 'HOPE-BUILDER.local'):
                        self.assertEqual(get('/', {'Host': f'{host}:{port}'})[0], 200)
                    for host in ('untrusted.example', 'HOPE-BUILDER.local.untrusted.example', '192.0.2.1'):
                        self.assertEqual(get('/', {'Host': f'{host}:{port}'})[0], 403)
                self.assertEqual(get('/', {'Host': f'localhost:{port + 1}'})[0], 403)
                conn.request('POST', '/Maps/World/MapAnnotations.json', '{}')
                response = conn.getresponse(); self.assertEqual(response.status, 405); response.read(); conn.close()
                # Exercise an actual non-loopback socket where the test host has a LAN route.
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                        probe.connect(('224.0.2.60', 4445))
                        address = probe.getsockname()[0]
                except OSError:
                    address = None
                if address and not address.startswith('127.') and address != '0.0.0.0':
                    with self.subTest(lan=address):
                        conn = http.client.HTTPConnection(address, port, timeout=5)
                        report = get('/')[1]
                        self.assertIn(b'cf-world-grid', report)
                        self.assertEqual(json.loads(get('/api/bedrock/report')[1])['current_world'], 'Candlewood & <Friends>')
                        self.assertEqual(get('/Worlds/World/World.pff', {'Range': 'bytes=0-5'}), (206, b'packed'))
                        self.assertEqual(get('/', {'Host': f'untrusted.example:{port}'})[0], 403)
                        self.assertEqual(get('/Maps/Other/MapPlayers.json')[0], 404)
                        conn.request('POST', '/Maps/World/MapAnnotations.json', '{}')
                        response = conn.getresponse(); self.assertEqual(response.status, 405); response.read(); conn.close()
            self.assertFalse((maps/'MapAnnotations.json').exists())
            self.assertFalse(preview.thread.is_alive())
            with TestPreview(root, name, name, browser=False) as preview:
                self.assertEqual(preview.server.server_address[0], '127.0.0.1')
                conn = http.client.HTTPConnection('127.0.0.1', preview.server.server_port, timeout=5)
                self.assertIn(b'CraftMaster Test Preview', get('/')[1]); conn.close()
            # A native Bedrock world without a completed map remains visible
            # in the report, but no fabricated link or thumbnail is offered.
            with TestPreview(root, 'Native', 'Native', browser=False, hosted=True,
                             hosted_name='Native Bedrock') as preview:
                conn = http.client.HTTPConnection('127.0.0.1', preview.server.server_port, timeout=5)
                status, report = get('/')
                self.assertEqual(status, 200)
                self.assertIn(b'data-hosted', report)
                inventory = json.loads(get('/api/bedrock/report')[1])
                self.assertEqual(inventory['current_world'], 'Native Bedrock')
                self.assertEqual(inventory['java_worlds'], [])
                self.assertFalse(inventory['worlds'][0]['atlas_ready'])
                self.assertFalse(inventory['worlds'][0]['thumbnail'])
                self.assertIsNone(inventory['worlds'][0]['atlas_url'])
                self.assertEqual(get('/Native')[0], 404); conn.close()

    def test_hosted_report_all_worlds_and_scoped_atlases(self):
        import http.client
        import json
        from types import SimpleNamespace
        from data.preview import TestPreview
        from lifecycle.world_artifacts import viewer_html
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            saves = root / 'saves'; saves.mkdir()
            image = (driver.REPO/'docs/images/atlas-village.png').read_bytes()
            def java(name, export=None):
                save = saves / name; save.mkdir(); (save/'level.dat').touch()
                (save/'icon.png').write_bytes(image)
                if export:
                    data = save/'CinterForge'; final = data/'Worlds'/export; final.mkdir(parents=True)
                    (final/(export+'.htm')).write_text(viewer_html(export, folder=name))
                    (final/(export+'.pff')).write_bytes(name.encode())
                    (final/(export+'.png')).write_bytes(image)
                    maps = data/'Maps'/name; maps.mkdir(parents=True)
                    (maps/'MapPlayers.json').write_text('{"players":[]}')
                return save
            current = java('First (Same)', 'Same')
            second = java('Second (Same)', 'Same')
            third = java('Unconverted')
            bedrock = root/'bedrock'/'opaque'; bedrock.mkdir(parents=True)
            (bedrock/'level.dat').touch(); (bedrock/'db').mkdir(); (bedrock/'world_icon.png').write_bytes(image)
            converted = current/'CinterForge/Bedrock/Same'; converted.mkdir(parents=True)
            source = {'name':'Same', 'path':str(converted)}
            manager = SimpleNamespace(list_worlds=lambda: {'worlds':[{'name':'Native save','path':str(bedrock)}]})
            binary = root/'CraftMaster'
            def native(command, **kwargs):
                if command[1] == 'worlds':
                    return json.dumps({'worlds':[{'name':p.name,'path':str(p)} for p in (current,second,third)]})
                self.assertEqual(command[1:3], ['export-name','--world-folder'])
                return 'Unconverted' if command[3] == third.name else 'Same'
            with patch.object(driver, 'java_saves_root', return_value=saves), patch.object(driver.subprocess,'check_output',side_effect=native):
                atlas_root, folder, export = driver.hosted_atlas_source(source, root)
                catalog = driver.hosted_world_catalog(binary,manager,source,atlas_root)
            self.assertEqual(len(catalog['worlds']),4)
            self.assertEqual(sum(r['current'] for r in catalog['worlds']),1)
            with TestPreview(atlas_root,folder,export,browser=False,hosted=True,hosted_name='Same',hosted_edition='java',hosted_catalog=catalog) as preview:
                preview.complete()
                conn = http.client.HTTPConnection('127.0.0.1', preview.server.server_port, timeout=5)
                def request(path, method='GET', headers=None):
                    conn.request(method,path,headers=headers or {})
                    response=conn.getresponse(); return response.status,response.read()
                status, raw = request('/api/bedrock/report'); self.assertEqual(status,200)
                self.assertNotIn(str(root).encode(), raw)
                report=json.loads(raw); self.assertEqual(len(report['java_worlds']),3); self.assertEqual(len(report['worlds']),1)
                rows=report['java_worlds']+report['worlds']
                self.assertEqual(sum(r['current'] for r in rows),1)
                other=next(r for r in rows if r['command_name']=='Same' and not r['current'])
                no_map=next(r for r in rows if r['command_name']=='Unconverted')
                native_row=report['worlds'][0]
                self.assertFalse(no_map['atlas_ready']); self.assertFalse(native_row['atlas_ready'])
                for row in (no_map,native_row):
                    self.assertEqual(request('/api/bedrock/world/icon?id='+row['id']),(200,image))
                prefix='/atlas/'+other['id']
                # Distinguish the generated Atlas from the original Minecraft icon.
                map_thumb=second/'CinterForge/Worlds/Same/Same.png'
                new_image=(driver.REPO/'data/BedrockReport/cards/WorldCard.png').read_bytes()
                self.assertNotEqual(image,new_image)
                map_thumb.write_bytes(new_image)
                conn.request('GET','/api/bedrock/world/icon?id='+other['id'])
                response=conn.getresponse()
                self.assertEqual(response.status,302)
                self.assertEqual(response.getheader('Cache-Control'),'no-store')
                location=response.getheader('Location');response.read()
                self.assertEqual(location,prefix+'/Worlds/Same/Same.png')
                self.assertEqual(request(location),(200,new_image))
                map_thumb.write_bytes(image)
                self.assertEqual(request(location),(200,image))
                map_thumb.unlink()
                self.assertEqual(request('/api/bedrock/world/icon?id='+other['id']),(200,image))
                self.assertEqual(other['atlas_url'],prefix+'/Worlds/Same/Same.htm')
                self.assertEqual(request(other['atlas_url']),(200,viewer_html('Same',folder=second.name).encode()))
                self.assertEqual(request(prefix+'/Worlds/Same/Same.pff'),(200,second.name.encode()))
                self.assertEqual(request(prefix+'/Worlds/Same/Same.pff',headers={'Range':'bytes=0-5'}),(206,b'Second'))
                self.assertEqual(request('/Worlds/Same/Same.pff'),(200,current.name.encode()))
                capability=prefix+'/Maps/Second%20%28Same%29/MapCapabilities.json'
                self.assertEqual(request(capability),(200,b'{"editable":false}'))
                self.assertEqual(request(prefix+'/Maps/First%20%28Same%29/MapPlayers.json')[0],404)
                self.assertEqual(request(prefix+'/Worlds/Same/../../level.dat')[0],404)
                self.assertEqual(request('/atlas/'+no_map['id']+'/Worlds/Same/Same.htm')[0],404)
                self.assertEqual(request(prefix+'/api/bedrock/report')[0],404)
                self.assertEqual(request(capability,'POST')[0],405)
                self.assertEqual(request('/api/bedrock/world/download?id='+other['id'])[0],404)
                conn.close()
            self.assertFalse((third/'CinterForge').exists())


def test_published_standalone_host_without_owner_checkout(tmp_path, monkeypatch):
    """Transport/packaging fixture only, not native Endstone acceptance."""
    import hashlib, io, json
    from zipfile import ZipFile, ZipInfo
    from types import SimpleNamespace
    from data.CinterForgeBedrockAccess import BDS_ARCHIVE_SHA256, authored_essentials_roots
    authored_data = driver.REPO / 'data'
    authored_packs = authored_essentials_roots(authored_data, driver.BUILDS)
    repo = tmp_path / 'craftmaster'; repo.mkdir()
    builds = tmp_path / 'Builds'; builds.mkdir()
    monkeypatch.setattr(driver, 'REPO', repo)
    monkeypatch.setattr(driver, 'BUILDS', builds)
    monkeypatch.setattr(driver, 'ROOT', builds / 'Applications/CinterForgeCraftMaster')
    monkeypatch.setattr(driver, '_runtime_env_arch', lambda target: 'arm64' if target == 'mac' else 'x64')
    for host in ('mac', 'linux', 'win'):
        target = 'win' if host == 'win' else 'linux'
        arch = driver._runtime_env_arch(host)
        def digest(data): return hashlib.sha256(data).hexdigest()
        deployment = {'endstone_cinterforge_runtime-0.1.0-py3-none-any.whl': b'wheel fixture',
                      'prepare.py': b'prepare', 'terminal_mount.py': b'mount', 'CinterForgeBedrockAccess.py': b'access',
                      **{name + '/manifest.json': (source / 'manifest.json').read_bytes() for name, source in authored_packs.items()}}
        pins = {'endstone_and_mediaplayer': {target: ['platform', 'a'*64, 'provider', 'b'*64, 'plugin']},
                'sdk_archive': ['sdk', 'c'*64], 'endweave': {target: ['wheel', 'e'*64]}, 'bds_archive_sha256': BDS_ARCHIVE_SHA256}
        manifest = {'schema':'cinterforge.runtime.deployment.v1','version':'0.1.0','bds':'1.26.65.1',
                    'endstone':'0.11.17.dev128','mediaplayer':'2.3.1','endweave':'0.7.0','sdk':'0.1.0','provider_pins':pins,
                    'files':{name:digest(data) for name,data in deployment.items()}}
        buffer = io.BytesIO()
        with ZipFile(buffer,'w') as z:
            for name,data in deployment.items(): z.writestr(name,data)
            z.writestr('manifest.json',json.dumps(manifest))
        provider = {('endstone_mediaplayer.dll' if target=='win' else 'endstone_mediaplayer.so'): b'plugin',
                    ('python/python.exe' if target=='win' else 'python/bin/python3'): b'python',
                    'site/endstone.py': b'fixture',
                    'site/endweave/__init__.py': b'fixture',
                    'site/endweave/_pipeline'+('.pyd' if target=='win' else '.so'): b'fixture',
                    'site/endstone_endweave-0.7.0.dist-info/METADATA': b'fixture',
                    'site/endstone_endweave-0.7.0.dist-info/entry_points.txt': b'fixture'}
        if host == 'mac':
            # Real legacy producer receipt included nested Finder sidecars.
            provider.update({'python/.DS_Store': b'producer metadata',
                             'python/lib/.DS_Store': b'other producer metadata'})
        meta = {'schema':'cinterforge.terminal.bedrock-display.v1','target':target,'endstone':'0.11.17.dev128',
                'mediaplayer':'2.3.1','endstone_artifact_sha256':'a'*64,'wheel_sha256':'f'*64,'provider_sha256':'b'*64,'sdk_sha256':'c'*64,
                'endweave':'0.7.0','endweave_wheel_sha256':'e'*64,
                'files':{name:digest(data) for name,data in provider.items()}}
        payload = {'deployment.zip':buffer.getvalue(),'launch.py':b'launcher',
                   'provider/receipt.json':json.dumps(meta).encode(),
                   **{'provider/'+name:data for name,data in provider.items()}}
        if host == 'mac':
            payload.update({'guest/'+name: name.encode() for name in ('run-mac-bds.sh','CinterBDSVM','CinterBDSNetRelay',
                            'cinter-bds-kernel','cinter-bds-initrd.img','cinter-bds-cmdline',
                            'GuestRuntime/glibc-x86_64/ld-linux-x86-64.so.2','GuestRuntime/cinter-nethernet-probe')})
        fields = driver._hosting_fields(host,arch)
        files = {name:{'sha256':digest(data),'size':len(data),'mode':0o755 if name.startswith('guest/') else 0o644}
                 for name,data in payload.items()}
        def package(data, records):
            result = io.BytesIO()
            with ZipFile(result,'w') as z:
                for name,content in data.items():
                    info = ZipInfo(name); info.create_system = 3; info.external_attr = (0o100000 | records[name]['mode']) << 16
                    z.writestr(info,content)
                z.writestr('manifest.json',json.dumps({**fields,'files':records}))
            return result.getvalue()
        binary = package(payload, files)
        entry = {'sha256':digest(binary),'bytes':len(binary),
                 'key':f'{driver.SERVER_RUNTIME_PREFIX}/Bedrock/{host}/{arch}/{digest(binary)}/{driver.HOSTING_NAME}'}
        doc = {**fields,'artifact':entry}
        if host == 'mac':
            # The archive digest can be valid while an individual declared
            # metadata digest is not. Reject before projecting the inventory.
            import pytest
            bad_files = {**files, 'provider/python/.DS_Store': {
                **files['provider/python/.DS_Store'], 'sha256': '0'*64}}
            bad_binary = package(payload, bad_files)
            bad_archive = builds / 'bad-hosting.zip'; bad_archive.write_bytes(bad_binary)
            with pytest.raises(RuntimeError, match='archive metadata SHA mismatch'):
                driver._hosting_archive(bad_archive, host, arch,
                    {'sha256': digest(bad_binary), 'bytes': len(bad_binary)})
        urls = []
        def fetch(request, **kwargs):
            urls.append(request.full_url)
            assert request.get_header('User-agent') == 'CinterForgeCraftMaster/0.2'
            return io.BytesIO(json.dumps(doc).encode() if request.full_url.endswith('/manifest.json') else binary)
        monkeypatch.setattr(driver.urllib.request,'urlopen',fetch)
        # Simulate Finder touching the newly extracted cache before its first
        # verification, just as on HOPE-BUILDER. The guest copy must not ship it.
        verify = driver._hosting_tree
        def verify_with_finder(root, records):
            if host == 'mac' and root.name.startswith('extracted-pending-'):
                (root/'.DS_Store').write_bytes(b'Finder metadata')
                (root/'guest'/'.DS_Store').write_bytes(b'Finder metadata')
                assert not (root/'provider/python/.DS_Store').exists()
                assert not (root/'provider/python/lib/.DS_Store').exists()
                (root/'provider/python/lib').mkdir(exist_ok=True)
                (root/'provider/python/lib/.DS_Store').write_bytes(b'Finder changed archived metadata')
            verify(root, records)
        with patch.object(driver, '_hosting_tree', side_effect=verify_with_finder):
            saved = driver.setup_standalone_host(host,offline=False)
        assert len(urls)==2 and saved['artifact']==entry
        driver.write_json(driver.ROOT/'Setup'/f'{host}.json',{'schema':'cinterforge.craftmaster.setup.v1',
                         'version':driver.VERSION,'target':host,'server_bedrock_hosting':saved})
        urls.clear()
        assert driver.setup_standalone_host(host,offline=False)==saved
        assert len(urls)==1
        monkeypatch.setattr(driver.urllib.request,'urlopen',lambda *a,**k: (_ for _ in ()).throw(AssertionError('offline')))
        assert driver.setup_standalone_host(host,offline=True)==saved
        scratch = tmp_path / ('start-'+host); scratch.mkdir()
        deployed, source, launcher, evidence = driver.prepare_standalone_inputs(SimpleNamespace(platform=host,target=target),scratch)
        assert launcher.read_bytes()==b'launcher' and evidence['origin']=='published-beta'
        assert (deployed/'prepare.py').read_bytes()==b'prepare'
        assert (source/'site/endstone.py').read_bytes()==b'fixture'
        # Installed desktop must use its sealed resource closure, with neither
        # a developer source checkout nor a Setup receipt in writable state.
        resources = tmp_path / ('application-'+host) / 'Builds'
        server = resources / 'CinterForgeServer'
        candidate = server/'Staged/0.1.0/CinterForgeRuntime-0.1.0.zip'
        candidate.parent.mkdir(parents=True); candidate.write_bytes(payload['deployment.zip'])
        launch = server/'ServerSDK/Stage/ServerSDK/Bedrock/Display/launch.py'
        launch.parent.mkdir(parents=True); launch.write_bytes(payload['launch.py'])
        installed_provider = server/'Dependencies/BedrockDisplay'/target
        for name,data in payload.items():
            if name.startswith('provider/'):
                path = installed_provider/name.removeprefix('provider/')
                path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(data)
        installed_scratch = tmp_path/('installed-start-'+host); installed_scratch.mkdir()
        with patch.object(driver, 'INSTALLED_SERVERS', tmp_path/'Servers'), \
             patch.object(driver, 'INSTALLED_RESOURCES', resources), \
             patch.object(driver, 'read_setup_receipt', side_effect=AssertionError('developer Setup consulted')):
            deployed, installed_source, installed_launcher, evidence = driver.prepare_standalone_inputs(
                SimpleNamespace(platform=host,target=target),installed_scratch)
            assert evidence['origin']=='installed-application'
            assert installed_source==installed_provider and installed_launcher.read_bytes()==b'launcher'
            assert (deployed/'prepare.py').read_bytes()==b'prepare'
        archive,cache=driver._hosting_paths(host,arch,entry['sha256'])
        if host=='mac':
            guest=builds/'Applications/CinterForgeServer/Dependencies/LinuxKit/mac/arm64'
            assert (guest/'CinterBDSVM').stat().st_mode & 0o777 == 0o755
            assert (guest/'CinterBDSVM').read_bytes()==b'CinterBDSVM'
            assert (cache/'guest/.DS_Store').is_file()
            assert not (cache/'provider/python/.DS_Store').exists()
            assert (cache/'provider/python/lib/.DS_Store').read_bytes() == b'Finder changed archived metadata'
            assert (source/'receipt.json').read_bytes() == payload['provider/receipt.json']
            from data.CinterForgeBedrockAccess import prepare_display_provider
            installed = prepare_display_provider(source, scratch/'run', target)
            assert not list(installed.rglob('.DS_Store'))
            assert (installed/'receipt.json').read_bytes() == payload['provider/receipt.json']
            assert not (guest/'.DS_Store').exists()
            (guest/'.DS_Store').write_bytes(b'local Finder metadata')
            assert driver.setup_standalone_host(host,offline=True)==saved
            assert driver._standalone_sources(host)[-1]=='published-beta'
            assert not list(cache.parent.glob('extracted-rejected-*'))
        (cache/'launch.py').write_bytes(b'tampered')
        import pytest
        with pytest.raises(RuntimeError,match='cache member differs'):
            driver._standalone_sources(host)
        assert driver.setup_standalone_host(host,offline=True)==saved
        assert (cache/'launch.py').read_bytes()==b'launcher'
        assert list(cache.parent.glob('extracted-rejected-*'))
        archive.write_bytes(b'corrupt')
        with pytest.raises(RuntimeError,match='size/SHA mismatch'):
            driver.setup_standalone_host(host,offline=True)


def test_hosting_tree_only_exempts_unlisted_regular_finder_sidecars(tmp_path):
    import pytest
    root = tmp_path / 'cache'; root.mkdir()
    launcher = root / 'launch.py'; launcher.write_bytes(b'launcher'); launcher.chmod(0o644)
    files = {'launch.py': {'sha256': driver.sha(launcher), 'size': launcher.stat().st_size, 'mode': 0o644}}
    finder = root / '.DS_Store'; finder.write_bytes(b'Finder'); finder.chmod(0o644)
    driver._hosting_tree(root, files)
    declared = {**files, '.DS_Store': {'sha256': driver.sha(finder), 'size': finder.stat().st_size, 'mode': 0o644}}
    driver._hosting_tree(root, declared)
    finder.write_bytes(b'changed')
    with pytest.raises(RuntimeError, match='cache member differs'):
        driver._hosting_tree(root, declared)
    extra = root / 'unexpected.py'; extra.write_bytes(b'extra')
    with pytest.raises(RuntimeError, match='cache member differs: unexpected.py'):
        driver._hosting_tree(root, files)
    extra.unlink(); finder.unlink()
    if os.name != 'nt':
        finder.symlink_to(launcher)
        with pytest.raises(RuntimeError, match='Unsafe Bedrock hosting cache member'):
            driver._hosting_tree(root, files)


class CraftMasterManagementTest(unittest.TestCase):
    def test_update_bedrock_leaves_both_servers_running_for_preview(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); manager = Mock(); manager._world_settings.return_value = {}
            control = driver.CraftMasterManagement('linux', root/'binary', root, manager)
            world = root/'Java'; world.mkdir(); (world/'level.dat').touch()
            row = {'id':'a','name':'Java','edition':'java','path':str(world),'export':'Java'}
            control.rows = {'a':row}; control.selected = 'a'; control.java_key = control.bedrock_key = 'a'
            control.preview = Mock(); live = control.preview.begin_live_conversion.return_value
            live.completed_atlas.return_value = True
            with (patch.object(control, 'bedrock_status', return_value='running'),
                  patch.object(control, 'convert_archive', return_value={'mcworld':'archive'}) as convert,
                  patch.object(control, 'deploy_conversion') as deploy,
                  patch.object(control, 'stop_java') as stop_java,
                  patch.object(control, 'stop_bedrock') as stop_bedrock,
                  patch.object(control, 'refresh')):
                message = control.convert_and_resume(row)
            convert.assert_called_once_with(row,map_only=False,update=None)
            deploy.assert_not_called(); stop_java.assert_not_called(); stop_bedrock.assert_not_called()
            self.assertEqual(live.phase, 'complete')
            self.assertIn('gameplay preserved', message)

    def test_update_bedrock_only_restarts_affected_bedrock_after_conversion(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); manager = Mock(); manager._world_settings.return_value = {}
            control = driver.CraftMasterManagement('linux', root/'binary', root, manager)
            world = root/'Java'; world.mkdir(); (world/'level.dat').touch()
            row = {'id':'a','name':'Java','edition':'java','path':str(world),'export':'Java'}
            control.rows = {'a':row}; control.selected = 'a'; control.java_key = control.bedrock_key = 'a'
            control.preview = Mock(); live = control.preview.begin_live_conversion.return_value
            live.completed_atlas.return_value = True
            events = []
            with (patch.object(control, 'bedrock_status', return_value='running'),
                  patch.object(control, 'convert_archive', side_effect=lambda row,**kwargs: events.append('convert') or {'mcworld':'archive'}),
                  patch.object(control, 'deploy_conversion', side_effect=lambda *a, **kw: events.append('deploy') or 'Updated'),
                  patch.object(control, 'stop_java') as stop_java,
                  patch.object(control, 'stop_bedrock', side_effect=lambda: events.append('stop Bedrock')),
                  patch.object(control, 'start_bedrock', side_effect=lambda row: events.append('start Bedrock')),
                  patch.object(control, 'refresh', side_effect=lambda: events.append('refresh'))):
                message = control.convert_and_resume(row, replace_gameplay=True)
            self.assertEqual(events, ['convert','stop Bedrock','deploy','refresh','start Bedrock'])
            stop_java.assert_not_called(); self.assertIn('Bedrock restart requested', message)
            with (patch.object(control, 'bedrock_status', return_value='running'),
                  patch.object(control, 'convert_archive', return_value={'mcworld':'archive'}),
                  patch.object(control, 'deploy_conversion', side_effect=RuntimeError('Story reset failed')),
                  patch.object(control, 'stop_bedrock') as stop_bedrock,
                  patch.object(control, 'start_bedrock') as start_bedrock):
                with self.assertRaisesRegex(RuntimeError, 'Story reset failed'):
                    control.convert_and_resume(row, replace_gameplay=True)
                stop_bedrock.assert_called_once()
                start_bedrock.assert_not_called()

    def test_update_conversion_failure_never_stops_servers(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); manager = Mock(); manager._world_settings.return_value = {}
            control = driver.CraftMasterManagement('linux', root/'binary', root, manager)
            row = {'id':'a','name':'Java','edition':'java','path':str(root),'export':'Java'}
            control.preview = Mock(); live = control.preview.begin_live_conversion.return_value
            with (patch.object(control, 'convert_archive', side_effect=RuntimeError('conversion failed')),
                  patch.object(control, 'stop_java') as stop_java,
                  patch.object(control, 'stop_bedrock') as stop_bedrock):
                with self.assertRaisesRegex(RuntimeError, 'conversion failed'):
                    control.convert_and_resume(row, replace_gameplay=True)
            self.assertEqual(live.phase, 'failed')
            stop_java.assert_not_called(); stop_bedrock.assert_not_called()

    def test_conversion_replacement_discards_only_successful_rollback_saves(self):
        import hashlib
        from zipfile import ZipFile
        from unittest.mock import Mock
        from data.CinterForgeBedrockAccess import copy_managed_world
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            world = root/'Java World'; world.mkdir(); (world/'level.dat').touch()
            archive = world/'CinterForge/Worlds/Export/Export.mcworld'
            archive.parent.mkdir(parents=True)
            story = 'STORY-Lets-All-Go-to-the-Lobby'
            driver.write_json(world/'CinterForge/WorldDesign.json', {'story_id':story})
            sessions = world/'CinterForge/StorySessions'
            bedrock = sessions/story/'bedrock'
            for directory in (bedrock, sessions/story/'java', sessions/'STORY-Unrelated'/'bedrock'):
                directory.mkdir(parents=True)
                (directory/'player.json').write_text('saved score')
            (bedrock/'offline.json').write_text('offline score')
            def conversion(payload):
                with ZipFile(archive, 'w') as z:
                    z.writestr('level.dat', payload)
                    z.writestr('db/CURRENT', 'MANIFEST-000001')
                    z.writestr('db/MANIFEST-000001', payload)
            conversion('first')
            cache = driver.install_converted_bedrock_world(archive, 'Export')
            manager = Mock(); manager._world_settings.return_value = {}
            manager.run_root = root/'server'
            manager._safe_world_copy.side_effect = copy_managed_world
            key = hashlib.sha256(str(cache).encode('utf-8')).hexdigest()[:12]
            playable = manager.run_root/'worlds'/('CinterForge-'+key)
            copy_managed_world(cache, playable)
            (playable/'level.dat').write_text('independent gameplay')
            unrelated = playable.parent/'Other World'; unrelated.mkdir()
            (unrelated/'level.dat').write_text('unrelated')
            control = driver.CraftMasterManagement('linux',root/'binary',root,manager)
            row = {'edition':'java','export':'Export','path':str(world),'dimensions':['overworld']}
            with (patch.object(control,'require_stopped'),
                  patch.object(driver,'convert_selected_world',return_value={'mcworld':archive})):
                conversion('second')
                control.convert(row, replace_gameplay=False)
                self.assertEqual((cache/'level.dat').read_text(),'second')
                self.assertEqual((playable/'level.dat').read_text(),'independent gameplay')
                self.assertTrue((bedrock/'offline.json').is_file())
                self.assertFalse(list(cache.parent.glob('world-backup-*')))
                conversion('third')
                control.convert(row, replace_gameplay=True)
                self.assertEqual((playable/'level.dat').read_text(),'third')
                self.assertFalse(bedrock.exists())
                self.assertTrue((sessions/story/'java/player.json').is_file())
                self.assertTrue((sessions/'STORY-Unrelated/bedrock/player.json').is_file())
                bedrock.mkdir()
                (bedrock/'player.json').write_text('new score')
                self.assertFalse(list(playable.parent.glob('world-backup-*')))
                self.assertFalse(list(cache.parent.glob('world-backup-*')))
                conversion('fourth')
                with patch.object(driver,'install_converted_bedrock_world',side_effect=RuntimeError('install failed')):
                    with self.assertRaisesRegex(RuntimeError,'install failed'):
                        control.convert(row, replace_gameplay=True)
                self.assertEqual((cache/'level.dat').read_text(),'third')
                manager._safe_world_copy.side_effect = RuntimeError('copy failed')
                with self.assertRaisesRegex(RuntimeError,'copy failed'):
                    control.convert(row, replace_gameplay=True)
                self.assertEqual((playable/'level.dat').read_text(),'third')
                self.assertEqual((cache/'level.dat').read_text(),'fourth')
                self.assertEqual((bedrock/'player.json').read_text(),'new score')
                self.assertFalse(list(playable.parent.glob('world-backup-*')))
                self.assertFalse(list(cache.parent.glob('world-backup-*')))
                manager._safe_world_copy.side_effect = copy_managed_world
                control.convert(row, replace_gameplay=True)
                self.assertEqual((playable/'level.dat').read_text(),'fourth')
                self.assertFalse(bedrock.exists())
                # The matching archive receipt is not proof of pristine native contents.
                (cache/'db/old-player-state').write_text('stale player data')
                (cache/'level.dat').write_text('dirty cache')
                (playable/'db/old-player-state').write_text('old gameplay')
                bedrock.mkdir(); (bedrock/'offline.json').write_text('old score')
                control.convert(row, replace_gameplay=True)
                self.assertEqual((playable/'level.dat').read_text(),'fourth')
                self.assertEqual((cache/'level.dat').read_text(),'fourth')
                self.assertFalse((playable/'db/old-player-state').exists())
                self.assertFalse((cache/'db/old-player-state').exists())
                self.assertFalse(bedrock.exists())
                self.assertFalse(list(playable.parent.glob('world-backup-*')))
                self.assertEqual((unrelated/'level.dat').read_text(),'unrelated')

    def test_no_testgrounds_management_mode(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve(); manager=Mock(); manager._world_settings.return_value={}; manager.status.return_value={'running':False}
            control=driver.CraftMasterManagement('linux',root/'binary',root,manager)
            for name in ('CinterForge TestGrounds','Ordinary World'):
                world=root/name; world.mkdir(); (world/'level.dat').touch()
                flag=world/'CinterForge/Packs/testgrounds.json'; flag.parent.mkdir(parents=True); flag.write_text('{"enabled":true,"edition":"java"}')
                key='a'*24; control.rows={key:{'id':key,'edition':'java','name':name,'path':str(world)}}; control.selected=key
                self.assertFalse(any(k.startswith('testgrounds_') for k in control.inventory()))
                with self.assertRaisesRegex(ValueError,'Unknown management action'):
                    control.action('testgrounds',{'enabled':True})
                self.assertTrue(flag.exists())
            page=(driver.REPO/'data/BedrockReport/views/BedrockReport.html').read_text()
            script=(driver.REPO/'data/BedrockReport/client/minecraft/CinterForgeBedrockReport.js').read_text()
            self.assertNotIn('testgrounds-status',page)
            self.assertNotIn('java-testgrounds',script)

    def test_essentials_existing_console_transport_without_bedrock_fixture(self):
        import json
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve(); world=root/'CinterForge TestGrounds'; world.mkdir(); (world/'level.dat').touch()
            manager=Mock(); manager._world_settings.return_value={}; manager.status.return_value={'running':True}
            log=root/'server.log'; manager._log_path.return_value=log
            log.write_text('Server started.\nCINTERFORGE_DISPLAY_PROVIDER_READY\nCINTERFORGE_TERMINAL_MOUNT_READY\nCINTERFORGE_RUNTIME_STANDALONE_READY\nCINTERFORGE_MC_STATUS_BRIDGE_READY\nCINTERFORGE_NATIVE_COMMANDS_REGISTERED\nCINTERFORGE_TEST_GROUNDS_READY\n')
            key='a'*24; row={'id':key,'edition':'java','name':'Any World','path':str(world)}
            control=driver.CraftMasterManagement('linux',root/'binary',root,manager); control.rows={key:row};control.selected=key;control.bedrock_key=key
            self.assertTrue(control.inventory()['comms_ready']);self.assertIsNone(control.inventory()['comms_last'])
            def console(command):
                self.assertTrue(command.startswith('scriptevent cinter:status '))
                line='CINTERFORGE_MC_STATUS:'+json.dumps({'type':'status','sender':'World','message':command.split(' ',2)[2]},separators=(',',':'))
                with log.open('a') as out: out.write(line+'\n')
            manager.console_command.side_effect=console
            self.assertEqual(control.action('comms',{})['comms_last']['sender'],'World')
            with self.assertRaisesRegex(ValueError,'Unknown management action'):
                control.action('generate',{})
            self.assertEqual(manager.console_command.call_count, 1)
            with log.open('a') as out: out.write('CINTERFORGE_MC_STATUS:{"type":"status","sender":"Player","message":"hello"}\n')
            self.assertEqual(control.inventory()['comms_last'],{'sender':'Player','message':'hello'})

    def test_bedrock_operator_uses_existing_owned_console(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve(); manager = Mock()
            manager._world_settings.return_value = {}; manager.status.return_value = {'running':True}
            log = root/'server.log'; manager._log_path.return_value = log
            log.write_text('Server started.\nCINTERFORGE_DISPLAY_PROVIDER_READY\nCINTERFORGE_TERMINAL_MOUNT_READY\nCINTERFORGE_RUNTIME_STANDALONE_READY\n')
            control = driver.CraftMasterManagement('linux',root/'binary',root,manager)
            key='a'*24; control.selected=key; control.bedrock_key=key
            result=control.action('op',{'player':'Player Name'})
            manager.console_command.assert_called_once_with('op "Player Name"')
            self.assertIn('submitted',result['message'])
            for bad in ('@a','Player\nstop','Player"','Player\\','',None):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    control.action('op',{'player':bad})
            manager.console_command.assert_called_once()
            control.bedrock_key=None
            with self.assertRaisesRegex(RuntimeError,'Start the selected'):
                control.action('op',{'player':'Player Name'})
            manager.console_command.assert_called_once()

    def test_java_operator_uses_existing_owned_console(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve(); manager=Mock()
            manager._world_settings.return_value={}; manager.status.return_value={'running':False}
            control=driver.CraftMasterManagement('linux',root/'binary',root,manager)
            control.selected=control.java_key='a'*24
            control.java=Mock(); control.java.poll.return_value=None
            with patch.object(control,'java_status',return_value='running'):
                result=control.action('java-op',{'player':'Player_1'})
                control.java.stdin.write.assert_called_once_with(b'op Player_1\n')
                self.assertIn('submitted',result['message'])
                for bad in ('@a','Player\nstop','name with spaces','',None):
                    with self.assertRaises(ValueError): control.action('java-op',{'player':bad})
                control.java.stdin.write.assert_called_once()

    def test_dispatch_and_remote_management_http_lifetime(self):
        import http.client
        import json
        import socket
        from unittest.mock import Mock
        from data.preview import TestPreview
        from lifecycle.world_artifacts import viewer_html
        with patch.object(driver, 'start_craftmaster') as start:
            driver.dispatch(['start','craftmaster']); start.assert_called_once_with()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve(); world = root / 'Candlewood'; world.mkdir(); (world/'level.dat').touch()
            maps = world/'CinterForge/Maps/Candlewood'; maps.mkdir(parents=True)
            final = world/'CinterForge/Worlds/Candlewood'; final.mkdir(parents=True)
            (final/'Candlewood.htm').write_text(viewer_html('Candlewood'))
            (final/'Candlewood.pff').write_bytes(b'fixture')
            key = 'a'*24
            row = {'id':key,'edition':'java','name':'Candlewood','path':str(world),'export':'Candlewood','current':False,'dimensions':['overworld']}
            manager = Mock(); manager._world_settings.return_value = {}; manager.status.return_value = {'running':False}
            control = driver.CraftMasterManagement('linux',root/'binary',root,manager)
            scratch = root/'service'; scratch.mkdir()
            preview = TestPreview(scratch,'NoAtlas','NoAtlas',browser=False,hosted=True,management=control)
            control.preview = preview
            with patch.object(driver,'hosted_world_catalog',return_value={'worlds':[row],'errors':{}}): control.refresh()
            with preview:
                conn = http.client.HTTPConnection('127.0.0.1',preview.server.server_port,timeout=5)
                auth = {'Origin':preview.url.rstrip('/'),'Content-Type':'application/json'}
                lan_host = {'Host':socket.gethostname().split('.')[0]+':'+str(preview.server.server_port)}
                forwarded = {'X-Forwarded-For':'192.0.2.10'}
                def call(path, payload=None, headers=None):
                    conn.request('GET' if payload is None else 'POST',path,body=None if payload is None else json.dumps(payload),headers=headers or {})
                    response=conn.getresponse();return response.status,response.read()
                status,raw=call('/api/bedrock/report'); self.assertEqual(status,200);self.assertTrue(json.loads(raw)['authorized']);self.assertNotIn(str(root).encode(),raw)
                self.assertTrue(json.loads(call('/api/bedrock/report',headers=lan_host)[1])['authorized'])
                self.assertTrue(json.loads(call('/api/bedrock/report',headers=forwarded)[1])['authorized'])
                self.assertEqual(call('/')[0],200)
                self.assertIn(b'data-management',call('/')[1])
                path='/api/craftmaster/manage/select'
                self.assertEqual(call(path,{'id':key},{'Content-Type':'application/json'})[0],403)
                self.assertEqual(call(path,{'id':key},{**auth,'Origin':'https://example.invalid'})[0],403)
                self.assertEqual(call(path,{'id':key},{**auth,**forwarded})[0],200)
                self.assertEqual(call(path,{'id':key},{**auth,**lan_host,'Origin':'http://'+lan_host['Host']})[0],200)
                cloud = {'Host':'craftmaster.example.test','Origin':'https://craftmaster.example.test','Content-Type':'application/json','X-Forwarded-Proto':'https',**forwarded}
                self.assertEqual(call('/',headers=cloud)[0],200)
                self.assertTrue(json.loads(call('/api/bedrock/report',headers=cloud)[1])['authorized'])
                self.assertEqual(call(path,{'id':key},cloud)[0],200)
                status,raw=call(path,{'id':key},auth);self.assertEqual(status,200);self.assertEqual(json.loads(raw)['current_world'],'Candlewood')
                self.assertTrue(json.loads(call('/api/bedrock/report',headers=auth)[1])['authorized'])
                atlas='/atlas/'+key+'/Maps/Candlewood/'
                self.assertEqual(call(atlas+'MapCapabilities.json',headers=lan_host)[1],b'{"editable":true}')
                self.assertEqual(call(atlas+'MapCapabilities.json',headers=cloud)[1],b'{"editable":true}')
                self.assertEqual(call(atlas+'MapCapabilities.json')[1],b'{"editable":true}')
                self.assertEqual(call(atlas+'MapCapabilities.json',headers=auth)[1],b'{"editable":true}')
                self.assertEqual(call(atlas+'MapAnnotations.json',{'key':'village:overworld:0:0','name':'Test'},cloud)[0],200)
                self.assertEqual(json.loads((maps/'MapAnnotations.json').read_text())['village:overworld:0:0']['name'],'Test')
                with patch.object(control,'start_java') as java, patch.object(control,'start_bedrock') as bedrock:
                    self.assertEqual(call('/api/craftmaster/manage/start',{'edition':'both'},cloud)[0],200);java.assert_called_once_with(row);bedrock.assert_called_once_with(row)
                manager.status.return_value={'running':True,'externally_managed':True}
                with patch.object(control,'convert') as convert:
                    # selection and pack changes are blocked while a server is running
                    self.assertEqual(call(path,{'id':key},auth)[0],409)
                    self.assertEqual(call('/api/craftmaster/manage/pack',{'name':None},auth)[0],409)
                manager.status.return_value={'running':False}
                self.assertEqual(call('/api/craftmaster/manage/stop',{'edition':'both'},auth)[0],200)
                self.assertEqual(call('/api/bedrock/report')[0],200)
                conn.close()
                # Exercise an actual non-loopback socket as well as Host overrides.
                try:
                    addresses = {info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
                except socket.gaierror:
                    addresses = set()
                for address in sorted(a for a in addresses if not a.startswith('127.')):
                    with self.subTest(lan=address):
                        conn = http.client.HTTPConnection(address,preview.server.server_port,timeout=5)
                        lan = {'Origin':f'http://{address}:{preview.server.server_port}','Content-Type':'application/json'}
                        self.assertTrue(json.loads(call('/api/bedrock/report')[1])['authorized'])
                        self.assertEqual(call(path,{'id':key},lan)[0],200)
                        self.assertEqual(call(atlas+'MapCapabilities.json')[1],b'{"editable":true}')
                        self.assertEqual(call(atlas+'MapAnnotations.json',{'key':'village:overworld:0:0','name':'LAN'},lan)[0],200)
                        self.assertEqual(call('/api/craftmaster/manage/stop',{'edition':'both'},lan)[0],200)
                        conn.close()

    def test_management_live_preview_uses_existing_viewer_and_scoped_paths(self):
        import http.client, json, os, time
        from unittest.mock import Mock
        from data.preview import TestPreview
        from lifecycle.world_artifacts import viewer_html
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve(); world = root/'Candlewood'; world.mkdir(); (world/'level.dat').touch()
            output = world/'CinterForge'; maps = output/'Maps/Candlewood'; dim = maps/'Overworld'; dim.mkdir(parents=True)
            key = 'a'*24
            row = {'id':key,'edition':'java','name':'Candlewood','path':str(world),'export':'Candlewood','current':False,'dimensions':['overworld']}
            manager = Mock(); manager._world_settings.return_value = {}; manager.status.return_value = {'running':False}
            control = driver.CraftMasterManagement('linux',root/'binary',root,manager)
            scratch = root/'service'; scratch.mkdir()
            preview = TestPreview(scratch,'NoAtlas','NoAtlas',browser=False,hosted=True,management=control)
            control.preview = preview
            catalog = {'worlds':[row],'errors':{}}
            with patch.object(driver,'hosted_world_catalog',return_value=catalog): control.refresh()
            manifest = maps/'LiveMap.json'; manifest.write_text(json.dumps({'dimensions':[{'name':'Overworld','state':'rendering'}]}))
            (dim/'LiveMap.status').write_text('rendering'); (dim/'Live Map.htm').write_text('actual live map fixture')
            viewer_assets = ('CinterForgeAtlas.js', 'zoomify-viewer.min.js')
            for name in viewer_assets:
                (dim/name).write_bytes(b'old world-local viewer')
            old = time.time()-60; os.utime(manifest,(old,old))
            live = preview.begin_live_conversion(row)
            prefix = '/atlas/'+key+'/live/'
            with preview:
                conn = http.client.HTTPConnection('127.0.0.1',preview.server.server_port,timeout=5)
                def get(path):
                    conn.request('GET',path); response=conn.getresponse(); return response.status,response.read()
                self.assertEqual(json.loads(get(prefix+'test-state')[1]),{'phase':'waiting'})
                active = preview.hosted_inventory(admin_access=True)['java_worlds'][0]
                self.assertEqual(active['atlas_url'],prefix)
                self.assertTrue(active['atlas_ready'] and active['atlas_updating'])
                self.assertIsNone(preview.hosted_inventory()['java_worlds'][0]['atlas_url'])
                self.assertIn(b'Preparing live map',get(prefix)[1]); self.assertIn(b"fetch('test-state'",get(prefix)[1])
                manifest.write_text(json.dumps({'dimensions':[{'name':'Overworld','state':'rendering'}]}))
                state=json.loads(get(prefix+'test-state')[1]); self.assertEqual(state['phase'],'live')
                self.assertTrue(state['url'].startswith(prefix+'Maps/')); self.assertEqual(get(state['url']),(200,b'actual live map fixture'))
                self.assertEqual(get(prefix+'Maps/Candlewood/MapCapabilities.json')[1],b'{"editable":false}')
                for name in viewer_assets:
                    self.assertEqual(get(prefix+'Maps/Candlewood/Overworld/'+name),
                                     (200,(driver.REPO/'data'/name).read_bytes()))
                    self.assertEqual(get(prefix+'Maps/Candlewood/Invalid/'+name)[0],404)
                self.assertEqual(get(prefix+'Maps/Candlewood/Overworld/../../level.dat')[0],404)
                self.assertEqual(get('/atlas/'+'b'*24+'/live/test-state')[0],404)
                live.phase='failed'; self.assertEqual(json.loads(get(prefix+'test-state')[1]),{'phase':'failed'})
                final=output/'Worlds/Candlewood'; final.mkdir(parents=True)
                (final/'Candlewood.htm').write_text(viewer_html('Candlewood')); (final/'Candlewood.pff').write_bytes(b'fixture')
                (final/'Candlewood.mcworld').write_bytes(b'fixture')
                for name in viewer_assets:
                    (final/name).write_bytes(b'old exported viewer')
                with (patch.object(driver,'hosted_world_catalog',return_value=catalog),
                      patch.object(control,'convert_archive',return_value={'mcworld':'archive'}),
                      patch.object(control,'deploy_conversion',return_value='Updated')):
                    control.action('convert',{'id':key})
                state=json.loads(get(prefix+'test-state')[1]); self.assertEqual(state['phase'],'complete')
                self.assertEqual(state['url'],'/atlas/'+key+'/Worlds/Candlewood/Candlewood.htm'); self.assertEqual(get(state['url'])[0],200)
                failed = preview.begin_live_conversion(row)
                failed.failure_message = 'CPU limit exceeded'; failed.phase = 'failed'
                fallback = json.loads(get(prefix+'test-state')[1])
                self.assertEqual(fallback,{'phase':'failed','message':'CPU limit exceeded','previous_url':state['url']})
                inactive = preview.hosted_inventory(admin_access=True)['java_worlds'][0]
                self.assertEqual(inactive['atlas_url'],state['url']); self.assertFalse(inactive['atlas_updating'])
                for name in viewer_assets:
                    self.assertEqual(get('/atlas/'+key+'/Worlds/Candlewood/'+name),
                                     (200,(driver.REPO/'data'/name).read_bytes()))
                    self.assertEqual((final/name).read_bytes(),b'old exported viewer')
                    self.assertEqual(get('/atlas/'+key+'/Maps/Candlewood/Overworld/'+name),
                                     (200,(driver.REPO/'data'/name).read_bytes()))
                self.assertEqual(get('/api/bedrock/report')[0],200); conn.close()

    def test_per_world_pack_selection_verifies_existing_installer_and_beta_digest(self):
        import io, json, hashlib
        from zipfile import ZipFile
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); builds=root/'Builds'; folder=builds/'Assets/MCAddons/Pack';folder.mkdir(parents=True)
            work=builds/'Applications/CinterForgeCraftMaster';work.mkdir(); world=root/'world';world.mkdir(); other=root/'other';other.mkdir()
            inner=io.BytesIO()
            with ZipFile(inner,'w') as zip:
                zip.writestr('manifest.json',json.dumps({'header':{'uuid':'11111111-1111-1111-1111-111111111111','version':[1,0,0]},'modules':[{'type':'data'}]}))
            with ZipFile(folder/'Pack.mcaddon','w') as zip:zip.writestr('behavior.mcpack',inner.getvalue())
            raw=(folder/'Pack.mcaddon').read_bytes(); one={'path':str(world)};two={'path':str(other)}
            with patch.object(driver,'BUILDS',builds),patch.object(driver,'ROOT',work):
                self.assertEqual(driver.available_packs(),[{'name':'Pack','source':'local'}]);driver.set_world_pack(one,'Pack')
                record, addon=driver.selected_world_pack(one);self.assertEqual(record['sha256'],hashlib.sha256(raw).hexdigest());self.assertEqual(addon.read_bytes(),raw)
                self.assertEqual(driver.selected_world_pack(two),(None,None))
                remote={'MCAddons/Remote/Remote.mcaddon':{'bytes':len(raw),'sha256':'f'*64}}
                with patch.object(driver,'pack_index',return_value=remote),patch.object(driver,'pack_remote',return_value=io.BytesIO(raw)):
                    with self.assertRaisesRegex(RuntimeError,'failed beta index'):driver.set_world_pack(one,'Remote')
                self.assertEqual(driver.selected_world_pack(one)[0]['name'],'Pack')
                remote['MCAddons/Remote/Remote.mcaddon']['sha256']=hashlib.sha256(raw).hexdigest()
                with patch.object(driver,'pack_index',return_value=remote),patch.object(driver,'pack_remote',return_value=io.BytesIO(raw)):
                    driver.set_world_pack(two,'Remote')
                self.assertEqual(driver.selected_world_pack(two)[0]['source'],'beta')
                driver.set_world_pack(one,None);self.assertEqual(driver.selected_world_pack(one),(None,None));self.assertEqual(driver.selected_world_pack(two)[0]['name'],'Remote')

    def test_supervisor_requires_clean_java_exit(self):
        import subprocess, sys
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);manager=Mock();manager._world_settings.return_value={};manager.status.return_value={'running':False}
            manager._log_path.return_value=root/'bedrock.log'
            control=driver.CraftMasterManagement('linux',root/'binary',root,manager)
            control.java_log=root/'java.log'
            with control.java_log.open('wb') as log:
                control.java=subprocess.Popen([sys.executable,'-c','import sys; print("Done (fixture) For help",flush=True); sys.exit(0 if sys.stdin.readline().strip()=="stop" else 1)'],stdin=subprocess.PIPE,stdout=log)
            try:
                self.assertIn(control.java_status(),('starting','running'))
                with self.assertRaisesRegex(RuntimeError,'Stop both'):control.require_stopped()
                control.stop_java();self.assertEqual(control.java_status(),'stopped');control.require_stopped()
            finally:
                if control.java is not None:
                    control.java.kill();control.java.wait();control.java.stdin.close()


def test_full_publication_dispatch_uses_platform_lifecycle():
    with patch.object(driver, 'run_platform_lifecycle') as run, patch.object(driver, 'publish') as publish:
        driver.dispatch(['all', 'all', 'publish', 'beta'])
        assert run.call_args_list == [__import__('unittest').mock.call(target, ('setup', 'build', 'stage', 'test'))
                                      for target in driver.TARGETS]
        publish.assert_called_once_with('beta', driver.TARGETS)
        run.side_effect = RuntimeError('target failed')
        publish.reset_mock()
        import pytest
        with pytest.raises(RuntimeError, match='target failed'):
            driver.dispatch(['all', 'all', 'publish', 'beta'])
        publish.assert_not_called()


def test_compiler_guest_only_allows_isolated_native_fixture_test():
    import pytest
    with patch.dict(os.environ, {'CINTER_CRAFTMASTER_REFERENCE_ROOT': '/craftmaster-reference',
                                'CINTER_CRAFTMASTER_DATA_OFFLINE': '1',
                                'CINTER_CRAFTMASTER_SAVES_ROOT': (r'Z:\craftmaster-saves' if os.name == 'nt' else '/craftmaster-saves')}), \
         patch.object(driver, 'native_target', return_value='linux'), \
         patch.object(driver, 'test') as test:
        driver.dispatch(['test', 'linux'])
        test.assert_called_once_with('linux', None)
        for args in (['test', 'linux', 'Candlewood'], ['test', 'win'], ['start', 'craftmaster'], ['publish', 'beta']):
            with pytest.raises(RuntimeError, match='require a native Minecraft host'):
                driver.dispatch(args)
        with patch.dict(os.environ, {'CINTER_CRAFTMASTER_SAVES_ROOT': '/another-save-root'}):
            with pytest.raises(RuntimeError, match='require a native Minecraft host'):
                driver.dispatch(['test', 'linux'])


def test_wine_publication_discloses_scope_and_binds_dll_bytes(tmp_path):
    import pytest
    root = tmp_path / 'software'
    stage = root / 'Stage/win'
    binary = stage / 'bin/CinterForgeCraftMaster.exe'
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b'MZ' + b'x' * 2048)
    dll = binary.parent / 'libexample.dll'
    dll.write_bytes(b'MZ' + b'y' * 2048)
    data = stage / 'data'; data.mkdir()
    (data / 'fixture.json').write_text('{}')
    files = {p.relative_to(stage).as_posix(): driver.sha(p) for p in stage.rglob('*') if p.is_file()}
    driver.write_json(stage / 'manifest.json', {'schema': 'cinterforge.craftmaster.stage.v1',
                       'platform': 'win', 'version': driver.VERSION, 'files': files})
    with patch.object(driver, 'ROOT', root), patch.object(driver, 'validate_staged', return_value=(binary, data)), \
         patch.object(driver, 'acceptance_root', return_value=tmp_path / 'test-receipts'):
        receipt = tmp_path / 'test-receipts/acceptance.json'
        accepted = {'schema': 'cinterforge.craftmaster.acceptance.v1', 'target': 'win',
                    'version': driver.VERSION, 'binary_sha256': driver.sha(binary),
                    'resources': {'fixture.json': files['data/fixture.json']},
                    'execution_scope': 'wine-x64', 'runtime_dlls': {'libexample.dll': driver.sha(dll)},
                    'result': {'status': 'PASS', 'incremental': {'status': 'PASS'}}}
        driver.write_json(receipt, accepted)
        with pytest.raises(RuntimeError, match='scope'):
            driver.package('win')
        packaged = driver.package('win', allow_wine=True)
        assert packaged['execution_scope'] == 'wine-x64'
        with driver.ZipFile(root / 'Distribution' / packaged['filename']) as z:
            assert z.read('CinterForgeCraftMaster/bin/libexample.dll') == dll.read_bytes()
        accepted['runtime_dlls'] = {}
        driver.write_json(receipt, accepted)
        with pytest.raises(RuntimeError, match='DLL closure is stale'):
            driver.package('win', allow_wine=True)


def test_managed_guest_test_mounts_only_fixture_and_runs_target_interpreter(tmp_path):
    import sys
    from types import SimpleNamespace
    import pytest
    terminal = driver.REPO.parent / 'CinterForgeTerminal'
    if not (terminal / 'host/lifecycle/craftmaster_dependency.py').is_file():
        pytest.skip('Managed cross-toolchain producer checkout not present')
    sys.path.insert(0, str(terminal))
    try:
        from host.lifecycle import craftmaster_dependency as integration, amd64_backend
        source, leveldb, builds, saves = (tmp_path / n for n in ('source', 'leveldb', 'Builds', 'saves'))
        reference = saves / 'CinterForge/ReferenceData'
        reference.mkdir(parents=True)
        builds.mkdir()
        cross = SimpleNamespace(docker='managed-docker', image='verified-amd64-image',
                                path=lambda p: '/builds/' + p.relative_to(builds).as_posix(),
                                _require_wine_volume=lambda: 'existing-wine-volume')
        assets = tmp_path / 'External Assets'; assets.mkdir()
        with patch.dict(os.environ, {'CINTERFORGE_ASSETS_ROOT': str(assets)}), \
             patch.object(integration, '_source_roots', return_value=(source, leveldb)), \
             patch.object(integration, '_host_saves_root', return_value=saves), \
             patch.object(amd64_backend, 'docker_bind_source', side_effect=lambda path: str(path)), \
             patch.object(integration.subprocess, 'run') as run:
            for target in ('linux', 'win'):
                acceptance = saves / 'CinterForge/Acceptance' / target
                acceptance.mkdir(parents=True)
                python = builds / 'python/python.exe' if target == 'win' else None
                integration._guest_lifecycle(builds, 'test', target, cross=cross,
                                             acceptance=acceptance, test_python=python)
                cmd = run.call_args.args[0]
                assert cmd[:7] == ['managed-docker', 'run', '--rm', '--platform', 'linux/amd64', '--network', 'none']
                assert f'type=bind,src={acceptance},dst=/craftmaster-saves/CinterForge/Acceptance/{target}' in cmd
                assert not any(arg.startswith(f'type=bind,src={saves},') for arg in cmd)
                assert f'type=bind,src={source},dst=/craftmaster,readonly' in cmd
                assert f'type=bind,src={assets},dst=/craftmaster-assets,readonly' in cmd
                assert ('CINTERFORGE_ASSETS_ROOT=' + (r'Z:\craftmaster-assets' if target == 'win' else '/craftmaster-assets')) in cmd
                if target == 'win':
                    assert cmd[-7:] == ['wine', '/builds/python/python.exe', '-B', '-u',
                                        r'Z:\craftmaster\Cinter', 'test', 'win']
                    assert r'CINTER_CRAFTMASTER_SAVES_ROOT=Z:\craftmaster-saves' in cmd
                    assert 'type=volume,src=existing-wine-volume,dst=/cinterwine' in cmd
                    for setting in ('LANG=C.UTF-8', 'LC_ALL=C.UTF-8',
                                    'PYTHONUTF8=1', 'PYTHONIOENCODING=utf-8'):
                        assert cmd[cmd.index(setting) - 1] == '--env'
                else:
                    assert cmd[-6:] == ['python3', '-B', '-u', '/craftmaster/Cinter', 'test', 'linux']
                    assert 'CINTER_CRAFTMASTER_SAVES_ROOT=/craftmaster-saves' in cmd
                    assert 'wine' not in cmd
            with pytest.raises(RuntimeError, match='Invalid isolated'):
                integration._guest_lifecycle(builds, 'test', 'linux', cross=cross, acceptance=saves)
    finally:
        sys.path.remove(str(terminal))


def test_current_essentials_deployment_rejects_stale_verified_pack(tmp_path):
    """A valid old archive cannot silently satisfy current local pack sources."""
    import json
    import pytest
    from zipfile import ZipFile
    data = driver.REPO / 'data'
    files = driver._essentials_members(data)
    candidate = tmp_path / 'deployment.zip'
    def seal(inventory):
        with ZipFile(candidate, 'w') as archive:
            archive.writestr('manifest.json', json.dumps({'files': inventory}))
    seal(files)
    driver._verify_local_essentials(candidate, data)
    changed = dict(files)
    changed['bedrock_status_bridge/scripts/Events.js'] = '0' * 64
    seal(changed)
    with pytest.raises(RuntimeError, match='Stale local Server Essentials deployment.*Events.js'):
        driver._verify_local_essentials(candidate, data)
    changed = dict(files)
    changed['bedrock_terminal_resources/ui/server_form.json'] = '0' * 64
    seal(changed)
    with pytest.raises(RuntimeError, match='Stale local Server Essentials deployment.*server_form.json'):
        driver._verify_local_essentials(candidate, data)
    changed = dict(files)
    changed['bedrock_status_bridge/entities/cinter.json'] = '0' * 64
    seal(changed)
    with pytest.raises(RuntimeError, match='Stale local Server Essentials deployment.*entities/cinter.json'):
        driver._verify_local_essentials(candidate, data)
    del changed['bedrock_status_bridge/entities/cinter.json']
    seal(changed)
    with pytest.raises(RuntimeError, match='Stale local Server Essentials deployment'):
        driver._verify_local_essentials(candidate, data)


def test_installed_essentials_rejects_active_cinter_conflict(tmp_path, capsys):
    import json
    import pytest
    from data.CinterForgeBedrockAccess import install_world_status_bridge, authored_essentials_sources
    data = tmp_path / 'deployment'
    for name, source in authored_essentials_sources(driver.REPO/'data', driver.BUILDS).items():
        target = data/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    world = tmp_path / 'worlds/fixture'; world.mkdir(parents=True)
    install_world_status_bridge(tmp_path, world, data / 'bedrock_status_bridge')
    driver.verify_installed_essentials(tmp_path, world, data)
    output = capsys.readouterr().out
    assert 'movement=0.17 ' in output and 'scale=1.0' in output and 'geometry_height_units=32' in output
    assert 'geometry_id=geometry.cinterforge.cinter.character.v2' in output
    # Active selected Add-On with a different pack UUID but the same entity ID.
    other = tmp_path / 'behavior_packs/selected'; (other / 'entities').mkdir(parents=True)
    header = {'uuid': '12345678-1234-1234-1234-123456789abc', 'version': [1,0,0]}
    (other / 'manifest.json').write_text(json.dumps({'header': header}))
    shutil.copy2(data / 'bedrock_status_bridge/entities/cinter.json', other / 'entities/cinter.json')
    driver.verify_installed_essentials(tmp_path, world, data)  # inactive packs are harmless
    registry = world / 'world_behavior_packs.json'
    rows = json.loads(registry.read_text()); rows.append({'pack_id': header['uuid'], 'version': header['version']})
    registry.write_text(json.dumps(rows)); before = registry.read_bytes()
    with pytest.raises(RuntimeError, match='Conflicting active cinter:cinter definition'):
        driver.verify_installed_essentials(tmp_path, world, data)
    assert registry.read_bytes() == before
    assert (other / 'entities/cinter.json').is_file()
    rows.pop(); registry.write_text(json.dumps(rows))
    entity = tmp_path / 'behavior_packs/cinterforge-status-bridge/entities/cinter.json'
    entity.write_text('{}')
    with pytest.raises(RuntimeError, match='Installed Essentials member differs'):
        driver.verify_installed_essentials(tmp_path, world, data)
