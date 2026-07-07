from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, ConfigDict

class AnalysisMetadata(BaseModel):
    tech_stack: list[str]
    sitemap_count: int
    posts_count: int
    comments_count: int
    cost_report: str = ''

class Person(BaseModel):
    fullname: str = ''
    firstName: str = ''
    lastName: str = ''
    headline: str = ''
    company: str = ''
    title: str = ''
    role_function: Optional[str] = None
    seniority: Optional[str] = None
    picture_url: Optional[str] = None
    profile_url: Optional[str] = None
    native_language: Optional[str] = None
    secondary_languages: list[str] = []
    schools: list[str] = []
    canonical_fields: list[str] = []
    city: Optional[str] = None
    country: Optional[str] = None
    university: Optional[str] = None
    technologies: list[str] = []
    validated_email: Optional[str] = None
    email_finder_result: Optional[dict] = None

class LogEntry(BaseModel):
    level: str
    message: str
    timestamp: str

class AnalysisBase(BaseModel):
    linkedin_url: str
    domain: str
    person: Person
    sections: dict
    cold_email_report: Optional[str] = None
    linkedin_report: Optional[str] = None
    metadata: AnalysisMetadata
    sector: Optional[str] = None
    logs: Optional[list[Any]] = None
    apify_raw: Optional[dict] = None
    has_apify_raw: Optional[bool] = None

class AnalysisCreate(AnalysisBase):
    run_id: Optional[str] = None

class AnalysisOut(AnalysisBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: Optional[str] = None
    timestamp: datetime


# ─── Bulk processing ───

class BulkConfig(BaseModel):
    postsLimit: int = 25
    commentsLimit: int = 30
    numResults: int = 5
    skipScrape: bool = False
    findEmails: bool = False

class BulkStartRequest(BaseModel):
    upload_id: str
    filename: str
    file_ext: str
    linkedin_column: str
    website_column: Optional[str] = None
    config: BulkConfig = BulkConfig()

class BulkRenameRequest(BaseModel):
    name: str


# ─── User settings ───

class UserSettingsBase(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    company: Optional[str] = None
    company_size: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    linkedin: Optional[str] = None
    x_handle: Optional[str] = None

class UserSettingsOut(UserSettingsBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
