import json
from datetime import date, timedelta
from typing import Annotated, Literal
from pydantic import Field
from app.schemas import Muscle
from app.models import Setting, Workout
from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select
from app.auth import require_auth
from app.db import get_session
from app.services.stats import Snapshot
from app.services.seed import MUSCLES, EQUIPMENT
from app.models import today

router=APIRouter(prefix='/api',dependencies=[Depends(require_auth)])

@router.get('/meta')
def meta():
    return {'today':str(today()),'muscles':MUSCLES,'equipment':EQUIPMENT}

def period_snapshot(session, start, end):
    scope = Workout.status == 'done'
    if start:
        scope &= Workout.date >= start
    if end:
        scope &= Workout.date <= end
    return Snapshot(session, workout_filter=scope)


@router.get('/stats/summary')
def summary(start:date|None=Query(None,alias='from'),end:date|None=Query(None,alias='to'),session:Session=Depends(get_session)):
    dates = session.exec(select(Workout.date).where(Workout.status == 'done', Workout.date <= today()).distinct())
    return period_snapshot(session, start, end).totals(dates)

@router.get('/stats/weekly')
def weekly(weeks:int=Query(26,ge=1,le=520),start:date|None=Query(None,alias='from'),end:date|None=Query(None,alias='to'),
           by:Literal['week','month']='week',session:Session=Depends(get_session)):
    """沒給 from 時是最近 weeks 週；給了 from／to 就依週或月分桶，只計期間內的資料。"""
    if start is None:
        start = today() - timedelta(days=today().weekday(), weeks=weeks-1)
        return Snapshot(session, workout_filter=Workout.date.between(start, today())).weekly(weeks)
    end = min(end or today(), today())
    return Snapshot(session, workout_filter=Workout.date.between(start, end)).series(start, end, by)

@router.get('/stats/muscles')
def muscles(start:date|None=Query(None,alias='from'),end:date|None=Query(None,alias='to'),session:Session=Depends(get_session)):
    return period_snapshot(session, start, end).muscles(start,end)

@router.get('/stats/goals')
def read_goals(session: Session = Depends(get_session)):
    row = session.get(Setting, 'weekly_muscle_goals')
    return json.loads(row.value) if row else {}


@router.put('/stats/goals')
def save_goals(goals: dict[Muscle, Annotated[int, Field(ge=0, le=999)]], session: Session = Depends(get_session)):
    row = session.get(Setting, 'weekly_muscle_goals') or Setting(key='weekly_muscle_goals')
    row.value = json.dumps(goals)
    session.add(row)
    session.commit()
    return goals
