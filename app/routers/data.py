import io
import json
import sqlite3
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import Response, StreamingResponse
from sqlmodel import Session, select, func
from app.models import Workout, WorkoutExercise, Exercise
from app.auth import require_auth
from app.config import get_settings
from app.db import get_session
from app.models import BodyWeight, Setting, WorkoutSet, today
from app.schemas import BodyWeightIn, SettingsIn, Batch
from app.routers.common import get_or_404
from app.routers.workouts import apply_set
from app.services import health_sync
from app.services.backup import snapshot
from app.services.importer import import_csv
from app.services.exporter import export_csv
from app.services.metrics import incomplete
from app.services.stats import Snapshot

router=APIRouter(prefix='/api',dependencies=[Depends(require_auth)])

@router.get('/settings')
def settings(session:Session=Depends(get_session)):
    defaults=SettingsIn().model_dump()
    for key in defaults:
        s=session.get(Setting,key)
        if s:defaults[key]=json.loads(s.value)
    return defaults

@router.patch('/settings')
def patch_settings(body:SettingsIn,session:Session=Depends(get_session)):
    for key,val in body.model_dump().items():
        row=session.get(Setting,key) or Setting(key=key,value='')
        row.value=json.dumps(val);session.add(row)
    session.commit();return body

@router.get('/bodyweight')
def list_bodyweight(session:Session=Depends(get_session)):
    return session.exec(select(BodyWeight).order_by(BodyWeight.date)).all()

@router.post('/bodyweight')
def record_bodyweight(body:BodyWeightIn,session:Session=Depends(get_session)):
    if body.date>today():raise HTTPException(422,'體重日期不能在未來')
    row=session.exec(select(BodyWeight).where(BodyWeight.date==body.date)).first()
    if row:
        for k,v in body.model_dump().items():setattr(row,k,v)
    else:row=BodyWeight(**body.model_dump())
    session.add(row);session.commit();session.refresh(row);return row

def health_changes(session):
    root = get_settings().health_dir
    try:
        if root is None:
            raise FileNotFoundError
        return health_sync.plan(session, root)
    except FileNotFoundError:
        raise HTTPException(503, '找不到 HealthAll 資料夾，請確認容器有掛載 HEALTH_DIR')

@router.get('/bodyweight/sync')
def preview_health_sync(session:Session=Depends(get_session)):
    return health_changes(session)

@router.post('/bodyweight/sync')
def run_health_sync(session:Session=Depends(get_session)):
    changes = health_changes(session)
    if changes['add'] or changes['update']:
        settings = get_settings()
        if settings.backup_dir:
            # 改動前先用 backup API 存一份，只保留最近 10 份同步前備份。
            stamp = datetime.now(ZoneInfo(settings.tz)).strftime('%Y%m%d-%H%M%S')
            snapshot(settings.db_path, settings.backup_dir / f'before-bodyweight-sync-{stamp}.db')
            for old in sorted(settings.backup_dir.glob('before-bodyweight-sync-*.db'))[:-10]:
                old.unlink(missing_ok=True)
        health_sync.apply(session, changes)
    return {'added': len(changes['add']), 'updated': len(changes['update']), 'latest': changes['latest']}

@router.delete('/bodyweight/{id}')
def delete_bodyweight(id:int,session:Session=Depends(get_session)):
    session.delete(get_or_404(session,BodyWeight,id));session.commit();return {'ok':True}

@router.get('/sets/missing')
def missing_sets(exercise_id:int|None=None,session:Session=Depends(get_session)):
    missing = (select(WorkoutSet.id).join(WorkoutExercise).join(Exercise)
               .where(WorkoutSet.done, (WorkoutSet.reps == None) | ((WorkoutSet.weight == None) & (Exercise.kind != 'bodyweight_reps'))))
    block_ids = select(WorkoutSet.workout_exercise_id).where(WorkoutSet.id.in_(missing))
    workout_ids = select(WorkoutExercise.workout_id).where(WorkoutExercise.id.in_(block_ids))
    snap=Snapshot(session, workout_filter=(Workout.status == 'done') & Workout.id.in_(workout_ids))
    workouts=[];exercises={};remaining=0
    for w in sorted(snap.select(),key=lambda w:(w.date,w.id)):
        for we in snap.blocks[w.id]:
            ex=snap.exercises[we.exercise_id];sets=[s for s in snap.sets[we.id] if incomplete(s,ex.kind)]
            if not sets:continue
            remaining+=len(sets)
            item=exercises.setdefault(ex.id,{'id':ex.id,'name':ex.name,'kind':ex.kind,'default_unit':ex.default_unit,'remaining':0})
            item['remaining']+=len(sets)
            if exercise_id is None or exercise_id==ex.id:
                workouts.append({'workout_id':w.id,'date':str(w.date),'name':w.name,'workout_exercise_id':we.id,
                    'exercise_id':ex.id,'exercise_name':ex.name,'kind':ex.kind,'note':we.note,'unit':ex.default_unit,
                    'sets':[s.model_dump(mode='json') for s in sets]})
    baseline=session.get(Setting,'missing_total')
    return {'total':max(int(baseline.value) if baseline else 0,remaining),'remaining':remaining,'exercises':list(exercises.values()),'workouts':workouts}

@router.patch('/sets/batch')
def batch_sets(body:Batch,session:Session=Depends(get_session)):
    # Validate every ID before mutating; one transaction for the full batch.
    rows=[get_or_404(session,WorkoutSet,item.id) for item in body.sets]
    try:
        for item,row in zip(body.sets,rows):apply_set(session,row,item.model_dump(exclude_unset=True,exclude={'id'}))
        session.commit()
    except Exception:session.rollback();raise
    remaining = session.exec(select(func.count(WorkoutSet.id)).select_from(WorkoutSet)
        .join(WorkoutExercise).join(Exercise).join(Workout, Workout.id == WorkoutExercise.workout_id)
        .where(Workout.status == 'done', WorkoutSet.done == True,
               (WorkoutSet.reps == None) | ((WorkoutSet.weight == None) & (Exercise.kind != 'bodyweight_reps')))).one()
    return {'updated':len(rows), 'remaining':remaining}

@router.post('/import/fitfit')
async def import_fitfit(file:UploadFile=File(...),session:Session=Depends(get_session)):
    content=await file.read(20*1024*1024+1)
    if len(content)>20*1024*1024:raise HTTPException(413,'CSV 上限為 20 MB')
    try:return import_csv(session,content)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc

@router.get('/export/csv')
def csv_export(session:Session=Depends(get_session)):
    return Response(export_csv(session),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="training-record.csv"'})

@router.get('/export/backup')
def backup():
    # sqlite backup API includes WAL pages and provides a consistent snapshot.
    with tempfile.TemporaryDirectory() as folder:
        target=Path(folder)/'training.db'
        with sqlite3.connect(get_settings().db_path) as source, sqlite3.connect(target) as dest:
            source.backup(dest)
        content=target.read_bytes()
    return StreamingResponse(io.BytesIO(content),media_type='application/vnd.sqlite3',headers={'Content-Disposition':'attachment; filename="training-backup.db"'})
