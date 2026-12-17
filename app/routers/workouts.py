import calendar
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select, func
from app.auth import require_auth
from app.db import get_session
from app.models import Workout
from app.services.stats import Snapshot
from app.routers.common import get_or_404

router=APIRouter(prefix='/api',dependencies=[Depends(require_auth)])

@router.get('/workouts')
def list_workouts(month: str | None=None, start: date | None=Query(None,alias='from'), end: date | None=Query(None,alias='to'), exercise_id: int | None=None, limit: int | None=Query(None, ge=1, le=500), session: Session=Depends(get_session)):
    if month:
        try:
            y,m=map(int,month.split('-')); start=date(y,m,1); end=date(y,m,calendar.monthrange(y,m)[1])
        except ValueError: raise HTTPException(422,'月份格式必須為 YYYY-MM')
    conditions = [Workout.status == 'done']
    if start: conditions.append(Workout.date >= start)
    if end: conditions.append(Workout.date <= end)
    if exercise_id is not None:
        conditions.append(Workout.id.in_(select(WorkoutExercise.workout_id).where(WorkoutExercise.exercise_id == exercise_id)))
    from sqlalchemy import and_
    scope = and_(*conditions)
    if limit is not None:
        recent = select(Workout.id).where(scope).order_by(Workout.date.desc(), Workout.id.desc()).limit(limit)
        scope = Workout.id.in_(recent)
    snap = Snapshot(session, workout_filter=scope)
    return [snap.summary(w) for w in snap.select(start,end,exercise_id)]

@router.get('/workouts/active')
def active_workout(session: Session=Depends(get_session)):
    w=session.exec(select(Workout).where(Workout.status=='active')).first()
    return with_set_prs(session,w) if w else None

@router.get('/workouts/{id}')
def workout_detail(id: int, session: Session=Depends(get_session)):
    return with_set_prs(session,get_or_404(session,Workout,id))

from zoneinfo import ZoneInfo
from sqlalchemy.exc import IntegrityError
from app.models import WorkoutExercise, WorkoutSet, Exercise, Routine, RoutineExercise, Setting, now, today
from app.schemas import Unit, WorkoutCreate, WorkoutPatch, AddExercise, BlockPatch, SetPatch
from app.services.metrics import to_kg, records, broken_records, merge_records, LB_KG


def apply_set(session,s,patch):
    for key,value in patch.items(): setattr(s,key,value)
    if s.weight is not None and not s.unit:
        we=session.get(WorkoutExercise,s.workout_exercise_id)
        s.unit=session.get(Exercise,we.exercise_id).default_unit
    s.weight_kg=to_kg(s.weight,s.unit)
    s.completed_at=(s.completed_at or now()) if s.done else None
    session.add(s)
    we=session.get(WorkoutExercise,s.workout_exercise_id)
    w=session.get(Workout,we.workout_id);w.updated_at=now();session.add(w)


def latest_workout(session, exercise_id, before):
    return session.exec(select(Workout.id).join(WorkoutExercise).where(
        WorkoutExercise.exercise_id == exercise_id, Workout.status == 'done', Workout.date < before
    ).order_by(Workout.date.desc(), Workout.id.desc()).limit(1)).first()


def append_exercise(session,w,ex,target_sets=None,target_reps=None,note=''):
    if target_sets is None:
        last_id = latest_workout(session, ex.id, w.date)
        target_sets = session.exec(select(func.count(WorkoutSet.id)).join(WorkoutExercise).where(
            WorkoutExercise.workout_id == last_id, WorkoutExercise.exercise_id == ex.id)).one() or 3
    count = target_sets
    position = session.exec(select(func.max(WorkoutExercise.position)).where(WorkoutExercise.workout_id == w.id)).one()
    we = WorkoutExercise(workout_id=w.id, exercise_id=ex.id, position=(position or 0)+1, note=note)
    session.add(we);session.flush()
    for i in range(count):
        session.add(WorkoutSet(workout_exercise_id=we.id,position=i+1,unit=ex.default_unit,reps=target_reps))
    return we


@router.post('/workouts',status_code=201)
def create_workout(body:WorkoutCreate,session:Session=Depends(get_session)):
    day=body.date or today()
    if day>today():raise HTTPException(422,'不能預先記錄未來的訓練')
    if body.routine_id and body.copy_from_workout_id:raise HTTPException(422,'範本與再做一次只能選一項')
    status='done' if day<today() else 'active'
    if status=='active' and session.exec(select(Workout).where(Workout.status=='active')).first():raise HTTPException(409,'已有進行中的訓練')
    w=Workout(date=day,name=body.name,status=status,started_at=now() if status=='active' else None)
    try:
        session.add(w);session.flush()
        if body.routine_id:
            routine=get_or_404(session,Routine,body.routine_id)
            if body.name=='訓練':w.name=routine.name
            for re in session.exec(select(RoutineExercise).where(RoutineExercise.routine_id==routine.id).order_by(RoutineExercise.position)).all():
                append_exercise(session,w,session.get(Exercise,re.exercise_id),re.target_sets,re.target_reps,re.note)
        if body.copy_from_workout_id:
            source=get_or_404(session,Workout,body.copy_from_workout_id)
            if body.name=='訓練':w.name=source.name
            snap=Snapshot(session, workout_filter=Workout.id == source.id)
            for block in snap.blocks[source.id]:
                we=append_exercise(session,w,snap.exercises[block.exercise_id],0,note=block.note)
                for i,s in enumerate(snap.sets[block.id]):
                    values=s.model_dump(exclude={'id','workout_exercise_id','completed_at','done','position'})
                    session.add(WorkoutSet(**values,workout_exercise_id=we.id,position=i+1,done=False))
        session.add(w);session.commit()
    except IntegrityError:
        session.rollback();raise HTTPException(409,'已有進行中的訓練')
    return Snapshot.for_workout(session,w).detail(w)


@router.patch('/workouts/{id}')
def patch_workout(id:int,body:WorkoutPatch,session:Session=Depends(get_session)):
    w=get_or_404(session,Workout,id)
    if body.date and body.date>today():raise HTTPException(422,'日期不能在未來')
    for key,value in body.model_dump(exclude_unset=True).items():setattr(w,key,value)
    w.updated_at=now();session.add(w);session.commit()
    return Snapshot.for_workout(session,w).detail(w)


def workout_prs(snap,w):
    result=[]
    for ex_id in dict.fromkeys(b.exercise_id for b in snap.blocks[w.id]):
        ex=snap.exercises[ex_id]
        sets=[s for b in snap.blocks[w.id] if b.exercise_id==ex_id for s in snap.sets[b.id]]
        current=records(sets,ex.kind,snap.bodyweight(w.date))
        baseline=snap.prior(ex_id, w.date)[0]
        result.extend({**pr,'exercise_id':ex_id,'exercise_name':ex.name} for pr in broken_records(current,baseline))
    return result


@router.post('/workouts/{id}/finish')
def finish_workout(id:int,session:Session=Depends(get_session)):
    w=get_or_404(session,Workout,id)
    if w.status=='active':
        w.finished_at=now()
        start=w.started_at
        if start:
            if start.tzinfo is None:start=start.replace(tzinfo=ZoneInfo('Asia/Taipei'))
            w.duration_seconds=max(0,int((w.finished_at-start).total_seconds()))
    # 進行中的訓練結束時，沒打勾的組一律刪掉（「再做一次」會預先帶入上次的數字，沒做的組不能留下來）；
    # 編輯已完成或補登的訓練時，只刪完全空白的組，避免填了數字卻忘了打勾而遺失。
    drop_filled=w.status=='active'
    for block in session.exec(select(WorkoutExercise).where(WorkoutExercise.workout_id==id).order_by(WorkoutExercise.position)).all():
        kept=[]
        for s in session.exec(select(WorkoutSet).where(WorkoutSet.workout_exercise_id==block.id).order_by(WorkoutSet.position)).all():
            empty=all(getattr(s,key) is None for key in ('weight','reps','distance','seconds'))
            if not s.done and (drop_filled or empty): session.delete(s)
            else: kept.append(s)
        if drop_filled and not kept:
            session.flush(); session.delete(block); continue
        for i,s in enumerate(kept,1):
            if s.position!=i: s.position=i; session.add(s)
    session.flush()
    for i,block in enumerate(session.exec(select(WorkoutExercise).where(WorkoutExercise.workout_id==id).order_by(WorkoutExercise.position)).all(),1):
        if block.position!=i: block.position=i; session.add(block)
    w.status='done';w.updated_at=now();session.add(w);session.commit()
    snap = Snapshot.for_workout(session, w)
    comparisons = []
    for ex_id in dict.fromkeys(b.exercise_id for b in snap.blocks[w.id]):
        ex = snap.exercises[ex_id]
        _, last_date, _, last = snap.prior(ex_id, w.date)
        if last is None:
            continue
        sets = [s for b in snap.blocks[w.id] if b.exercise_id == ex_id for s in snap.sets[b.id]]
        current = records(sets, ex.kind, snap.bodyweight(w.date))
        if ex.kind == 'assisted':
            old, new = last['min_assistance'], current['min_assistance']
            if old is None or new is None:
                continue
            unit = ex.default_unit
            delta = (new-old) / (LB_KG if unit == 'lb' else 1)
            metric = '最小輔助'
        else:
            new = current.get('max_workout_volume')
            if not last['max_workout_volume'] or new is None:
                continue
            metric, unit = '容量', '%'
            delta = 100 * (new / last['max_workout_volume'] - 1)
        comparisons.append(dict(name=ex.name, date=last_date, metric=metric, delta=delta, unit=unit))
    return {**snap.detail(w), 'prs':workout_prs(snap,w), 'comparisons':comparisons}


@router.delete('/workouts/{id}')
def delete_workout(id:int,session:Session=Depends(get_session)):
    session.delete(get_or_404(session,Workout,id));session.commit();return {'ok':True}


@router.post('/workouts/{id}/exercises',status_code=201)
def add_exercise(id:int,body:AddExercise,session:Session=Depends(get_session)):
    w=get_or_404(session,Workout,id);ex=get_or_404(session,Exercise,body.exercise_id)
    append_exercise(session,w,ex);w.updated_at=now();session.add(w);session.commit()
    return Snapshot.for_workout(session,w).detail(w)


@router.patch('/workout-exercises/{id}')
def patch_block(id:int,body:BlockPatch,session:Session=Depends(get_session)):
    we=get_or_404(session,WorkoutExercise,id)
    patch=body.model_dump(exclude_unset=True)
    if patch.get('exercise_id') is not None and patch['exercise_id']!=we.exercise_id:
        # 換動作：沒打勾的組改成新動作上次的數字（暖身對暖身、正式組對正式組）；
        # 新動作沒有上次紀錄就清空。已打勾的組保留，避免改掉已完成的紀錄。
        ex=get_or_404(session,Exercise,patch['exercise_id'])
        w=session.get(Workout,we.workout_id)
        history=Snapshot(session, exercise_ids=[ex.id], workout_filter=Workout.id == latest_workout(session, ex.id, w.date)).exercise_history(ex.id)['history']
        last=history[0]['sets'] if history else []
        pools={'warmup':[x for x in last if x['set_type']=='warmup'],'work':[x for x in last if x['set_type']!='warmup']}
        for s in session.exec(select(WorkoutSet).where(WorkoutSet.workout_exercise_id==id).order_by(WorkoutSet.position,WorkoutSet.id)).all():
            pool=pools['warmup' if s.set_type=='warmup' else 'work']
            source=pool.pop(0) if pool else None
            if s.done: continue
            s.weight=source['weight'] if source else None
            s.unit=(source['unit'] if source else None) or ex.default_unit
            s.weight_kg=to_kg(s.weight,s.unit)
            s.reps=source['reps'] if source else None
            session.add(s)
        we.exercise_id=ex.id
    patch.pop('exercise_id',None)
    position=patch.pop('position',None)
    for key,value in patch.items():setattr(we,key,value)
    session.add(we)
    if position is not None:
        # 移到指定位置，其餘動作依序遞補，順序維持 1..n 不重複。
        blocks=[b for b in session.exec(select(WorkoutExercise).where(WorkoutExercise.workout_id==we.workout_id).order_by(WorkoutExercise.position,WorkoutExercise.id)).all() if b.id!=we.id]
        blocks.insert(min(position,len(blocks)+1)-1,we)
        for i,b in enumerate(blocks,1):
            if b.position!=i: b.position=i;session.add(b)
    w=session.get(Workout,we.workout_id);w.updated_at=now();session.add(w)
    session.commit();session.refresh(we);return we


@router.delete('/workout-exercises/{id}')
def delete_block(id:int,session:Session=Depends(get_session)):
    session.delete(get_or_404(session,WorkoutExercise,id));session.commit();return {'ok':True}


@router.post('/workout-exercises/{id}/sets',status_code=201)
def add_set(id:int,session:Session=Depends(get_session)):
    we=get_or_404(session,WorkoutExercise,id)
    prev=session.exec(select(WorkoutSet).where(WorkoutSet.workout_exercise_id==id).order_by(WorkoutSet.position.desc(),WorkoutSet.id.desc())).first()
    ex=session.get(Exercise,we.exercise_id)
    s=WorkoutSet(workout_exercise_id=id,position=prev.position+1 if prev else 1,
        weight=prev.weight if prev else None,unit=prev.unit if prev else ex.default_unit,
        weight_kg=prev.weight_kg if prev else None,reps=prev.reps if prev else None)
    session.add(s);session.commit();session.refresh(s);return s


def set_prs(snap, workout, exercise_id):
    exercise = snap.exercises[exercise_id]
    history = snap.prior(exercise_id, workout.date)[0]
    baseline = history
    bw = snap.bodyweight(workout.date)
    done = [s for block in snap.blocks[workout.id] if block.exercise_id == exercise_id
            for s in snap.sets[block.id] if s.done and s.set_type != 'warmup' and s.weight_kg is not None and (s.reps or 0) >= 1]
    # SQLite returns local naive timestamps. New writes may still be timezone-aware.
    done.sort(key=lambda s: ((s.completed_at or workout.created_at).replace(tzinfo=None), s.id))
    result = {}
    for row in done:
        current = records([row], exercise.kind, bw)
        result[row.id] = [p for p in broken_records(current, baseline) if p['type'] != 'max_workout_volume']
        baseline = merge_records([baseline, current], exercise.kind)
    volume = records(done, exercise.kind, bw).get('max_workout_volume')
    if done and volume is not None and volume > (history.get('max_workout_volume') or 0):
        result[done[-1].id].append({'type':'max_workout_volume', 'value':volume})
    return result


def with_set_prs(session, w):
    snap = Snapshot.for_workout(session, w)
    out = snap.detail(w)
    prs = {}
    for ex_id in {b.exercise_id for b in snap.blocks[w.id]}:
        prs.update(set_prs(snap, w, ex_id))
    for block in out['exercises']:
        for row in block['sets']:
            row['prs'] = prs.get(row['id'], [])
    return out


@router.patch('/sets/{id:int}')
def patch_set(id:int, body:SetPatch, session:Session=Depends(get_session)):
    row = get_or_404(session, WorkoutSet, id)
    block = session.get(WorkoutExercise, row.workout_exercise_id)
    workout = session.get(Workout, block.workout_id)
    apply_set(session, row, body.model_dump(exclude_unset=True))
    session.flush()
    snap = Snapshot.for_workout(session, workout, block.exercise_id)
    result = {**row.model_dump(mode='json'), 'prs':set_prs(snap, workout, block.exercise_id).get(id, [])}
    session.commit()
    return result


@router.delete('/sets/{id:int}')
def delete_set(id:int,session:Session=Depends(get_session)):
    session.delete(get_or_404(session,WorkoutSet,id));session.commit();return {'ok':True}


@router.put('/workout-exercises/{id}/unit')
def set_block_unit(id: int, unit: Unit, session: Session = Depends(get_session)):
    block = get_or_404(session, WorkoutExercise, id)
    exercise = session.get(Exercise, block.exercise_id)
    exercise.default_unit = unit
    for row in session.exec(select(WorkoutSet).where(WorkoutSet.workout_exercise_id == id)):
        apply_set(session, row, {'unit': unit})
    session.commit()
    return {'unit': unit}
