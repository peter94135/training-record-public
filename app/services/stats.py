"""一次載入關聯資料，統一供歷史、PR 與圖表計算；不快取個人資料。"""
from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta
from sqlmodel import select
from app.models import Workout, WorkoutExercise, WorkoutSet, Exercise, BodyWeight, today
from app.services.metrics import set_metrics, records, merge_records, incomplete
from app.services.seed import MUSCLES

class Snapshot:
    def __init__(self, session, *, exercise_ids=None, workout_filter=None):
        workouts = select(Workout)
        blocks = select(WorkoutExercise)
        exercises = select(Exercise)
        if exercise_ids is not None:
            blocks = blocks.where(WorkoutExercise.exercise_id.in_(exercise_ids))
            exercises = exercises.where(Exercise.id.in_(exercise_ids))
            workouts = workouts.where(Workout.id.in_(blocks.with_only_columns(WorkoutExercise.workout_id)))
        if workout_filter is not None:
            workouts = workouts.where(workout_filter)
        if workout_filter is not None or exercise_ids is not None:
            blocks = blocks.where(WorkoutExercise.workout_id.in_(workouts.with_only_columns(Workout.id)))
        ordered_blocks = blocks.order_by(WorkoutExercise.position, WorkoutExercise.id)
        sets = select(WorkoutSet)
        if workout_filter is not None or exercise_ids is not None:
            sets = sets.where(WorkoutSet.workout_exercise_id.in_(blocks.with_only_columns(WorkoutExercise.id)))
        self.workouts = {w.id: w for w in session.exec(workouts)}
        self.exercises = {e.id: e for e in session.exec(exercises)}
        self.blocks = defaultdict(list)
        self.sets = defaultdict(list)
        self.weights = session.exec(select(BodyWeight).order_by(BodyWeight.date)).all()
        self._weight_dates = [r.date for r in self.weights]
        self._history = {}
        self._prior = {}
        for block in session.exec(ordered_blocks):
            self.blocks[block.workout_id].append(block)
        for row in session.exec(sets.order_by(WorkoutSet.position, WorkoutSet.id)):
            self.sets[row.workout_exercise_id].append(row)

    @classmethod
    def for_workout(cls, session, workout, exercise_id=None):
        ids = [exercise_id] if exercise_id is not None else session.exec(
            select(WorkoutExercise.exercise_id).where(WorkoutExercise.workout_id == workout.id).distinct()
        ).all()
        prior = (Workout.status == 'done') & (Workout.date < workout.date)
        return cls(session, exercise_ids=ids, workout_filter=(Workout.id == workout.id) | prior)

    def bodyweight(self, day):
        if self.weights:
            index = max(0, bisect_right(self._weight_dates, day) - 1)
            return self.weights[index].weight_kg

    def metrics(self, w, we):
        return [set_metrics(s, self.exercises[we.exercise_id].kind, self.bodyweight(w.date)) for s in self.sets[we.id]]

    def summary(self, w):
        blocks = self.blocks[w.id]
        sets = [s for we in blocks for s in self.sets[we.id] if s.done]
        return {**w.model_dump(mode='json'), 'exercise_count':len(blocks), 'set_count':len(sets),
                'volume':sum(m['volume'] or 0 for we in blocks for m in self.metrics(w,we)),
                'muscles':list(dict.fromkeys(self.exercises[we.exercise_id].muscle_group for we in blocks))}

    def select(self, start=None, end=None, exercise_id=None):
        return sorted([w for w in self.workouts.values() if w.status=='done' and
                (start is None or w.date>=start) and (end is None or w.date<=end) and
                (exercise_id is None or any(we.exercise_id==exercise_id for we in self.blocks[w.id]))],key=lambda w:(w.date,w.id), reverse=True)

    def exercise_history(self, exercise_id, before=None, exclude=None):
        key = (exercise_id, before, exclude)
        if key in self._history:
            return self._history[key]
        ex=self.exercises[exercise_id]; history=[]
        for w in self.select(exercise_id=exercise_id):
            if (before is not None and w.date>=before) or w.id==exclude:
                continue
            blocks=[we for we in self.blocks[w.id] if we.exercise_id==exercise_id]
            sets=[s for we in blocks for s in self.sets[we.id]]
            bw=self.bodyweight(w.date)
            ms=[set_metrics(s,ex.kind,bw) for s in sets]
            prs=records(sets,ex.kind,bw)
            history.append({'workout_id':w.id,'date':str(w.date),'name':w.name,
                'sets':[s.model_dump(mode='json') for s in sets], 'note':'\n'.join(we.note for we in blocks if we.note),
                'bodyweight':bw, 'max_weight':max((m['load'] for m in ms if m['load'] is not None),default=None),
                'max_e1rm':max((m['e1rm'] for m in ms if m['e1rm'] is not None),default=None),
                'min_assistance':prs.get('min_assistance'), 'volume':sum(m['volume'] or 0 for m in ms), 'pr':prs})
        self._history[key] = {'exercise':ex.model_dump(mode='json'),'history':history,'pr':merge_records([h['pr'] for h in history],ex.kind)}
        return self._history[key]

    def prior(self, exercise_id, day):
        key = (exercise_id, day)
        if key not in self._prior:
            kind = self.exercises[exercise_id].kind
            previous, last_sets, last_date, last_pr = [], [], None, None
            for workout in self.select(exercise_id=exercise_id):
                if workout.date >= day:
                    continue
                sets = [row for b in self.blocks[workout.id] if b.exercise_id == exercise_id for row in self.sets[b.id]]
                pr = records(sets, kind, self.bodyweight(workout.date))
                previous.append(pr)
                if last_date is None:
                    last_sets = [row.model_dump(mode='json') for row in sets]
                    last_date, last_pr = str(workout.date), pr
            self._prior[key] = merge_records(previous, kind), last_date, last_sets, last_pr
        return self._prior[key]

    def detail(self,w):
        out=self.summary(w); out['exercises']=[]
        # 當天記錄的體重（輔助動作輸入用），以及實際用來計算的體重（當天或之前最近一筆）。
        day=next((r for r in self.weights if r.date==w.date),None)
        out['bodyweight']=day.model_dump(mode='json') if day else None
        out['bodyweight_used']=self.bodyweight(w.date)
        for key in ('started_at','finished_at'):
            value=getattr(w,key)
            if value is not None and value.tzinfo is None:
                out[key]=value.isoformat()+'+08:00'
        for we in self.blocks[w.id]:
            ex=self.exercises[we.exercise_id]
            _, last_date, last_sets, _ = self.prior(ex.id, w.date)
            sets=self.sets[we.id]
            out['exercises'].append({**we.model_dump(mode='json'), 'exercise':ex.model_dump(mode='json'),
                'sets':[s.model_dump(mode='json') for s in sets], 'last_sets':last_sets,
                'last_date':last_date,
                'missing':sum(incomplete(s,ex.kind) for s in sets)})
        return out

    def totals(self, dates):
        rows=[self.summary(w) for w in self.select()]
        weeks={d-timedelta(days=d.weekday()) for d in dates}
        cursor=today()-timedelta(days=today().weekday())
        if cursor not in weeks: cursor-=timedelta(weeks=1)
        streak=0
        while cursor in weeks:
            streak+=1; cursor-=timedelta(weeks=1)
        return {'first_date':min((w['date'] for w in rows),default=None),'workouts':len(rows),'duration_seconds':sum(w['duration_seconds'] or 0 for w in rows),
                'volume':sum(w['volume'] for w in rows),'sets':sum(w['set_count'] for w in rows),'streak_weeks':streak}

    def weekly(self,weeks):
        monday=today()-timedelta(days=today().weekday())
        return self.series(monday-timedelta(weeks=weeks-1), today())

    def series(self, start, end, by='week'):
        """依週（週一起）或月份分桶，只計 start～end（最晚到今天）內的訓練與體重。
        第一桶若早於 start，標籤用 start，讓圖表與期間總計一致。"""
        end = min(end, today())
        if by == 'month':
            head = lambda d: d.replace(day=1)
            step = lambda d: (d + timedelta(days=32)).replace(day=1)
        else:
            head = lambda d: d - timedelta(days=d.weekday())
            step = lambda d: d + timedelta(weeks=1)
        result, cursor = {}, head(start)
        while cursor <= end:
            result[cursor] = {'week': str(max(cursor, start)), 'workouts': 0, 'volume': 0, 'duration_seconds': 0,
                              'muscle_sets': dict.fromkeys(MUSCLES, 0), 'bodyweight': None}
            cursor = step(cursor)
        for w in self.select(start, end):
            row = result[head(w.date)]
            row['workouts'] += 1; row['volume'] += self.summary(w)['volume']; row['duration_seconds'] += w.duration_seconds or 0
            for block in self.blocks[w.id]:
                muscle = self.exercises[block.exercise_id].muscle_group
                row['muscle_sets'][muscle] += sum(s.done and s.set_type != 'warmup' for s in self.sets[block.id])
        weights = defaultdict(list)
        for record in self.weights:
            if start <= record.date <= end:
                weights[head(record.date)].append(record.weight_kg)
        for key, values in weights.items():
            result[key]['bodyweight'] = sum(values) / len(values)
        return list(result.values())

    def muscles(self,start=None,end=None):
        result={m:{'muscle_group':m,'sets':0,'volume':0} for m in MUSCLES}
        for w in self.select(start,end):
            for we in self.blocks[w.id]:
                r=result[self.exercises[we.exercise_id].muscle_group]
                r['sets']+=sum(s.done for s in self.sets[we.id])
                r['volume']+=sum(m['volume'] or 0 for m in self.metrics(w,we))
        return list(result.values())
