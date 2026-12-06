"""Lightweight pywebview/WebView2 desktop window with a window-owned local service."""
import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import multiprocessing
import os
from pathlib import Path
import sys
from windows_runtime import check_runtime, WEBVIEW2_URL, DOTNET_URL


def configure_logging():
    folder = Path(os.environ.get('LOCALAPPDATA', Path.home()))/'TimbreAnalyzer/logs'
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder/'desktop.log', maxBytes=1024*1024, backupCount=2, encoding='utf-8')
    logging.basicConfig(level=logging.INFO, handlers=[handler], format='%(asctime)s %(levelname)s %(message)s')
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w', encoding='utf-8')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w', encoding='utf-8')


def message(text, title='三维音色分析', question=False):
    import ctypes
    return ctypes.windll.user32.MessageBoxW(None, text, title, 0x24 if question else 0x10)


def run_desktop(port=0):
    runtime = check_runtime()
    logging.info('Desktop prerequisite check: %s', runtime)
    if not runtime['ready']:
        import webbrowser
        component = runtime['missing'][0]
        url = DOTNET_URL if '.NET' in component else WEBVIEW2_URL
        answer = message(f'需要先安装 {component}。\n\n软件无需安装Python；首次使用前需要上述Windows运行组件。\n安装后请重新打开分析器。\n\n是否打开微软官方下载页面？', question=True)
        if answer == 6:
            webbrowser.open(url)
        return 2
    os.environ['PYTHONNET_RUNTIME'] = 'netfx'
    import webview
    from local_service import LocalService
    webview.settings['ALLOW_DOWNLOADS'] = True
    webview.settings['ALLOW_FILE_URLS'] = False
    webview.settings['OPEN_DEVTOOLS_IN_DEBUG'] = False
    with LocalService(port) as service:
        window = webview.create_window('三维音色分析', service.url,
                                       width=1280, height=900, min_size=(860, 640),
                                       background_color='#f4f7f8', text_select=True)

        def renderer_ready(renderer):
            if renderer != 'edgechromium':
                logging.error('Refused unsupported renderer: %s', renderer)
                message('WebView2未能启动。请安装或修复Microsoft Edge WebView2 Runtime后重试。')
                return False
            logging.info('Desktop renderer=%s service=%s', renderer, service.url)

        window.events.initialized += renderer_ready
        window.events.closing += service.close
        try:
            webview.start(gui='edgechromium', debug=False, private_mode=True,
                          localization={'global.quitConfirmation': '确认退出分析器？',
                                        'windows.fileFilter.allFiles': '所有文件'})
            return 0
        finally:
            service.close()
            logging.info('Desktop window and local service stopped')


def main():
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(description='WebView2桌面音色分析器')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--headless', '--no-browser', dest='headless', action='store_true', help='只启动本机接口，用于验证')
    parser.add_argument('--check-runtime', action='store_true', help='检测Windows运行组件后退出')
    parser.add_argument('--report-path', type=Path, help='运行组件检测结果JSON保存位置')
    args = parser.parse_args()
    configure_logging()
    if args.check_runtime:
        result = check_runtime()
        if args.report_path:
            args.report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        logging.info('Runtime diagnostic: %s', result)
        return 0 if result['ready'] else 2
    if args.headless:
        from local_service import LocalService
        with LocalService(args.port) as service:
            logging.info('Headless verification service: %s', service.url)
            try:
                service.thread.join()
            except KeyboardInterrupt:
                pass
        return 0
    return run_desktop(args.port)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as error:
        logging.exception('Desktop application failed')
        message(f'分析器未能启动：{error}\n\n诊断日志：%LOCALAPPDATA%/TimbreAnalyzer/logs/desktop.log')
        sys.exit(1)
