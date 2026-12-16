from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator
import re

class Qualification(BaseModel):
    model_config = ConfigDict(extra='forbid')
    need: str | None = Field(default=None, max_length=300)
    budget_inr: int | None = Field(default=None, ge=0, le=100_000_000)
    timeline_days: int | None = Field(default=None, ge=0, le=3650)
    decision_maker: bool | None = None
    company: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    service_fit: bool | None = None
    confidence: float = Field(ge=0, le=1)
    evidence: list[str] = Field(default_factory=list, max_length=8)

class LeadEvent(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source: Literal['instagram','website']
    event_id: str = Field(min_length=1,max_length=100)
    source_identity: str | None = Field(default=None,max_length=100)
    name: str | None = Field(default=None,max_length=100)
    email: str | None = Field(default=None,max_length=200)
    phone: str | None = Field(default=None,max_length=30)
    message: str = Field(min_length=1,max_length=4000)

def email_key(value):
    if not value: return None
    v=value.strip().lower()
    return v if re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',v) else None

def phone_key(value):
    if not value: return None
    d=re.sub(r'\D','',value)
    if len(d)==10: d='91'+d
    return d if 10<=len(d)<=15 else None

def normalize(source,payload):
    if source=='instagram':
        return LeadEvent(source=source,event_id=payload.get('event_id'),source_identity=payload.get('handle'),name=payload.get('name'),email=payload.get('email'),phone=payload.get('phone'),message=payload.get('text'))
    if source=='website':
        return LeadEvent(source=source,event_id=payload.get('submission_id'),source_identity=payload.get('visitor_id'),name=payload.get('full_name'),email=payload.get('email'),phone=payload.get('phone'),message=payload.get('message'))
    raise ValueError('Unknown source')
