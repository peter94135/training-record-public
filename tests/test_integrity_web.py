"""前端靜態一致性：版本號、離線快取清單、檔案存在、JS 語法與元素 ID。"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.config import WEB_DIR

INDEX = (WEB_DIR / 'index.html').read_text()
SW = (WEB_DIR / 'sw.js').read_text()
MANIFEST_TEXT = (WEB_DIR / 'manifest.webmanifest').read_text()
SCRIPTS = sorted(WEB_DIR.glob('*.js'))
JSC = Path('/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc')


def versions(text):
    return set(re.findall(r'\?v=(\d+)', text))


def test_all_cache_busting_versions_match():
    # 改 web 必須一起更新 index.html、manifest、sw.js 的 ?v= 與 CACHE。
    found = versions(INDEX) | versions(SW) | versions(MANIFEST_TEXT)
    assert len(found) == 1, found
    (version,) = found
    assert re.search(r'const CACHE = "training-shell-v(\d+)"', SW).group(1) == version


def test_offline_shell_lists_existing_files_and_every_page_asset():
    shell = re.findall(r'"(/[^"]*)"', SW.split('];')[0])
    for path in shell:
        target = path.split('?')[0].lstrip('/') or 'index.html'
        assert (WEB_DIR / target).is_file(), path
    assets = re.findall(r'(?:src|href)="(/[^"]+)"', INDEX)
    assert assets
    for asset in assets:
        assert (WEB_DIR / asset.split('?')[0].lstrip('/')).is_file(), asset
        assert asset in shell, f'{asset} 不在離線快取清單'
    for script in SCRIPTS:
        if script.name != 'sw.js':
            assert f'/{script.name}?v=' in INDEX, f'{script.name} 沒有被載入'


def test_manifest_is_valid_and_icons_exist():
    manifest = json.loads(MANIFEST_TEXT)
    assert manifest['start_url'] and manifest['display'] == 'standalone'
    for icon in manifest['icons']:
        assert (WEB_DIR / icon['src'].split('?')[0].lstrip('/')).is_file(), icon['src']


@pytest.mark.skipif(not JSC.exists(), reason='需要 macOS JavaScriptCore')
@pytest.mark.parametrize('script', SCRIPTS, ids=lambda p: p.name)
def test_javascript_syntax(script):
    result = subprocess.run([str(JSC), '-e', f'checkSyntax({json.dumps(str(script))})'], capture_output=True, text=True)
    assert result.returncode == 0 and not result.stdout.strip(), result.stdout + result.stderr


def test_static_ids_are_unique_and_referenced_ids_exist():
    static_ids = re.findall(r'\bid="([^"$]+)"', INDEX)
    assert len(static_ids) == len(set(static_ids)), [i for i in static_ids if static_ids.count(i) > 1]
    sources = INDEX + ''.join(p.read_text() for p in SCRIPTS)
    declared = set(re.findall(r'\bid="([A-Za-z][\w-]*)"', sources))
    declared |= set(re.findall(r'\bitem\(\s*"([\w-]+)"', sources))  # 設定頁的列由 item(id, …) 產生
    referenced = set(re.findall(r'\$\("#([A-Za-z][\w-]*)"', sources))
    assert referenced - declared == set()


def test_mobile_inputs_do_not_trigger_ios_zoom():
    css = (WEB_DIR / 'style.css').read_text()
    for rule in re.findall(r'([^{}]*\binput\b[^{}]*)\{([^}]*)\}', css):
        size = re.search(r'font-size:\s*(\d+)px', rule[1])
        assert size is None or int(size.group(1)) >= 16, rule[0].strip()
