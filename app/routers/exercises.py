from fastapi import APIRouter, Depends
from sqlmodel import Session
from app.auth import require_auth
from app.db import get_session
from app.models import Exercise, Workout, WorkoutSet
from app.services.stats import Snapshot
from app.routers.common import get_or_404

router=APIRouter(prefix='/api/exercises',dependencies=[Depends(require_auth)])

@router.get('')
def list_exercises(q: str='', session: Session=Depends(get_session)):
    # Count workouts once even when an exercise appears in two blocks in one workout.
    from sqlalchemy import case, func
    from app.services.seed import MUSCLES
    missing = WorkoutSet.done & ((WorkoutSet.reps == None) | ((WorkoutSet.weight == None) & (Exercise.kind != 'bodyweight_reps')))
    completed = (select(WorkoutExercise.exercise_id.label('exercise_id'),
                        func.count(func.distinct(Workout.id)).label('count'), func.max(Workout.date).label('last'),
                        func.sum(case((missing, 1), else_=0)).label('missing'))
                 .select_from(WorkoutExercise).join(Workout).join(Exercise).outerjoin(WorkoutSet)
                 .where(Workout.status == 'done').group_by(WorkoutExercise.exercise_id).subquery())
    rows = session.exec(select(Exercise, completed.c.count, completed.c.last, completed.c.missing)
                        .outerjoin(completed, completed.c.exercise_id == Exercise.id))
    result = [{**ex.model_dump(mode='json'), 'workout_count':count or 0, 'last_date':last, 'missing':missing_count or 0}
              for ex, count, last, missing_count in rows if q.lower() in ex.name.lower()]
    return sorted(result, key=lambda e: (MUSCLES.index(e['muscle_group']), e['name']))

@router.get('/{id}/history')
def history(id: int, session: Session=Depends(get_session)):
    get_or_404(session,Exercise,id)
    return Snapshot(session, exercise_ids=[id]).exercise_history(id)

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from app.schemas import ExerciseCreate, ExercisePatch

@router.post('',status_code=201)
def create_exercise(body:ExerciseCreate,session:Session=Depends(get_session)):
    ex=Exercise(**body.model_dump());session.add(ex)
    try:session.commit()
    except IntegrityError:session.rollback();raise HTTPException(409,'已有同名動作')
    session.refresh(ex);return ex

@router.patch('/{id}')
def patch_exercise(id:int,body:ExercisePatch,session:Session=Depends(get_session)):
    ex=get_or_404(session,Exercise,id)
    for key,value in body.model_dump(exclude_unset=True).items():setattr(ex,key,value)
    session.add(ex)
    try:session.commit()
    except IntegrityError:session.rollback();raise HTTPException(409,'已有同名動作')
    session.refresh(ex);return ex

from sqlmodel import select
from app.models import WorkoutExercise, RoutineExercise
from app.schemas import Merge

@router.post('/{id}/merge')
def merge_exercise(id:int,body:Merge,session:Session=Depends(get_session)):
    if id==body.into_id:raise HTTPException(422,'不能合併至自己')
    source=get_or_404(session,Exercise,id);target=get_or_404(session,Exercise,body.into_id)
    if source.kind!=target.kind:raise HTTPException(422,'紀錄方式不同，不能合併（輔助與負重的語意不同）')
    for cls in (WorkoutExercise,RoutineExercise):
        for row in session.exec(select(cls).where(cls.exercise_id==id)).all():
            row.exercise_id=target.id;session.add(row)
    session.flush();session.delete(source);session.commit()
    return target
