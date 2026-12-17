import csv
import io
from app.services.importer import HEADERS
from app.services.stats import Snapshot

def duration_text(seconds):
    if seconds is None:return ''
    h,rem=divmod(seconds,3600);m,s=divmod(rem,60)
    return ', '.join(f'{n}{unit}' for n,unit in ((h,'h'),(m,'min'),(s,'s')) if n) or '0s'

def export_csv(session):
    snap=Snapshot(session);out=io.StringIO(newline='');writer=csv.writer(out);writer.writerow(HEADERS)
    for w in sorted(snap.select(),key=lambda w:(w.date,w.id)):
        for we in snap.blocks[w.id]:
            ex=snap.exercises[we.exercise_id]
            for s in snap.sets[we.id]:
                if not s.done:continue
                writer.writerow([str(w.date),w.name,ex.name,s.position,s.weight if s.weight is not None else '',
                    {'kg':'metric','lb':'us',None:''}[s.unit],s.reps if s.reps is not None else '',
                    s.distance if s.distance is not None else '',s.distance_unit or '',s.seconds if s.seconds is not None else '',
                    s.note,we.note,duration_text(w.duration_seconds)])
    return out.getvalue().encode('utf-8-sig')
