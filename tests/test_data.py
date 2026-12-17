import sqlite3
from datetime import date
import pytest
from sqlmodel import select, SQLModel, Session, create_engine
from app.models import WorkoutSet, Exercise, WorkoutExercise, RoutineExercise
from app.services.importer import import_csv
from app.services.exporter import export_csv
from test_metrics_import import sample

def test_batch_atomic_partial_and_effective(client,session):
    import_csv(session,sample());data=client.get('/api/sets/missing').json();assert data['remaining']==1
    sid=data['workouts'][0]['sets'][0]['id'];ex_id=data['exercises'][0]['id']
    assert client.patch('/api/sets/batch',json={'sets':[{'id':sid,'weight':20,'unit':'kg'},{'id':999999,'weight':20}]}).status_code==404
    session.expire_all();assert session.get(WorkoutSet,sid).weight is None
    assert client.patch('/api/sets/batch',json={'sets':[{'id':sid,'weight':20,'unit':'kg'}]}).json()['remaining']==1
    assert client.get('/api/sets/missing').json()['workouts'][0]['sets'][0]['weight']==20
    assert client.patch('/api/sets/batch',json={'sets':[{'id':sid,'reps':8}]}).json()['remaining']==0
    hist=client.get(f'/api/exercises/{ex_id}/history').json()
    assert hist['pr']['min_assistance']==20 and hist['pr']['max_set_volume']==432
    assert client.get('/api/stats/summary').json()['volume']==432
    assert client.patch('/api/sets/batch',json={'sets':[{'id':sid}]*501}).status_code==422
    assert client.patch('/api/sets/batch',json={'sets':[{'id':sid},{'id':sid}]}).status_code==422
    assert b'20.0,metric,8' in client.get('/api/export/csv').content

def test_routines_merge_and_backup(client,session,tmp_path):
    import_csv(session,sample());w=client.get('/api/workouts').json()[0]
    r=client.post(f"/api/routines/from-workout/{w['id']}").json();assert len(r['exercises'])==2
    r=client.patch(f"/api/routines/{r['id']}",json={'name':'新課表','exercises':[{'exercise_id':r['exercises'][0]['exercise_id'],'target_sets':4,'target_reps':8}]}).json()
    new=client.post('/api/workouts',json={'routine_id':r['id']}).json();assert len(new['exercises'][0]['sets'])==4
    source=r['exercises'][0]['exercise_id'];target=client.post('/api/exercises',json={'name':'肩推機'}).json()
    assert client.post(f'/api/exercises/{source}/merge',json={'into_id':target['id']}).status_code==200
    session.expire_all();assert session.get(Exercise,source) is None
    assert session.exec(select(RoutineExercise)).one().exercise_id==target['id']
    assert client.post('/api/bodyweight',json={'date':'2026-01-01','weight_kg':75}).status_code==200
    assert len(client.get('/api/bodyweight').json())==1
    assert client.patch('/api/settings',json={'default_unit':'lb','rest_seconds':120,'weight_step':5}).json()['rest_seconds']==120
    assert client.get('/api/settings').json()['default_unit']=='lb'
    path=tmp_path/'backup.db';path.write_bytes(client.get('/api/export/backup').content)
    with sqlite3.connect(path) as conn:
        assert conn.execute('pragma integrity_check').fetchone()[0]=='ok'
        assert conn.execute('select count(*) from workout').fetchone()[0]==2
    assert client.delete(f"/api/routines/{r['id']}").status_code==200
    assert not session.exec(select(RoutineExercise)).all()
