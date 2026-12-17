from fastapi import HTTPException

def get_or_404(session, cls, id):
    obj=session.get(cls,id)
    if obj is None: raise HTTPException(404,'找不到紀錄')
    return obj
