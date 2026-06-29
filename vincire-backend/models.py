from sqlalchemy import Column, String, DateTime, Integer, JSON, Text
from sqlalchemy.sql import func
from database import Base

class Analysis(Base):
    __tablename__ = 'analyses'

    id = Column(String, primary_key=True, index=True)
    run_id = Column(String, index=True, nullable=True)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
    linkedin_url = Column(String, nullable=False)
    domain = Column(String, index=True, nullable=False)
    person = Column(JSON, nullable=False)
    sections = Column(JSON, nullable=False)
    cold_email_report = Column(Text, nullable=True)
    linkedin_report = Column(Text, nullable=True)
    report_meta = Column(JSON, nullable=False)
    logs = Column(JSON, nullable=True)
    sector = Column(String, nullable=True)
    apify_raw = Column(JSON, nullable=True)  # {profile: [...], posts: [...], comments: [...]}
    role_function = Column(String, nullable=True)   # canonical role label
    seniority = Column(String, nullable=True)        # seniority tier


class BulkJob(Base):
    __tablename__ = 'bulk_jobs'

    id = Column(String, primary_key=True, index=True)
    filename = Column(String, nullable=False)          # original filename (with extension)
    name = Column(String, nullable=True)               # editable display name (defaults to filename)
    file_ext = Column(String, nullable=False)          # 'xlsx' or 'csv'
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String, default='pending')         # pending|running|completed|failed|paused
    total_rows = Column(Integer, default=0)
    completed_rows = Column(Integer, default=0)
    failed_rows = Column(Integer, default=0)
    linkedin_column = Column(String, nullable=True)
    website_column = Column(String, nullable=True)
    config = Column(JSON, nullable=True)               # postsLimit, commentsLimit, numResults, skipScrape
    original_columns = Column(JSON, nullable=True)     # ordered list of original column names
    rows = Column(JSON, nullable=True)                 # list of per-row objects (see bulk_processor)
    error = Column(Text, nullable=True)
    email_sent = Column(Integer, default=0)            # 0/1 — completion email dispatched


class UserSettings(Base):
    __tablename__ = 'user_settings'

    # single-row table for now (id fixed to 'default'); ready for multi-user later
    id = Column(String, primary_key=True, default='default')
    first_name = Column(String, nullable=True)
    last_name = Column(String, nullable=True)
    company = Column(String, nullable=True)
    company_size = Column(String, nullable=True)
    email = Column(String, nullable=True)
    website = Column(String, nullable=True)
    linkedin = Column(String, nullable=True)
    x_handle = Column(String, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
