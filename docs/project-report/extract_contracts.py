"""Extract OpenAPI and ORM metadata without starting application lifespan or connecting."""
import json
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent/'evidence'
os.environ.update(APP_ENV='test', DATABASE_URL='postgresql+psycopg://offline:offline@127.0.0.1:9/offline', JWT_SECRET_KEY='test-only-report-generation-key', LLM_API_KEY='', LLM_LIVE_TESTS='false', EVALUATION_LIVE='false', TRAFFIC_CONTROLS_ENABLED='false', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
sys.path.insert(0,str(ROOT/'backend'))
from app.main import app as application
from app.db.base import Base
import app.models
from sqlalchemy.dialects import postgresql

schema=application.openapi()
(OUT/'openapi.json').write_text(json.dumps(schema,indent=2),encoding='utf-8')
tables=[]
for t in sorted(Base.metadata.tables.values(),key=lambda t:t.name):
    tables.append({'name':t.name,'columns':[{'name':c.name,'type':str(c.type.compile(dialect=postgresql.dialect())),'nullable':c.nullable,'primary_key':c.primary_key,'unique':bool(c.unique),'index':bool(c.index),'foreign_keys':[str(f.target_fullname) for f in c.foreign_keys]} for c in t.columns],'constraints':[{'type':type(c).__name__,'name':str(c.name),'sql':str(getattr(c,'sqltext',''))} for c in t.constraints],'indexes':[{'name':i.name,'columns':[c.name for c in i.columns],'unique':i.unique} for i in t.indexes]})
(OUT/'database-metadata.json').write_text(json.dumps(tables,indent=2),encoding='utf-8')
print(json.dumps({'paths':len(schema['paths']),'operations':sum(k in {'get','post','put','patch','delete'} for p in schema['paths'].values() for k in p),'tables':len(tables)}))
