"""原始重量與單位保留；公斤欄位僅供計算。"""
from datetime import date as Date, datetime
from zoneinfo import ZoneInfo
from sqlalchemy import Index, text
from sqlmodel import SQLModel, Field

def now():
    return datetime.now(ZoneInfo("Asia/Taipei"))

def today():
    return now().date()

class Exercise(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(unique=True, index=True)
    muscle_group: str = "其他"
    equipment: str = "其他"
    kind: str = "weight_reps"
    default_unit: str = "kg"
    rest_seconds: int | None = None
    note: str = ""
    archived: bool = False
    created_at: datetime = Field(default_factory=now)

class Workout(SQLModel, table=True):
    __table_args__ = (Index("one_active_workout", "status", unique=True, sqlite_where=text("status = 'active'")),)
    id: int | None = Field(default=None, primary_key=True)
    date: Date = Field(default_factory=today, index=True)
    name: str = "訓練"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_seconds: int | None = None
    note: str = ""
    status: str = "active"
    import_key: str | None = Field(default=None, unique=True)
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)

class WorkoutExercise(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    workout_id: int = Field(foreign_key="workout.id", ondelete="CASCADE", index=True)
    exercise_id: int = Field(foreign_key="exercise.id", index=True)
    position: int = 1
    note: str = ""
    superset_group: str | None = None

class WorkoutSet(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    workout_exercise_id: int = Field(foreign_key="workoutexercise.id", ondelete="CASCADE", index=True)
    position: int = 1
    set_type: str = "normal"
    weight: float | None = None
    unit: str | None = None
    weight_kg: float | None = None
    reps: int | None = None
    distance: float | None = None
    distance_unit: str | None = None
    seconds: float | None = None
    rpe: float | None = None
    done: bool = False
    note: str = ""
    completed_at: datetime | None = None

class Routine(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    note: str = ""
    position: int = 1
    created_at: datetime = Field(default_factory=now)

class RoutineExercise(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    routine_id: int = Field(foreign_key="routine.id", ondelete="CASCADE", index=True)
    exercise_id: int = Field(foreign_key="exercise.id")
    position: int = 1
    target_sets: int = 3
    target_reps: int | None = None
    note: str = ""

class BodyWeight(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    date: Date = Field(unique=True)
    weight_kg: float
    note: str = ""

class Setting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str


class RestReminder(SQLModel, table=True):
    device: str = Field(primary_key=True)
    subscription: str
    subject: str
    due: int = Field(index=True)
