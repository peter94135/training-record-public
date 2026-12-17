import asyncio
from app.services.maintenance import backup_today, dispatch_due, repeat
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from app import auth, db
from app.config import WEB_DIR

@asynccontextmanager
async def lifespan(app):
    db.init_db()
    tasks = [asyncio.create_task(repeat(backup_today, 300)), asyncio.create_task(repeat(dispatch_due, 2))]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

app = FastAPI(title="訓練紀錄", lifespan=lifespan)
app.include_router(auth.router)
from app.routers import workouts, exercises, stats, routines, data, reminders
for router in (workouts.router, exercises.router, stats.router, routines.router, data.router, reminders.router):
    app.include_router(router)

@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # 預設回應會原樣附上輸入值；NaN／Infinity 無法轉成 JSON，會變成 500。只回位置與訊息。
    errors = [{"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})

@app.get("/healthz")
def healthz():
    return {"ok": True}

@app.middleware("http")
async def no_cache(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
