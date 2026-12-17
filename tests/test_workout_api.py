from datetime import timedelta
from sqlmodel import select, func
from app.models import *

def exercise(client,**kw):
    return client.post('/api/exercises',json={'name':'深蹲',**kw}).json()

def test_workout_lifecycle(client,session):
    ex=exercise(client)
    w=client.post('/api/workouts',json={}).json()
    assert client.post('/api/workouts',json={}).status_code==409
    w=client.post(f"/api/workouts/{w['id']}/exercises",json={'exercise_id':ex['id']}).json()
    assert len(w['exercises'][0]['sets'])==3
    s=w['exercises'][0]['sets'][0]
    result=client.patch(f"/api/sets/{s['id']}",json={'weight':100,'unit':'lb','reps':8,'done':True}).json()
    assert result['weight_kg']==45.359237 and result['prs']
    reloaded=client.get('/api/workouts/active').json()['exercises'][0]['sets']
    assert {p['type'] for p in reloaded[0]['prs']}=={p['type'] for p in result['prs']}
    assert reloaded[1]['prs']==[]
    assert client.patch(f"/api/sets/{s['id']}",json={'weight':-1}).status_code==422
    assert client.patch(f"/api/sets/{s['id']}",json={'done':None}).status_code==422
    final=client.post(f"/api/workouts/{w['id']}/finish").json()
    assert final['status']=='done' and final['set_count']==1 and len(final['exercises'][0]['sets'])==1
    assert final['prs']
    assert client.get('/api/workouts/active').json() is None
    copied=client.post('/api/workouts',json={'copy_from_workout_id':w['id']}).json()
    cs=copied['exercises'][0]['sets'][0]
    assert cs['weight']==100 and cs['unit']=='lb' and not cs['done']
    # 再做一次後沒打勾就結束：預先帶入的組要被刪掉，沒有任何組的動作也一起移除
    second=exercise(client,name='臥推')
    copied=client.post(f"/api/workouts/{copied['id']}/exercises",json={'exercise_id':second['id']}).json()
    bench=copied['exercises'][1]['sets']
    client.patch(f"/api/sets/{bench[1]['id']}",json={'weight':40,'unit':'kg','reps':5,'done':True})
    for s in bench[2:]: client.patch(f"/api/sets/{s['id']}",json={'weight':40,'unit':'kg','reps':5})
    done=client.post(f"/api/workouts/{copied['id']}/finish").json()
    assert [b['exercise']['name'] for b in done['exercises']]==['臥推'] and done['exercises'][0]['position']==1
    assert [(s['position'],s['weight'],s['reps'],s['done']) for s in done['exercises'][0]['sets']]==[(1,40,5,True)]
    # 編輯已完成的訓練：填了數字但沒打勾的組保留，只刪空白組
    client.post(f"/api/workout-exercises/{done['exercises'][0]['id']}/sets")
    extra=client.get(f"/api/workouts/{copied['id']}").json()['exercises'][0]['sets'][-1]
    client.patch(f"/api/sets/{extra['id']}",json={'weight':42.5,'unit':'kg','reps':4,'done':False})
    blank=client.post(f"/api/workout-exercises/{done['exercises'][0]['id']}/sets").json()
    assert client.patch(f"/api/sets/{blank['id']}",json={'weight':None,'unit':None,'reps':None}).status_code==200
    edited=client.post(f"/api/workouts/{copied['id']}/finish").json()
    assert [(s['weight'],s['done']) for s in edited['exercises'][0]['sets']]==[(40,True),(42.5,False)]
    assert client.delete(f"/api/workouts/{copied['id']}").status_code==200
    assert client.delete(f"/api/workouts/{w['id']}").status_code==200
    assert session.exec(select(func.count(WorkoutSet.id))).one()==0
    assert session.exec(select(func.count(WorkoutExercise.id))).one()==0

def test_backdated_last_and_assisted(client):
    ex=exercise(client,kind='assisted');old=str(today()-timedelta(days=2))
    w=client.post('/api/workouts',json={'date':old}).json();assert w['status']=='done' and w['started_at'] is None
    w=client.post(f"/api/workouts/{w['id']}/exercises",json={'exercise_id':ex['id']}).json();sid=w['exercises'][0]['sets'][0]['id']
    pr=client.patch(f'/api/sets/{sid}',json={'weight':20,'unit':'kg','reps':8,'done':True}).json()['prs']
    assert any(x['type']=='min_assistance' for x in pr)
    new=client.post('/api/workouts',json={}).json()
    new=client.post(f"/api/workouts/{new['id']}/exercises",json={'exercise_id':ex['id']}).json()
    assert new['exercises'][0]['last_date']==old
    assert new['exercises'][0]['last_sets'][0]['weight']==20
    sid=new['exercises'][0]['sets'][0]['id']
    result=client.patch(f'/api/sets/{sid}',json={'weight':0,'unit':'kg','reps':8,'done':True}).json()
    assert result['weight_kg']==0 and any(p['type']=='min_assistance' and p['value']==0 for p in result['prs'])
    assert client.post('/api/workouts',json={'date':str(today()+timedelta(days=1))}).status_code==422

def test_live_workout_volume_pr(client):
    ex=exercise(client)
    w=client.post('/api/workouts',json={'date':str(today()-timedelta(days=1))}).json()
    w=client.post(f"/api/workouts/{w['id']}/exercises",json={'exercise_id':ex['id']}).json()
    sid=w['exercises'][0]['sets'][0]['id']
    client.patch(f'/api/sets/{sid}',json={'weight':50,'unit':'kg','reps':10,'done':True})
    new=client.post('/api/workouts',json={}).json()
    new=client.post(f"/api/workouts/{new['id']}/exercises",json={'exercise_id':ex['id']}).json()
    sets=new['exercises'][0]['sets']
    client.patch(f"/api/sets/{sets[0]['id']}",json={'weight':40,'unit':'kg','reps':8,'done':True})
    result=client.patch(f"/api/sets/{sets[1]['id']}",json={'weight':40,'unit':'kg','reps':8,'done':True}).json()
    assert any(p['type']=='max_workout_volume' and p['value']==640 for p in result['prs'])


def test_swap_and_reorder_blocks(client):
    a=exercise(client,name='臥推');b=exercise(client,name='划船',default_unit='lb');c=exercise(client,name='肩推')
    w=client.post('/api/workouts',json={}).json()
    for ex in (a,b,c): w=client.post(f"/api/workouts/{w['id']}/exercises",json={'exercise_id':ex['id']}).json()
    ids=[x['id'] for x in w['exercises']]
    # 第三個動作移到第一個，其餘依序遞補，順序不重複
    assert client.patch(f"/api/workout-exercises/{ids[2]}",json={'position':1}).status_code==200
    order=client.get(f"/api/workouts/{w['id']}").json()['exercises']
    assert [x['id'] for x in order]==[ids[2],ids[0],ids[1]] and [x['position'] for x in order]==[1,2,3]
    # 超過範圍的位置放到最後
    client.patch(f"/api/workout-exercises/{ids[2]}",json={'position':99})
    assert [x['position'] for x in client.get(f"/api/workouts/{w['id']}").json()['exercises']]==[1,2,3]
    # 換動作：沒有上次紀錄 → 沒打勾的組清空、改用新動作單位；已打勾的組保留
    sets=order[1]['sets']
    client.patch(f"/api/sets/{sets[0]['id']}",json={'weight':40,'unit':'kg','reps':5,'done':True})
    client.patch(f"/api/sets/{sets[1]['id']}",json={'weight':40,'unit':'kg','reps':5})
    assert client.patch(f"/api/workout-exercises/{ids[0]}",json={'exercise_id':b['id']}).status_code==200
    block=next(x for x in client.get(f"/api/workouts/{w['id']}").json()['exercises'] if x['id']==ids[0])
    assert block['exercise']['name']=='划船' and len(block['sets'])==3
    assert [(s['weight'],s['unit'],s['reps']) for s in block['sets']]==[(40,'kg',5),(None,'lb',None),(None,'lb',None)]
    assert client.patch(f"/api/workout-exercises/{ids[0]}",json={'exercise_id':99999}).status_code==404


def test_detail_reports_bodyweight_for_assisted(client):
    ex=exercise(client,name='引體向上 (輔助)',kind='assisted',equipment='輔助')
    w=client.post('/api/workouts',json={}).json()
    assert w['bodyweight'] is None and w['bodyweight_used'] is None
    client.post('/api/bodyweight',json={'date':'2020-01-01','weight_kg':74})
    w=client.get(f"/api/workouts/{w['id']}").json()
    assert w['bodyweight'] is None and w['bodyweight_used']==74
    client.post('/api/bodyweight',json={'date':w['date'],'weight_kg':72})
    w=client.post(f"/api/workouts/{w['id']}/exercises",json={'exercise_id':ex['id']}).json()
    assert w['bodyweight']['weight_kg']==72 and w['bodyweight_used']==72
    s=w['exercises'][0]['sets'][0]
    client.patch(f"/api/sets/{s['id']}",json={'weight':20,'unit':'kg','reps':10,'done':True})
    # 有效負重 = 72 − 20 = 52，容量 520
    assert client.get(f"/api/workouts/{w['id']}").json()['volume']==520


def test_swap_fills_last_numbers(client):
    a=exercise(client,name='腿彎舉A');b=exercise(client,name='腿彎舉B')
    old=client.post('/api/workouts',json={'date':str(__import__('datetime').date.today()-timedelta(days=3))}).json()
    old=client.post(f"/api/workouts/{old['id']}/exercises",json={'exercise_id':b['id']}).json()
    blk=old['exercises'][0]
    client.post(f"/api/workout-exercises/{blk['id']}/sets")
    sets=client.get(f"/api/workouts/{old['id']}").json()['exercises'][0]['sets']
    client.patch(f"/api/sets/{sets[0]['id']}",json={'set_type':'warmup','weight':10,'unit':'kg','reps':15,'done':True})
    for s,(wt,r) in zip(sets[1:],[(20,8),(20,8),(20,7)]):
        client.patch(f"/api/sets/{s['id']}",json={'weight':wt,'unit':'kg','reps':r,'done':True})
    w=client.post('/api/workouts',json={}).json()
    w=client.post(f"/api/workouts/{w['id']}/exercises",json={'exercise_id':a['id']}).json()
    cur=w['exercises'][0]
    client.patch(f"/api/sets/{cur['sets'][0]['id']}",json={'set_type':'warmup','weight':40,'unit':'kg','reps':10})
    for s in cur['sets'][1:]: client.patch(f"/api/sets/{s['id']}",json={'weight':80,'unit':'kg','reps':6})
    client.patch(f"/api/workout-exercises/{cur['id']}",json={'exercise_id':b['id']})
    got=client.get(f"/api/workouts/{w['id']}").json()['exercises'][0]['sets']
    assert [(s['set_type'],s['weight'],s['reps'],s['done']) for s in got]==[('warmup',10,15,False),('normal',20,8,False),('normal',20,8,False)]
