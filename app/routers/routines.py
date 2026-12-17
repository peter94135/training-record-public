from fastapi import APIRouter, Depends
from sqlmodel import Session, select
from app.auth import require_auth
from app.db import get_session
from app.models import Routine, RoutineExercise, Exercise, Workout
from app.schemas import RoutineIn, RoutinePatch
from app.routers.common import get_or_404
from app.services.stats import Snapshot

router=APIRouter(prefix='/api/routines',dependencies=[Depends(require_auth)])

def detail(session,r):
    items=session.exec(select(RoutineExercise).where(RoutineExercise.routine_id==r.id).order_by(RoutineExercise.position)).all()
    return {**r.model_dump(mode='json'),'exercises':[{**x.model_dump(),'exercise':session.get(Exercise,x.exercise_id).model_dump(mode='json')} for x in items]}

def replace_items(session,r,items):
    for item in items:get_or_404(session,Exercise,item.exercise_id)
    for old in session.exec(select(RoutineExercise).where(RoutineExercise.routine_id==r.id)).all():session.delete(old)
    for i,item in enumerate(items):session.add(RoutineExercise(routine_id=r.id,position=i+1,**item.model_dump()))

@router.get('')
def list_routines(session:Session=Depends(get_session)):
    return [detail(session,r) for r in session.exec(select(Routine).order_by(Routine.position,Routine.id)).all()]

@router.post('',status_code=201)
def create_routine(body:RoutineIn,session:Session=Depends(get_session)):
    r=Routine(**body.model_dump(exclude={'exercises'}));session.add(r);session.flush();replace_items(session,r,body.exercises);session.commit()
    return detail(session,r)

@router.patch('/{id}')
def patch_routine(id:int,body:RoutinePatch,session:Session=Depends(get_session)):
    r=get_or_404(session,Routine,id)
    for key,val in body.model_dump(exclude_unset=True,exclude={'exercises'}).items():setattr(r,key,val)
    if 'exercises' in body.model_fields_set:replace_items(session,r,body.exercises)
    session.add(r);session.commit();return detail(session,r)

@router.delete('/{id}')
def delete_routine(id:int,session:Session=Depends(get_session)):
    session.delete(get_or_404(session,Routine,id));session.commit();return {'ok':True}

@router.post('/from-workout/{workout_id}',status_code=201)
def from_workout(workout_id:int,session:Session=Depends(get_session)):
    w=get_or_404(session,Workout,workout_id);snap=Snapshot(session, workout_filter=Workout.id == w.id)
    r=Routine(name=w.name,note=w.note);session.add(r);session.flush()
    for i,we in enumerate(snap.blocks[w.id]):
        sets=snap.sets[we.id]
        session.add(RoutineExercise(routine_id=r.id,exercise_id=we.exercise_id,position=i+1,target_sets=len(sets) or 3,target_reps=sets[0].reps if sets else None,note=we.note))
    session.commit();return detail(session,r)
