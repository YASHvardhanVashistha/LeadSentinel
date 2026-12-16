import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from .models import normalize
from .store import CRM
from .qualify import load_env
load_env()
app=FastAPI(title='LeadSentinel',version='0.1.0')
crm=CRM(os.getenv('DB_PATH','leads.sqlite3'))
@app.get('/')
def dashboard():return HTMLResponse((Path(__file__).parent/'dashboard.html').read_text())
@app.get('/api/health')
def health():return {'status':'ready','mode':'live' if all(os.getenv(k) for k in ('LLM_BASE_URL','LLM_API_KEY','LLM_MODEL')) else 'offline heuristic'}
@app.post('/api/webhooks/{source}')
def webhook(source:str,payload:dict,mode:str='offline',variant:str='v2'):
    if mode not in ('offline','live') or variant not in ('v1','v2'):raise HTTPException(400,'Unsupported mode or variant')
    try:return crm.process(normalize(source,payload),variant,mode)
    except (ValueError,ValidationError) as exc:raise HTTPException(422,str(exc))
    except RuntimeError as exc:raise HTTPException(503,str(exc))
@app.get('/api/leads')
def leads():return crm.table('leads')
@app.get('/api/outbox')
def outbox():return crm.table('outbox')
@app.get('/api/errors')
def errors():return crm.table('errors')
@app.get('/api/activity')
def activity():return crm.table('activity')

@app.post("/api/expire-qualifications")
def expire():return {"expired":crm.expire_qualifications()}
@app.get("/api/consultations")
def consultations():return crm.table("consultations")
