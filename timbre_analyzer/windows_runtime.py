"""Read-only prerequisite detection for the lightweight Windows desktop shell."""
import sys

WEBVIEW2_URL = 'https://developer.microsoft.com/microsoft-edge/webview2/#download-section'
DOTNET_URL = 'https://dotnet.microsoft.com/download/dotnet-framework/net48'
RUNTIME_KEY = r'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
DOTNET_KEY = r'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full'


def _registry_value(hive, key, name, view):
    import winreg
    try:
        with winreg.OpenKey(getattr(winreg, hive), key, 0, winreg.KEY_READ | view) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def _version(value):
    try:
        parts = tuple(int(p) for p in str(value).split('.'))
        return parts if len(parts) == 4 and all(p >= 0 for p in parts) else None
    except (TypeError, ValueError):
        return None


def check_runtime():
    if sys.platform != 'win32':
        return {'ready': False, 'webview2_version': None, 'dotnet_release': 0, 'missing': ['Windows x64']}
    import winreg
    versions, releases = [], []
    for hive in ('HKEY_CURRENT_USER', 'HKEY_LOCAL_MACHINE'):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            raw = _registry_value(hive, RUNTIME_KEY, 'pv', view)
            version = _version(raw)
            if version and version > (0, 0, 0, 0):
                versions.append(version)
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        raw = _registry_value('HKEY_LOCAL_MACHINE', DOTNET_KEY, 'Release', view)
        if isinstance(raw, int):
            releases.append(raw)
    latest = max(versions, default=None)
    release = max(releases, default=0)
    missing = []
    if release < 528040:
        missing.append('Microsoft .NET Framework 4.8')
    if latest is None or latest < (100, 0, 0, 0):  # UI uses modern APIs including Array.at.
        missing.append('Microsoft Edge WebView2 Runtime')
    return {'ready': not missing,
            'webview2_version': '.'.join(map(str, latest)) if latest else None,
            'dotnet_release': release, 'missing': missing}
