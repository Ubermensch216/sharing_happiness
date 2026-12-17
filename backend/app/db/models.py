"""DB 스키마. 핵심: 사람(person) ≠ 요청(request), 모든 연결은 ID."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, event, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, validates

from .crypto import EncryptedRRN, rrn_hash


class Base(DeclarativeBase):
    pass


class Person(Base):
    __tablename__ = "person"
    __table_args__ = {"sqlite_autoincrement": True}  # 삭제된 ID 재사용 방지
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), index=True)
    gender: Mapped[str] = mapped_column(String(10), default="", server_default="")
    protection_class: Mapped[str] = mapped_column(String(20), default="일반")
    district: Mapped[str] = mapped_column(String(40), default="")
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    household_note: Mapped[str] = mapped_column(Text, default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    history_only: Mapped[bool] = mapped_column(default=False)  # 배부 이력에서만 발견되어 생성된 사람
    # --- 대상자 명부(가구원 단위). 사람 1명 = 가구원 1명이며, 가구는 가구주주민번호로 묶는다. ---
    # name = 가구원성명, district = 관리행정동, phone = 전화번호
    rrn: Mapped[str] = mapped_column(EncryptedRRN, default="", server_default="", index=True)       # 가구원주민등록번호(AES-256-GCM 암호화 저장)
    rrn_hash: Mapped[str] = mapped_column(String(64), default="", server_default="", index=True)  # 정확 일치·중복 검사 HMAC 해시
    # 자격명은 여러 개일 수 있다: qualifications(목록)가 원본, qualification 은 정렬·검색용 ', ' 연결 문자열,
    # qualification_class 는 목록에서 자동으로 정한 자격분류(수급자 > 차상위, 없으면 '')
    qualification: Mapped[str] = mapped_column(String(200), default="", server_default="")
    qualifications: Mapped[Any] = mapped_column(JSON, default=list, server_default="[]")
    qualification_class: Mapped[str] = mapped_column(String(10), default="", server_default="", index=True)
    household_size: Mapped[int | None] = mapped_column(Integer, nullable=True)                     # 가구원수
    head_name: Mapped[str] = mapped_column(String(60), default="", server_default="")             # 가구주성명
    head_rrn: Mapped[str] = mapped_column(EncryptedRRN, default="", server_default="", index=True)  # 가구주주민번호(AES-256-GCM 암호화 저장)
    head_rrn_hash: Mapped[str] = mapped_column(String(64), default="", server_default="", index=True)  # 가구 묶음 조회 HMAC 해시
    relation_to_head: Mapped[str] = mapped_column(String(20), default="", server_default="")      # 가구주와의관계
    address: Mapped[str] = mapped_column(String(200), default="", server_default="")              # 주소
    medical_aid: Mapped[str] = mapped_column(String(20), default="", server_default="")           # 의료급여
    disability_type: Mapped[str] = mapped_column(String(20), default="", server_default="")       # 장애유형
    disability_grade: Mapped[str] = mapped_column(String(20), default="", server_default="")      # 장애정도
    mobile: Mapped[str] = mapped_column(String(40), default="", server_default="")                # 모바일번호
    held_qualifications: Mapped[str] = mapped_column(Text, default="", server_default="")         # 보유자격
    # 명단 상태: '' = 지원 대상, 'dropped' = 명단 제외(최신 명부 엑셀에서 빠짐 등). 삭제하지 않고 자원 연계에서만 뺀다.
    roster_status: Mapped[str] = mapped_column(String(12), default="", server_default="", index=True)
    dropped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dropped_reason: Mapped[str] = mapped_column(String(200), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    requests: Mapped[list[Request]] = relationship(back_populates="person", cascade="all, delete-orphan")

    @validates("rrn")
    def _validate_rrn_hash(self, _key: str, value: str | None) -> str:
        clean = value or ""
        self.rrn_hash = rrn_hash(clean)
        return clean

    @validates("head_rrn")
    def _validate_head_rrn_hash(self, _key: str, value: str | None) -> str:
        clean = value or ""
        self.head_rrn_hash = rrn_hash(clean)
        return clean


class Request(Base):
    __tablename__ = "request"
    __table_args__ = {"sqlite_autoincrement": True}  # 삭제된 ID 재사용 방지
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"), index=True)
    # 가구원 앞으로 들어와 가구주(person_id)에게 귀속된 요청이면 원래 가구원의 person.id
    member_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    type: Mapped[str] = mapped_column(String(8), index=True)
    category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    requested_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    month: Mapped[str] = mapped_column(String(7), default="", index=True)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)  # open|matched|fulfilled|closed
    # --- AI 분석 결과 (원본 필드는 덮어쓰지 않음) ---
    ai_status: Mapped[str] = mapped_column(String(12), default="none", index=True)  # none|pending|done|fallback|failed
    ai_needs: Mapped[Any] = mapped_column(JSON, default=list)           # [{type,category,item}]
    ai_urgency: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1~5
    ai_tags: Mapped[Any] = mapped_column(JSON, default=list)
    ai_summary: Mapped[str] = mapped_column(Text, default="")
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_model: Mapped[str] = mapped_column(String(40), default="")
    ai_version: Mapped[str] = mapped_column(String(10), default="")
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    review_reason: Mapped[str] = mapped_column(Text, default="")        # 비어 있지 않으면 AI 검토함 대상
    reviewed: Mapped[bool] = mapped_column(default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    person: Mapped[Person] = relationship(back_populates="requests")


class Donor(Base):
    __tablename__ = "donor"
    __table_args__ = {"sqlite_autoincrement": True}  # 삭제된 ID 재사용 방지
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), index=True)
    phone: Mapped[str] = mapped_column(String(40), default="")
    addr: Mapped[str] = mapped_column(String(200), default="")
    district: Mapped[str] = mapped_column(String(40), default="")


class Resource(Base):
    __tablename__ = "resource"
    __table_args__ = {"sqlite_autoincrement": True}  # 삭제된 ID 재사용 방지
    id: Mapped[int] = mapped_column(primary_key=True)
    donor_id: Mapped[int | None] = mapped_column(ForeignKey("donor.id"), nullable=True, index=True)
    type: Mapped[str] = mapped_column(String(8), index=True)
    category: Mapped[str] = mapped_column(String(20), default="")
    description: Mapped[str] = mapped_column(String(200), default="")
    color: Mapped[str] = mapped_column(String(12), default="", server_default="")  # 사용자가 고른 표시 색(codes.RESOURCE_COLORS 의 키, 빈 값=기본)
    unit_price: Mapped[int] = mapped_column(Integer, default=0)
    qty_total: Mapped[int] = mapped_column(Integer, default=0)
    qty_allocated: Mapped[int] = mapped_column(Integer, default=0)  # 확정 배부 합계 캐시(트랜잭션 내 갱신)
    expires_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    donated_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    month: Mapped[str] = mapped_column(String(7), default="", index=True)
    ai_status: Mapped[str] = mapped_column(String(12), default="none", index=True)
    ai_category: Mapped[str] = mapped_column(String(20), default="")   # AI/규칙이 제안한 분류(원본 category 불변)
    ai_tags: Mapped[Any] = mapped_column(JSON, default=list)
    ai_splittable: Mapped[bool] = mapped_column(default=True)
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_model: Mapped[str] = mapped_column(String(40), default="")
    ai_version: Mapped[str] = mapped_column(String(10), default="")
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    review_reason: Mapped[str] = mapped_column(Text, default="")
    reviewed: Mapped[bool] = mapped_column(default=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)           # 낙관적 잠금
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    donor: Mapped[Donor | None] = relationship()

    @property
    def qty_remaining(self) -> int:
        return max(0, self.qty_total - self.qty_allocated)


class ProposalBatch(Base):
    __tablename__ = "proposal_batch"
    __table_args__ = {"sqlite_autoincrement": True}  # 삭제된 ID 재사용 방지
    id: Mapped[int] = mapped_column(primary_key=True)
    params: Mapped[Any] = mapped_column(JSON, default=dict)
    strategy: Mapped[float] = mapped_column(Float, default=0.5)
    month: Mapped[str] = mapped_column(String(7), default="")
    stats: Mapped[Any] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Allocation(Base):
    __tablename__ = "allocation"
    __table_args__ = {"sqlite_autoincrement": True}  # 삭제된 ID 재사용 방지
    id: Mapped[int] = mapped_column(primary_key=True)
    resource_id: Mapped[int | None] = mapped_column(ForeignKey("resource.id"), nullable=True, index=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("request.id"), nullable=True, index=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"), index=True)
    # 가구원 앞으로 이뤄져 가구주(person_id)에게 귀속된 배부면 원래 가구원의 person.id
    member_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 이관·삭제에 대비한 스냅샷
    type: Mapped[str] = mapped_column(String(8), index=True)
    category: Mapped[str] = mapped_column(String(20), default="")
    description: Mapped[str] = mapped_column(String(200), default="")
    donor_name: Mapped[str] = mapped_column(String(60), default="")
    qty: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[int] = mapped_column(Integer, default=0)
    amount: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(12), default="draft", index=True)  # draft|confirmed|delivered|cancelled
    source: Mapped[str] = mapped_column(String(12), default="manual")             # manual|ai|ai_modified|import
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_breakdown: Mapped[Any] = mapped_column(JSON, default=dict)
    reason_text: Mapped[str] = mapped_column(Text, default="")
    rule_override_note: Mapped[str] = mapped_column(Text, default="")
    violations: Mapped[Any] = mapped_column(JSON, default=list)   # 드롭 시점의 규칙 위반 코드 목록
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("proposal_batch.id"), nullable=True, index=True)
    month: Mapped[str] = mapped_column(String(7), default="", index=True)
    allocate_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[str] = mapped_column(String(40), default="local")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    resource: Mapped[Resource | None] = relationship()
    person: Mapped[Person] = relationship()
    request: Mapped[Request | None] = relationship()


Index("ix_alloc_person_type", Allocation.person_id, Allocation.type, Allocation.status)


class Setting(Base):
    __tablename__ = "setting"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


class AuthCredential(Base):
    """레거시 공용 암호(호환용). RBAC 도입 후 기본 관리자 암호 해시와 동기화된다."""
    __tablename__ = "auth_credential"
    id: Mapped[int] = mapped_column(primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class AuthUser(Base):
    """경량 RBAC 사용자 계정(admin|staff|viewer). 암호는 scrypt 해시만 저장."""
    __tablename__ = "auth_user"
    __table_args__ = {"sqlite_autoincrement": True}
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(60), default="")
    role: Mapped[str] = mapped_column(String(16), default="staff")        # admin|staff|viewer
    password_hash: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class AuthSession(Base):
    """로그인 세션. 쿠키 토큰의 SHA-256 만 저장한다."""
    __tablename__ = "auth_session"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen: Mapped[datetime] = mapped_column(DateTime)


class AuthThrottle(Base):
    """접속 주소별 암호 실패 횟수와 잠금."""
    __tablename__ = "auth_throttle"
    client: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = {"sqlite_autoincrement": True}  # 삭제된 ID 재사용 방지
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(40), default="local")
    action: Mapped[str] = mapped_column(String(40), index=True)
    entity: Mapped[str] = mapped_column(String(30), default="")
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    before: Mapped[Any] = mapped_column(JSON, nullable=True)
    after: Mapped[Any] = mapped_column(JSON, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


Index("ix_audit_log_entity", AuditLog.entity, AuditLog.entity_id)


@event.listens_for(Person, "before_insert")
@event.listens_for(Person, "before_update")
def _sync_person_rrn_hashes(_mapper, _connection, target: Person) -> None:  # noqa: ANN001
    target.rrn_hash = rrn_hash(target.rrn)
    target.head_rrn_hash = rrn_hash(target.head_rrn)


class AiJob(Base):
    __tablename__ = "ai_job"
    __table_args__ = {"sqlite_autoincrement": True}  # 삭제된 ID 재사용 방지
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    entity: Mapped[str] = mapped_column(String(20), default="")
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued|running|done|failed
    prompt_ver: Mapped[str] = mapped_column(String(10), default="")
    input: Mapped[str] = mapped_column(Text, default="")
    output: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ExplanationCache(Base):
    __tablename__ = "explanation_cache"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)  # request_id:resource_id:score_version
    text: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(10), default="rule")  # rule|llm
    facts_hash: Mapped[str] = mapped_column(String(16), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
