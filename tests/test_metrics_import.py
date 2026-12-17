import csv
import io
from datetime import date
from pathlib import Path
import pytest
from sqlmodel import select, func
from app.models import *
from app.services import metrics as m
from app.services.importer import duration, import_csv, HEADERS

@pytest.mark.parametrize('text,expected', [('1h, 3min, 2s',3782),('43min, 44s',2624),('1h, 4s',3604),('1h, 2min',3720),('',None),('0s',0)])
def test_duration(text, expected):
    assert duration(text) == expected

def test_metrics():
    assert m.to_kg(100,'lb') == pytest.approx(45.359237)
    assert m.to_kg(0,'kg') == 0
    assert m.e1rm(50,1) == 50
    assert m.e1rm(50,12) == 70
    assert m.e1rm(50,13) is None
    assert m.e1rm(None,8) is None
    s=WorkoutSet(workout_exercise_id=1,weight=20,weight_kg=20,reps=8,done=True)
    assert m.set_metrics(s,'assisted',74)['volume'] == 432
    assert m.set_metrics(s,'assisted')['volume'] is None
    assert m.effective_load(0,'assisted',74) == 74
    assert m.effective_load(100,'assisted',74) == 0
    s.set_type='warmup'
    assert m.set_metrics(s)['volume'] is None
    s.set_type='normal'; s.reps=None
    assert m.set_metrics(s)['volume'] is None
    old={'min_assistance':30,'reps_at_assistance':{'20.0':7},'max_set_volume':400}
    current={'min_assistance':20,'reps_at_assistance':{'20.0':8},'max_set_volume':432}
    assert len(m.broken_records(current,old)) == 3
    assert m.broken_records(old,current) == []

def test_bodyweight_selection():
    rows=[BodyWeight(date=date(2026,1,1),weight_kg=70),BodyWeight(date=date(2026,2,1),weight_kg=74)]
    assert m.bodyweight_on(date(2025,1,1),rows)==70
    assert m.bodyweight_on(date(2026,1,1),rows)==70
    assert m.bodyweight_on(date(2026,1,15),rows)==70
    assert m.bodyweight_on(date(2026,3,1),rows)==74
    assert m.bodyweight_on(date(2026,1,1),[]) is None

def sample(bad=False):
    out=io.StringIO(); writer=csv.writer(out); writer.writerow(HEADERS)
    writer.writerow(['2026-01-01','腿','機械軍事肩推',1,'0.0','metric',12,'','','','組備註','','1h, 3min, 2s'])
    writer.writerow(['2026-01-01','腿','雙槓撐體 (輔助)',1,'','','','','','','','體重：74kg','1h, 3min, 2s'])
    if bad: writer.writerow(['bad date','錯誤','深蹲',1,40,'metric',8,'','','','','','1s'])
    return out.getvalue().encode('utf-8-sig')

def test_import_and_rollback(session):
    with pytest.raises(ValueError,match='第 4 列'): import_csv(session,sample(True))
    assert session.exec(select(func.count(Workout.id))).one()==0
    result=import_csv(session,sample())
    assert result['sets_added']==2
    sets=session.exec(select(WorkoutSet).order_by(WorkoutSet.id)).all()
    assert sets[0].weight==0 and sets[0].note=='組備註'
    assert sets[1].weight is None and sets[1].reps is None and sets[1].done
    assert session.exec(select(WorkoutExercise).where(WorkoutExercise.note!='')).one().note=='體重：74kg'
    assert session.exec(select(Workout)).one().note==''
    assert session.exec(select(BodyWeight)).one().weight_kg==74
    assert import_csv(session,sample())['workouts_skipped']==1
