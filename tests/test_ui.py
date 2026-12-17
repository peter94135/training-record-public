"""Mobile-sized Chromium flows against an isolated HTTP service."""
import os
import shutil
import socket
import sys
import subprocess
import time
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright, expect

from app.models import today


@pytest.fixture
def mobile(tmp_path):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    process = subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],
                               env={**os.environ, 'DATA_DIR':str(tmp_path / 'browser-db'), 'BACKUP_DIR':str(tmp_path / 'backups')})
    try:
        with httpx.Client(base_url=base, timeout=5, trust_env=False) as api:
            for _ in range(100):
                try:
                    if api.get('/healthz').is_success:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(.05)
            token=api.post('/api/login',json={'password':'test-pass'}).json()['token']
            api.headers['Authorization']='Bearer '+token
            with sync_playwright() as pw:
                chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
                binary = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or (str(chrome) if chrome.exists() else shutil.which('chromium'))
                browser = pw.chromium.launch(executable_path=binary)
                page = browser.new_page(viewport={'width':390,'height':700}, is_mobile=True, has_touch=True)
                errors = []
                page.on('pageerror',lambda error: errors.append(str(error)))
                yield page, api, base
                browser.close()
                assert errors == []
    finally:
        process.terminate()
        process.wait(timeout=10)


def seed(api):
    ex=api.post('/api/exercises',json={'name':'引體向上','kind':'assisted','muscle_group':'背','default_unit':'lb'}).json()
    previous = api.post('/api/workouts',json={'date':str(today()-timedelta(days=2))}).json()
    def add(w):
        return api.post(f"/api/workouts/{w['id']}/exercises",json={'exercise_id':ex['id']}).json()['exercises'][-1]
    old = add(previous)
    for row, kind, weight in zip(old['sets'],['normal','warmup','normal'],[23,50,27]):
        api.patch(f"/api/sets/{row['id']}",json={'set_type':kind,'done':True,'unit':'lb','weight':weight,'reps':10})
    active=api.post('/api/workouts',json={}).json()
    block=add(active)
    api.patch(f"/api/sets/{block['sets'][0]['id']}",json={'set_type':'warmup'})
    return active, block, add


def login(page, base):
    page.goto(base)
    page.get_by_label('登入密碼').fill('test-pass')
    page.get_by_role('button',name='登入',exact=True).click()
    expect(page.locator('#workout-exercises')).to_be_visible()


def test_units_warmup_copy_and_finish(mobile):
    page,api,base=mobile
    _,block,_=seed(api)
    login(page,base)
    expect(page.locator('[data-bodyweight]')).to_have_count(0)
    rows=page.locator('[data-set]')
    rows.nth(1).locator('[data-done]').click()
    expect(rows.nth(1).locator('[data-done]')).to_have_attribute('aria-pressed','false')
    expect(page.locator('#toast')).to_contain_text('請先填')
    for i in range(3):
        rows.nth(i).locator('[data-last]').click()
    for i, value in enumerate(['50','23','27']):
        expect(rows.nth(i).locator('[data-weight]')).to_have_value(value)
    for field in ('[data-weight]', '[data-reps]'):  # 點數字左側，游標仍跑到最右邊
        box = rows.nth(1).locator(field)
        box.click(position={'x': 4, 'y': 10})
        page.wait_for_timeout(50)
        assert page.evaluate('[document.activeElement.selectionStart, document.activeElement.value.length]') == [2, 2]
        box.click(position={'x': 4, 'y': 10})  # 已在編輯中再點一次也一樣
        page.wait_for_timeout(50)
        assert page.evaluate('document.activeElement.selectionStart') == 2
    page.locator('[data-block-menu]').click()
    page.get_by_role('button',name='kg',exact=True).click()
    expect(page.locator('[data-block-unit="kg"]')).to_have_attribute('aria-pressed','true')
    page.locator('#sheet-close').click()
    expect(page.locator('.weight-heading')).to_have_text('輔助 kg')
    page.reload()
    expect(rows.nth(1).locator('[data-weight]')).to_have_value('23')
    expect(page.locator('.weight-heading')).to_have_text('輔助 kg')
    rows.nth(1).locator('[data-done]').click()
    expect(page.locator('#rest')).to_be_visible()
    page.locator('#rest-plus').click()
    page.locator('#rest-skip').click()
    expect(page.locator('#rest')).to_be_hidden()
    page.on('dialog',lambda dialog: dialog.accept())
    page.locator('#finish-workout').click()
    expect(page.locator('#sheet-body')).to_contain_text('最小輔助')
    expect(page.locator('#sheet-body')).not_to_contain_text('次 kg')
    page.locator('#sheet-close').click()
    page.locator('[data-tab="stats"]').click()
    expect(page.locator('#exercise-trend')).to_contain_text('最低輔助重量')
    page.locator('#edit-goals').click()
    page.get_by_label('背',exact=True).fill('8')
    page.get_by_role('button',name='儲存目標').click()
    expect(page.locator('#goal-rows')).to_contain_text('還差')
    assert api.get('/api/stats/goals').json()=={'背':8}


def test_editor_preserves_scroll_with_multiple_cards(mobile):
    page,api,base=mobile
    w,_,add=seed(api)
    for _ in range(4):
        add(w)
    login(page,base)
    expect(page.locator('[data-bodyweight]')).to_have_count(0)
    button=page.locator('[data-add-set]').nth(3)
    button.scroll_into_view_if_needed()
    before=page.evaluate('scrollY')
    assert before > 200
    button.click()
    expect(page.locator('[data-we]').nth(3).locator('[data-set]')).to_have_count(4)
    assert abs(page.evaluate('scrollY')-before)<80
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def test_offline_shell_can_load_api_javascript(mobile):
    page, _, base = mobile
    page.goto(base)
    page.evaluate('navigator.serviceWorker.ready')
    page.wait_for_function('navigator.serviceWorker.controller !== null')
    page.context.set_offline(True)
    page.reload()
    assert page.evaluate("typeof api") == 'function'
    expect(page.get_by_label('登入密碼')).to_be_visible()


def test_every_screen_fits_phone_width_without_errors(mobile):
    page, api, base = mobile
    seed(api)
    login(page, base)
    fits = lambda: page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert fits()
    page.locator('[data-tab="records"]').click()
    page.locator('[data-mode="list"]').click()
    page.locator('#prev-month').click()
    page.locator('[data-tab="records"]').click()
    assert fits()
    page.locator('[data-tab="exercises"]').click()
    page.locator('[data-exercise]').first.click()
    expect(page.locator('#edit-exercise')).to_be_visible()
    # 輔助 PR 依器材單位（lb）顯示，並標出是哪個輔助重量。
    expect(page.locator('.pr-list')).to_contain_text('23 lb')
    expect(page.locator('.pr-list')).to_contain_text('−23 lb × 10')
    assert fits()
    page.locator('[data-tab="stats"]').click()
    for period, caption in (('quarter', '季'), ('year', '年'), ('all', '全部紀錄'), ('month', '月')):
        page.locator(f'[data-period="{period}"]').click()
        expect(page.locator('.period-nav')).to_contain_text(caption)
        assert fits()
    page.locator('#prev-period').click()
    expect(page.locator('#next-period')).to_be_enabled()
    page.locator('#next-period').click()
    expect(page.locator('#next-period')).to_be_disabled()
    page.locator('[data-weekly="volume"]').click()
    expect(page.locator('#weekly-chart h2')).to_contain_text('容量')
    page.locator('[data-tab="settings"]').click()
    page.locator('#sync-health').click()
    expect(page.locator('#toast')).to_contain_text('HealthAll')  # 測試服務沒掛載 HealthAll
    assert fits()


def test_starting_a_workout_reminds_to_start_apple_watch(mobile):
    page, api, base = mobile
    active, _, _ = seed(api)
    login(page, base)
    sheet = page.locator('#sheet')
    expect(sheet).to_be_hidden()  # 回到進行中的訓練不提醒
    api.delete(f"/api/workouts/{active['id']}")
    page.reload()
    for start in ('#start-workout', '[data-repeat]'):  # 空白訓練、再做一次
        page.locator(start).first.click()
        expect(sheet).to_contain_text('Apple Watch')
        box, view = sheet.bounding_box(), page.viewport_size  # 提醒在畫面正中間
        assert abs(box['x'] + box['width'] / 2 - view['width'] / 2) <= 1
        assert abs(box['y'] + box['height'] / 2 - view['height'] / 2) <= 1
        page.locator('#watch-ready').click()
        expect(sheet).to_be_hidden()
        expect(page.locator('#workout-exercises')).to_be_attached()
        page.reload()
        expect(page.locator('#workout-exercises')).to_be_attached()
        expect(sheet).to_be_hidden()
        page.locator('#edit-workout-info').click()  # 其他面板仍貼在底部
        box = sheet.bounding_box()
        assert abs(box['y'] + box['height'] - view['height']) <= 1
        api.delete(f"/api/workouts/{api.get('/api/workouts/active').json()['id']}")
        page.reload()


def test_progress_hint_when_every_set_reached_last_reps(mobile):
    page, api, base = mobile
    active, _, add = seed(api)
    ex = api.post('/api/exercises', json={'name': '臀推', 'kind': 'weight_reps', 'muscle_group': '臀', 'default_unit': 'lb'}).json()
    previous = next(w for w in api.get('/api/workouts').json() if w['id'] != active['id'])
    block = api.post(f"/api/workouts/{previous['id']}/exercises", json={'exercise_id': ex['id']}).json()['exercises'][-1]
    for row, reps in zip(block['sets'], [10, 10, 11]):
        api.patch(f"/api/sets/{row['id']}", json={'done': True, 'unit': 'lb', 'weight': 105, 'reps': reps})
    api.post(f"/api/workouts/{active['id']}/exercises", json={'exercise_id': ex['id']})
    login(page, base)
    hints = page.locator('.progress-hint')
    expect(hints).to_have_count(1)  # 引體向上上次重量不同，不提示
    expect(page.locator('[data-we]').nth(1).locator('.progress-hint')).to_have_text('上次 3 組 105 lb 都做到 10 下，可以加到 110 lb')
    cases = page.evaluate("""() => {
      const ex = (kind, unit = 'kg') => ({ kind, default_unit: unit });
      const s = (weight, reps, extra = {}) => ({ set_type: 'normal', done: true, weight, reps, unit: 'kg', ...extra });
      const hint = (kind, sets, step) => progressHint({ exercise: ex(kind), last_sets: sets }, step);
      return [
        hint('weight_reps', [s(20, 15, { set_type: 'warmup' }), s(80, 6), s(80, 6), s(80, 6), s(60, 12, { set_type: 'drop' })]),
        hint('weight_reps', [s(70, 10), s(70, 9)]),
        hint('weight_reps', [s(70, 10), s(72.5, 10)]),
        hint('weight_reps', [s(70, 10), s(70, 10, { done: false })]),
        hint('weight_reps', [s(70, 10)]),
        hint('weight_reps', [s(34.5, 10), s(34.5, 10)], 1.25),
        hint('weight_reps', [s(0, 10), s(0, 10)]),
        hint('assisted', [s(12, 10), s(12, 10)]),
        hint('assisted', [s(0, 10), s(0, 10)]),
        hint('bodyweight_reps', [s(null, 15), s(null, 15)]),
      ];
    }""")
    assert cases == [
        '上次 3 組 80 kg 都做到 6 下，可以加到 82.5 kg', None, None, None, None,
        '上次 2 組 34.5 kg 都做到 10 下，可以加到 35.75 kg', '上次 2 組 0 kg 都做到 10 下，可以加到 2.5 kg',
        '上次 2 組輔助 12 kg 都做到 10 下，可以試著減輕輔助', None, None]
    api.post(f"/api/workouts/{active['id']}/finish")
    page.evaluate(f"editWorkout({active['id']})")  # 已結束的訓練（編輯紀錄）不顯示提示
    expect(page.locator('.title-button')).to_be_visible()
    expect(page.get_by_text('編輯訓練')).to_be_visible()
    expect(hints).to_have_count(0)


def test_start_screen_suggests_the_split_trained_longest_ago(mobile):
    page, api, base = mobile
    active, _, _ = seed(api)
    api.delete(f"/api/workouts/{active['id']}")
    ex = api.post('/api/exercises', json={'name': '臥推', 'kind': 'weight_reps', 'muscle_group': '胸'}).json()
    def past(name, days, weight=None):
        w = api.post('/api/workouts', json={'date': str(today() - timedelta(days=days)), 'name': name}).json()
        if weight is not None:
            block = api.post(f"/api/workouts/{w['id']}/exercises", json={'exercise_id': ex['id']}).json()['exercises'][-1]
            for row in block['sets']:
                api.patch(f"/api/sets/{row['id']}", json={'done': True, 'weight': weight, 'reps': 6})
        return w
    past('胸', 10, 57.5); past('胸', 4, 60); past('背', 9); past('背', 3)
    past('腿', 5)  # 近 6 週只出現一次，不算固定部位
    past('肩', 60); past('肩', 50)  # 超過 6 週
    page.goto(base)
    page.get_by_label('登入密碼').fill('test-pass')
    page.get_by_role('button', name='登入', exact=True).click()
    expect(page.locator('#rotation-next')).to_contain_text('胸')
    expect(page.locator('#rotation-next')).to_contain_text('4 天前')
    expect(page.locator('.rotation-card .chip')).to_have_count(1)
    expect(page.locator('.rotation-card .chip')).to_contain_text('背3 天前')
    page.locator('#rotation-next').click()
    page.locator('#watch-ready').click()
    expect(page.locator('.title-button')).to_contain_text('胸')
    expect(page.locator('[data-weight]')).to_have_count(3)
    for i in range(3):  # 帶入上次（4 天前）的數字，尚未打勾
        expect(page.locator('[data-weight]').nth(i)).to_have_value('60')
        expect(page.locator('[data-reps]').nth(i)).to_have_value('6')
        expect(page.locator('[data-done]').nth(i)).to_have_attribute('aria-pressed', 'false')
    order = page.evaluate("""() => rotation([
      { id: 5, name: ' 胸 ', date: '2026-12-01' }, { id: 6, name: '胸', date: '2026-12-08' },
      { id: 3, name: '背', date: '2026-12-08' }, { id: 1, name: '背', date: '2026-12-02' },
      { id: 7, name: '腿', date: '2026-12-12' }, { id: 8, name: '腿', date: '2026-12-09' },
    ], '2026-12-10').map((g) => [g.name, g.id, g.days])""")
    assert order == [['背', 3, 2], ['胸', 6, 2]]  # 同一天依 id；明天以後與只出現一次的都不算


def test_workout_detail_actions_stay_visible_while_scrolling(mobile):
    page, api, base = mobile
    _, _, add = seed(api)
    old = next(w for w in api.get('/api/workouts').json())
    for _ in range(4):
        add(old)
    login(page, base)
    page.locator('[data-tab="records"]').click()
    page.locator('[data-mode="list"]').click()
    if not page.locator(f"[data-workout=\"{old['id']}\"]").count():
        page.locator('#prev-month').click()  # 前天可能在上個月
    page.locator(f"[data-workout=\"{old['id']}\"]").first.click()
    bar = page.locator('.detail-bar')
    expect(bar).to_be_visible()

    def check(limit):
        for where in ('0', 'document.body.scrollHeight / 2', 'document.body.scrollHeight'):
            page.evaluate(f'scrollTo(0, {where})')
            page.wait_for_timeout(100)
            box = bar.bounding_box()
            assert box['y'] > 100 and box['y'] + box['height'] <= page.locator(limit).bounding_box()['y'], where
        last = page.locator('#main .card').last.bounding_box()
        assert last['y'] + last['height'] <= box['y']  # 捲到底時不遮住最後一個動作
        for name in ('#save-routine', '#delete-history'):  # 這兩個留在頁尾，捲到底才完整出現
            end = page.locator(name).bounding_box()
            assert box['y'] + box['height'] <= end['y'] and end['y'] + end['height'] <= page.locator(limit).bounding_box()['y']
    assert page.evaluate('document.body.scrollHeight > innerHeight + 200')
    check('.tabbar')
    page.evaluate('scrollTo(0, 0)')
    assert page.locator('#delete-history').bounding_box()['y'] > page.viewport_size['height']
    page.evaluate('startRest(600)')  # 休息計時出現時，操作列往上讓開
    check('#rest')
    page.locator('#rest-skip').click()
    page.evaluate('scrollTo(0, 0)')
    page.locator('#edit-history').click()
    expect(page.locator('#workout-exercises')).to_be_visible()
