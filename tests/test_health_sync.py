from app import config

HEAD = 'sep=,\r\ntype,sourceName,sourceVersion,productType,device,startDate,endDate,unit,value,HKWasUserEntered\r\n'


def write_export(root, name, rows):
    folder = root / name / '04_身體組成'
    folder.mkdir(parents=True)
    body = ''.join(f'HKQuantityTypeIdentifierBodyMass,{src},1,"iPhone15,2",,{at},{at},{unit},{value},\r\n'
                   for src, at, unit, value in rows)
    (folder / 'HKQuantityTypeIdentifierBodyMass_x_SimpleHealthExportCSV.csv').write_text(HEAD + body, encoding='utf-8')


def test_health_sync_preview_and_apply(client, tmp_path, monkeypatch):
    root = tmp_path / 'health'
    write_export(root, '2026-12-01_匯出', [
        ('Zepp Life', '2026-09-30 01:00:00 +0000', 'kg', '70.04'),   # 早於體重表第一筆，不同步
        ('Zepp Life', '2026-11-22 23:30:00 +0000', 'kg', '69.26'),   # 台北 11/23 07:30，當天第一筆
        ('InBody', '2026-11-23 03:00:00 +0000', 'kg', '68.0'),
        ('Zepp Life', '2026-11-24 01:00:00 +0000', 'lb', '154.0'),   # 69.85 kg
        ('Zepp Life', '2026-11-25 01:00:00 +0000', 'kg', '69.5'),
    ])
    write_export(root, '2026-12-02_匯出', [('InBody', '2026-11-25 02:00:00 +0000', 'kg', '69.9')])  # 較新的匯出為準
    assert client.get('/api/bodyweight/sync').status_code == 503
    monkeypatch.setenv('HEALTH_DIR', str(root))
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path / 'backups'))
    config.get_settings.cache_clear()
    client.post('/api/bodyweight', json={'date': '2026-10-01', 'weight_kg': 71})
    client.post('/api/bodyweight', json={'date': '2026-11-23', 'weight_kg': 69.5})
    plan = client.get('/api/bodyweight/sync').json()
    assert plan['latest'] == '2026-11-25'
    assert [(r['date'], r['weight_kg'], r['note']) for r in plan['add']] == [
        ('2026-11-24', 69.9, 'Apple 健康（Zepp Life）'), ('2026-11-25', 69.9, 'Apple 健康（InBody）')]
    assert [(r['date'], r['old_weight_kg'], r['weight_kg']) for r in plan['update']] == [('2026-11-23', 69.5, 69.3)]
    assert client.get('/api/bodyweight').json()[-1]['date'] == '2026-11-23'  # 預覽不寫入
    assert client.post('/api/bodyweight/sync').json() == {'added': 2, 'updated': 1, 'latest': '2026-11-25'}
    assert len(list((tmp_path / 'backups').glob('before-bodyweight-sync-*.db'))) == 1
    rows = {r['date']: r['weight_kg'] for r in client.get('/api/bodyweight').json()}
    assert rows == {'2026-10-01': 71, '2026-11-23': 69.3, '2026-11-24': 69.9, '2026-11-25': 69.9}
    assert client.get('/api/bodyweight/sync').json()['add'] == []


def use_health(monkeypatch, tmp_path, root):
    monkeypatch.setenv('HEALTH_DIR', str(root))
    monkeypatch.setenv('BACKUP_DIR', str(tmp_path / 'backups'))
    config.get_settings.cache_clear()


def test_health_sync_skips_bad_rows_and_is_idempotent(client, tmp_path, monkeypatch):
    root = tmp_path / 'health'
    write_export(root, '2026-12-01_匯出', [
        ('Zepp Life', 'not-a-date', 'kg', '70'),
        ('Zepp Life', '2026-11-20 01:00:00 +0000', 'kg', 'abc'),
        ('Zepp Life', '2026-11-21 01:00:00 +0000', 'kg', '0'),
        ('Zepp Life', '2026-11-22 01:00:00 +0000', 'kg', '68.44'),
    ])
    other = root / '2026-12-01_匯出' / '04_身體組成' / 'HKQuantityTypeIdentifierBodyMassIndex_x.csv'
    other.write_text(HEAD + 'HKQuantityTypeIdentifierBodyMassIndex,Zepp,1,"x",,2026-11-23 01:00:00 +0000,x,count,22,\r\n')
    use_health(monkeypatch, tmp_path, root)
    plan = client.get('/api/bodyweight/sync').json()
    assert [(r['date'], r['weight_kg']) for r in plan['add']] == [('2026-11-22', 68.4)]  # BMI 檔不算體重
    assert client.post('/api/bodyweight/sync').json()['added'] == 1
    backups = list((tmp_path / 'backups').glob('before-bodyweight-sync-*.db'))
    again = client.post('/api/bodyweight/sync').json()
    assert again == {'added': 0, 'updated': 0, 'latest': '2026-11-22'}
    assert list((tmp_path / 'backups').glob('before-bodyweight-sync-*.db')) == backups  # 沒變更就不備份


def test_health_sync_empty_folder_and_backup_rotation(client, tmp_path, monkeypatch):
    root = tmp_path / 'health'
    root.mkdir()
    use_health(monkeypatch, tmp_path, root)
    assert client.get('/api/bodyweight/sync').json() == {'latest': None, 'add': [], 'update': []}
    backups = tmp_path / 'backups'
    backups.mkdir(exist_ok=True)
    for i in range(12):
        (backups / f'before-bodyweight-sync-20260101-0000{i:02d}.db').write_bytes(b'')
    (backups / 'training-2026-01-01.db').write_bytes(b'')
    write_export(root, '2026-12-01_匯出', [('Zepp Life', '2026-11-22 01:00:00 +0000', 'kg', '68')])
    client.post('/api/bodyweight/sync')
    kept = sorted(p.name for p in backups.glob('before-bodyweight-sync-*.db'))
    assert len(kept) == 10 and not kept[-1].startswith('before-bodyweight-sync-20260101')
    assert (backups / 'training-2026-01-01.db').exists()  # 每日備份不受影響


def test_health_sync_never_writes_to_healthall(client, tmp_path, monkeypatch):
    root = tmp_path / 'health'
    write_export(root, '2026-12-01_匯出', [('Zepp Life', '2026-11-22 01:00:00 +0000', 'kg', '68')])
    before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob('*') if p.is_file()}
    use_health(monkeypatch, tmp_path, root)
    client.post('/api/bodyweight/sync')
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob('*') if p.is_file()} == before
