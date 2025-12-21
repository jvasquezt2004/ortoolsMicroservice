from fastapi import FastAPI
from routes.priorities import router
from routes import schedule

app = FastAPI()

app.include_router(router, prefix='')
app.include_router(schedule.router, prefix='')