"""Exercise the actual EXE extracted from the release ZIP, without Python on PATH."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import URLError
import zipfile

APP = Path(__file__).resolve().parents[1]


def main():
    runtime = APP/'.runtime'
    runtime.mkdir(exist_ok=True)
    destination = Path(tempfile.mkdtemp(prefix='便携验证 空格 ', dir=runtime)).resolve()
    assert destination.is_relative_to(runtime.resolve())
    archive = APP/'音色分析器-Windows-x64.zip'
    process = None
    started = time.monotonic()
    try:
        with zipfile.ZipFile(archive) as bundle:
            for entry in bundle.infolist():
                if not (destination/entry.filename).resolve().is_relative_to(destination):
                    raise ValueError('Unsafe archive path')
            bundle.extractall(destination)
        folder = destination/'TimbreAnalyzer'
        manifest = json.loads((folder/'build-manifest.json').read_text(encoding='utf-8'))
        for relative, digest in manifest['files_sha256'].items():
            assert hashlib.sha256((folder/relative).read_bytes()).hexdigest() == digest, relative
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        env = dict(os.environ, PATH=str(Path(os.environ['SystemRoot'])/'System32'))
        for key in list(env):
            if key.upper().startswith(('PYTHON', 'CONDA', 'VIRTUAL_ENV')):
                env.pop(key)
        assert not (folder/'_internal/PySide6').exists()
        runtime_report = destination/'runtime-check.json'
        diagnostic = subprocess.run([str(folder/'TimbreAnalyzer.exe'), '--check-runtime', '--report-path', str(runtime_report)],
                                    cwd=destination, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=20)
        prerequisites = json.loads(runtime_report.read_text(encoding='utf-8'))
        assert diagnostic.returncode == 0 and prerequisites['ready'], prerequisites
        opener = build_opener(ProxyHandler({}))
        url = f'http://127.0.0.1:{port}'
        with (destination/'test.log').open('wb') as log:
            process = subprocess.Popen([str(folder/'TimbreAnalyzer.exe'), '--headless', '--port', str(port)],
                                       cwd=destination, env=env, stdout=log, stderr=subprocess.STDOUT,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            for attempt in range(100):
                try:
                    with opener.open(url+'/api/health', timeout=1) as response:
                        health = json.load(response)
                    break
                except (URLError, OSError):
                    if process.poll() is not None:
                        raise RuntimeError((destination/'test.log').read_text(errors='replace'))
                    time.sleep(.2)
            else:
                raise RuntimeError('Portable EXE startup timed out')
            assert health['packaged'] is True and health['example_count'] == 32, health
            for route in ('/', '/style.css', '/app.js', '/api/reference'):
                with opener.open(url+route, timeout=5) as response:
                    assert response.status == 200 and len(response.read()) > 10
            research = folder/'_internal/research'
            examples = json.loads((research/'examples.json').read_text(encoding='utf-8'))
            expected = json.loads((research/'example_expected.json').read_text(encoding='utf-8'))
            known = {e['sample_id']: e for e in examples}
            for example in examples:
                with opener.open(url+'/api/example?exclude='+example['sample_id'], timeout=5) as response:
                    selected = response.headers['X-Example-Id']
                    assert selected != example['sample_id'] and selected in known
                    assert hashlib.sha256(response.read()).hexdigest() == known[selected]['sha256']
                request = Request(url+'/api/analyze', data=(research/example['file']).read_bytes(),
                                  headers={'Content-Type': 'audio/wav', 'Origin': url})
                with opener.open(request, timeout=30) as response:
                    result = json.load(response)
                assert result['audio']['research_sample'] == example['sample_id']
                assert result['quality']['score_available'], result['quality']
                assert len(result['parameters']) == 9 and 'total' not in result
                if example['sample_id'] == 'S0015':
                    for key, value in expected.items():
                        assert abs(result['features'][key]-value) < 1e-7, key
            report = {'passed': True, 'platform_tested': manifest['platform'],
                      'extracted_zip_test': True, 'non_ascii_path_with_spaces': True,
                      'python_removed_from_path': True, 'python_and_conda_env_removed': True,
                      'packaged_runtime_confirmed': True, 'manifest_hashes_verified': True,
                      'desktop_shell': 'pywebview + system WebView2', 'qt_absent': True,
                      'windows_prerequisites': prerequisites,
                      'analyzed_samples': len(examples), 'random_exclusion_checks': len(examples),
                      'research_feature_parity': 'S0015 within 1e-7',
                      'seconds': round(time.monotonic()-started, 2),
                      'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                      'scope': 'Desktop EXE in headless API verification mode on this host; window interactions separately recorded; not a clean Windows VM test'}
            (APP/'portable-validation.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
            print(json.dumps(report, indent=2), flush=True)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
        # Only the freshly created, verified workspace test directory is removed.
        assert destination.is_relative_to(runtime.resolve())
        shutil.rmtree(destination)


if __name__ == '__main__':
    main()
