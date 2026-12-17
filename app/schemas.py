"""API 輸入限制集中於此，拒絕未知欄位、非有限數字與不合法列舉。"""
from datetime import date as Date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Unit=Literal['kg','lb']
Kind=Literal['weight_reps','bodyweight_reps','assisted','duration','distance']
Muscle=Literal['胸','背','肩','手臂','股四頭','腿後','臀','核心','其他']
Equipment=Literal['槓鈴','啞鈴','機器','滑輪','自重','輔助','其他']

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False,str_strip_whitespace=True)

class WorkoutCreate(Input):
    name:str=Field('訓練',min_length=1,max_length=200)
    date:Date|None=None
    routine_id:int|None=None
    copy_from_workout_id:int|None=None

class WorkoutPatch(Input):
    name:str=Field(min_length=1,max_length=200,default=None)
    date:Date=Field(default=None)
    note:str=Field(default=None,max_length=10000)
    duration_seconds:int|None=Field(default=None,ge=0)

class AddExercise(Input):
    exercise_id:int

class BlockPatch(Input):
    exercise_id:int=Field(default=None)
    position:int=Field(default=None,ge=1)
    note:str=Field(default=None,max_length=10000)
    superset_group:str|None=None

class SetPatch(Input):
    weight:float|None=Field(default=None,ge=0,le=100000)
    unit:Unit|None=None
    reps:int|None=Field(default=None,ge=0,le=100000)
    set_type:Literal['normal','warmup','drop','failure']=Field(default=None)
    rpe:float|None=Field(default=None,ge=0,le=10)
    done:bool=Field(default=None)
    note:str=Field(default=None,max_length=10000)
    distance:float|None=Field(default=None,ge=0)
    distance_unit:str|None=None
    seconds:float|None=Field(default=None,ge=0)

class ExerciseCreate(Input):
    name:str=Field(min_length=1,max_length=200)
    muscle_group:Muscle='其他'
    equipment:Equipment='其他'
    kind:Kind='weight_reps'
    default_unit:Unit='kg'
    rest_seconds:int|None=Field(default=None,ge=0,le=3600)
    note:str=Field('',max_length=10000)
    archived:bool=False

class ExercisePatch(Input):
    name:str=Field(default=None,min_length=1,max_length=200)
    muscle_group:Muscle=Field(default=None)
    equipment:Equipment=Field(default=None)
    kind:Kind=Field(default=None)
    default_unit:Unit=Field(default=None)
    rest_seconds:int|None=Field(default=None,ge=0,le=3600)
    note:str=Field(default=None,max_length=10000)
    archived:bool=Field(default=None)

class BatchSet(SetPatch):
    id:int

class Batch(Input):
    sets:list[BatchSet]=Field(min_length=1,max_length=500)
    @model_validator(mode='after')
    def distinct(self):
        if len({s.id for s in self.sets})!=len(self.sets):raise ValueError('組 id 不得重複')
        return self

class RoutineItem(Input):
    exercise_id:int
    target_sets:int=Field(3,ge=1,le=100)
    target_reps:int|None=Field(default=None,ge=0,le=100000)
    note:str=Field('',max_length=10000)

class RoutineIn(Input):
    name:str=Field(min_length=1,max_length=200)
    note:str=Field('',max_length=10000)
    position:int=Field(1,ge=1)
    exercises:list[RoutineItem]=Field(default_factory=list,max_length=100)

class RoutinePatch(Input):
    name:str=Field(default=None,min_length=1,max_length=200)
    note:str=Field(default=None,max_length=10000)
    position:int=Field(default=None,ge=1)
    exercises:list[RoutineItem]=Field(default=None,max_length=100)

class Merge(Input):
    into_id:int

class BodyWeightIn(Input):
    date:Date
    weight_kg:float=Field(gt=0,le=1000)
    note:str=Field('',max_length=10000)

class SettingsIn(Input):
    default_unit:Unit='kg'
    rest_seconds:int=Field(90,ge=0,le=3600)
    weight_step:float=Field(2.5,gt=0,le=100)
