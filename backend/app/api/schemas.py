from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# --- Auth Schemas ---
class UserRegister(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# --- Test Run Schemas ---
HttpMethod = Literal["GET", "POST", "PUT", "DELETE"]
TestProfile = Literal["constant", "gradual", "stress", "spike"]


class TestRunCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    target_url: str = Field(min_length=8, max_length=2048)
    method: HttpMethod = "GET"
    headers: Optional[Dict[str, str]] = None
    request_body: Optional[Any] = None
    test_type: TestProfile = "constant"
    virtual_users: int = Field(default=10, ge=1, le=100)
    duration_seconds: int = Field(default=15, ge=1, le=300)


class MetricSnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    elapsed_sec: int
    active_vus: int
    rps: float
    avg_latency_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    error_rate: float
    request_count: int
    error_count: int


class AnomalyEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    elapsed_sec: int
    metric_name: str
    severity: str
    score: float
    observed_value: float
    baseline_value: float
    description: str


class TestRunSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    target_url: str
    method: str
    test_type: str
    virtual_users: int
    duration_seconds: int
    status: str
    total_requests: int
    failed_requests: int
    avg_rps: float
    peak_rps: float
    avg_latency_ms: float
    p50_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    error_rate: float
    created_at: datetime
    completed_at: Optional[datetime] = None


class TestRunDetailResponse(TestRunSummaryResponse):
    headers_redacted: Dict[str, str] = Field(default_factory=dict)
    min_latency_ms: float = 0.0
    max_latency_ms: float = 0.0
    status_distribution: Dict[str, int] = Field(default_factory=dict)
    diagnostic_report: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    snapshots: List[MetricSnapshotResponse] = Field(default_factory=list)
    anomalies: List[AnomalyEventResponse] = Field(default_factory=list)
