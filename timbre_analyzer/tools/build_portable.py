"""Build the Windows x64 portable folder and ZIP in an isolated build environment."""
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import zipfile

APP = Path(__file__).resolve().parents[1]
NAME = 'TimbreAnalyzer'


def main():
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64'):
        raise SystemExit('Build this release on 64-bit Windows.')
    work = (APP/'.build').resolve()
    output = (work/'release'/NAME).resolve()
    installed = (APP/'portable/TimbreAnalyzerWebView2').resolve()
    for path in (work, output):
        if not path.is_relative_to(APP):
            raise SystemExit('Output path must stay inside the application directory.')
    work.mkdir(exist_ok=True)
    dll_paths = [Path(os.environ['SystemRoot'])/'System32', Path(os.environ['SystemRoot']),
                 Path(sys.base_prefix)/'Library/bin', Path(sys.base_prefix)]
    env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work/'cache'), PYTHONUTF8='1',
               PATH=os.pathsep.join(map(str, dll_paths)))
    env.pop('PYTHONPATH', None)
    command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir',
               '--windowed', '--noupx', '--name', NAME, '--distpath', str(output.parent),
               '--workpath', str(work/'work'), '--specpath', str(work/'spec'),
               '--paths', str(APP), '--add-data', f'{APP/"static"}:static',
               '--add-data', f'{APP/"research"}:research', '--collect-all', 'pyloudnorm',
               '--hidden-import', 'webview.platforms.winforms', '--hidden-import', 'webview.platforms.edgechromium',
               '--collect-all', 'pythonnet',
               str(APP/'desktop.py')]
    for module in ('PySide6', 'PySide2', 'PyQt6', 'PyQt5', 'cefpython3', 'gi',
                   'webview.platforms.qt', 'webview.platforms.gtk', 'webview.platforms.cef',
                   'webview.platforms.cocoa', 'webview.platforms.android', 'webview.platforms.mshtml'):
        command[-1:-1] = ['--exclude-module', module]
    # Pin native dependencies to this Python distribution, avoiding unrelated DLLs on PATH.
    for filename in ('ffi.dll', 'libcrypto-3-x64.dll', 'libssl-3-x64.dll'):
        library = Path(sys.base_prefix)/'Library/bin'/filename
        if library.is_file():
            command[-1:-1] = ['--add-binary', f'{library}:.']
    subprocess.run(command, cwd=APP, env=env, check=True)
    (output/'使用说明.txt').write_text(
        '三维音色分析器 · Windows x64 便携版\n\n'
        '1. 将整个文件夹解压到任意普通目录。\n'
        '2. 双击“TimbreAnalyzer.exe”，直接打开独立桌面窗口。\n'
        '3. 关闭桌面窗口即可退出，分析服务随窗口自动结束。\n'
        '4. 不需要安装Python或运行pip。请保留_internal目录，不能只复制EXE。\n'
        '5. 目标系统：Windows 10 22H2 x64 / Windows 11 x64。需要系统已有WebView2 Runtime和.NET Framework 4.8以上。\n'
        '6. 缺少组件时程序会提示并可打开微软下载页面；安装一次后，正常分析不需要联网。\n\n'
        '支持自选音频、波形截取、频谱展示、三个属性分别分析及JSON/CSV导出。\n'
        '随机示例池包含32个单音、23个乐器代码，连续选择不重复上一个示例。\n'
        '三个属性不合成总分；单薄度为探索性参考，参考分不是通用听觉标准。\n'
        '通过pywebview复用系统WebView2，保留独立桌面窗口；不携带Qt或浏览器运行时。\n'
        '音频只在本机内存中处理。首次缺组件安装链接：\n'
        'https://developer.microsoft.com/microsoft-edge/webview2/#download-section\n'
        'https://dotnet.microsoft.com/download/dotnet-framework/net48\n\n'
        '示例来源和许可：_internal/research/CTIS_SOURCE_README.md。\n'
        '第三方运行库许可：THIRD_PARTY_LICENSES目录。\n'
        '命令行验证参数：--headless、--port 端口号。\n'
        '运行诊断日志：%LOCALAPPDATA%/TimbreAnalyzer/logs/desktop.log（不记录音频内容）。\n', encoding='utf-8')
    licenses = output/'THIRD_PARTY_LICENSES'
    licenses.mkdir(exist_ok=True)
    license_packages = ['numpy', 'scipy', 'pyloudnorm', 'pywebview', 'pythonnet', 'clr_loader',
                        'cffi', 'pycparser', 'bottle', 'proxy_tools', 'typing_extensions']
    for package in license_packages:
        distribution = metadata.distribution(package)
        for relative in distribution.files or []:
            if any(part.lower().startswith(('license', 'copying', 'copyright', 'notice')) for part in relative.parts):
                source = Path(distribution.locate_file(relative))
                if source.is_file():
                    target = licenses/package/relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
    for filename in ('LICENSE_PYTHON.txt', 'LICENSE.txt', 'LICENSE'):
        source = Path(sys.base_prefix)/filename
        if source.is_file():
            shutil.copyfile(source, licenses/'Python-LICENSE.txt')
            break
    for native in ('libffi', 'openssl'):
        for record in (Path(sys.base_prefix)/'conda-meta').glob(native+'-*.json'):
            package_root = Path(json.loads(record.read_text(encoding='utf-8')).get('link', {}).get('source', ''))
            for source in (package_root/'info/licenses').rglob('*'):
                if source.is_file():
                    target = licenses/native/source.relative_to(package_root/'info/licenses')
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
    packages = {dist.metadata['Name']: dist.version for dist in metadata.distributions()}
    manifest = {'platform': platform.platform(), 'architecture': platform.machine(),
                'python': sys.version, 'packages': packages, 'entry': NAME+'.exe',
                'example_count': 32, 'mode': 'PyInstaller onedir windowed, pywebview + system WebView2',
                'files_sha256': {str(p.relative_to(output)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in sorted(output.rglob('*')) if p.is_file()}}
    (output/'build-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    assert not (output/'_internal/PySide6').exists(), 'Qt must not be included in lightweight release'
    archive = APP/'音色分析器-Windows-x64.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for path in sorted(output.rglob('*')):
            if path.is_file():
                bundle.write(path, path.relative_to(output.parent))
    # Build in staging first; the older browser edition may still be open.
    if not installed.is_relative_to(APP):
        raise SystemExit('Install target must remain inside the app directory.')
    shutil.copytree(output, installed, dirs_exist_ok=True)
    (APP/'portable-build.json').write_text(json.dumps({
        'folder': str(installed.relative_to(APP)), 'archive': archive.name,
        'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
        'archive_bytes': archive.stat().st_size,
        'uncompressed_bytes': sum(p.stat().st_size for p in output.rglob('*') if p.is_file()),
        'packages': packages, 'python': sys.version}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Portable release ready: {archive}', flush=True)


if __name__ == '__main__':
    main()
