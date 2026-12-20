from datetime import UTC
from datetime import date as Date
from datetime import time as Time
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

Timestamp = Annotated[AwareDatetime, AfterValidator(lambda dt: dt.astimezone(UTC))]
ID = Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{1,100}$")]
Name = Annotated[str, Field(min_length=1, max_length=255, pattern=r"\S")]
Color = Annotated[str, Field(pattern=r"^#[a-fA-F0-9]{6}$")]
Amount = Annotated[float, Field(ge=0, le=999999999999, allow_inf_nan=False)]
MAX_FILE = 25 * 1024 * 1024


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=100000)


class Category(Model):
    id: ID
    name: Name
    color: Color
    dark: Color
    icon: ID
    fields: list[Name]


class Attachment(Model):
    id: ID
    name: Name
    type: Annotated[str, Field(max_length=255, pattern=r"^[^\r\n]*$")]
    size: int = Field(ge=0, le=MAX_FILE)


class Card(Model):
    id: ID
    kind: Literal["人物", "物品", "地点", "项目", "事件"]
    name: Name
    aliases: list[Name] = Field(default_factory=list, max_length=30)
    date: Date | None = None


class Fact(Model):
    card: ID
    field: Name
    value: str = Field(min_length=1, max_length=2000)
    start: Date | None = None
    end: Date | None = None
    confirmed: bool = False
    file: ID | None = None
    page: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def valid_dates(self):
        if self.end and self.start and self.end < self.start:
            raise ValueError("结束日期早于生效日期")
        return self


class Context(Model):
    cards: list[Card] = Field(default_factory=list, max_length=100)
    facts: list[Fact] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def valid_context(self):
        keys = {c.id for c in self.cards}
        if len(keys) != len(self.cards) or any(f.card not in keys for f in self.facts):
            raise ValueError("档案或来源无效")
        return self


class Entry(Model):
    sensitive: bool = False
    area: Literal["life", "work"] = "life"
    context: Context | None = None
    booked: bool = True
    organized: bool = False
    later: Date | None = None
    partOf: ID | None = None
    id: ID
    title: Name
    text: str
    categoryId: ID
    date: Date
    time: Time
    createdAt: Timestamp
    updatedAt: Timestamp
    tags: list[Name]
    flow: Literal["expense", "income", "refund", "transfer", "pending"] = "expense"
    deletedAt: Timestamp | None = None
    cost: Amount | None
    km: Amount | None
    metadata: dict[Name, str]
    files: list[Attachment]
    favorite: bool
    source: Literal["示例", "手动录入", "快速记录", "文件导入"]
    icon: ID | None = None

    @model_validator(mode="after")
    def valid(self):
        if not self.text.strip() and not self.files:
            raise ValueError("请添加正文或附件")
        if len(set(self.tags)) != len(self.tags) or self.time.tzinfo:
            raise ValueError("标签或时间格式不正确")
        for value in (self.km, self.cost):
            if value is not None and round(value, 2) != value:
                raise ValueError("数值最多两位小数")
        return self


class Question(Model):
    text: Annotated[str, Field(min_length=1, max_length=5000)]
    at: Timestamp


class Conversation(Model):
    area: Literal["life", "work", "all"] = "all"
    sensitive: bool = False
    id: ID
    questions: list[Question] = Field(min_length=1)
    sample: bool = False


class RecordTemplate(Model):
    id: ID
    name: str = Field(min_length=1, max_length=80)
    title: str = Field(max_length=255)
    text: str
    categoryId: ID
    tags: list[Name]
    fields: list[Name]
    flow: Literal["expense", "income", "refund", "transfer", "pending"]


class SavedQuery(Model):
    id: ID
    name: str = Field(min_length=1, max_length=80)
    view: Literal["library", "stars", "timeline"]
    params: str
    period: Literal["", "7", "30", "range", "weeks", "quarter", "year", "lastYear"]


class Preferences(Model):
    templates: list[RecordTemplate] | None = None
    queries: list[SavedQuery] | None = None
    name: Name
    theme: Literal["light", "dark", "system"]
    art: bool
    compact: bool
    suggestions: bool
    confirmClassification: bool
    model: str
    endpoint: str


class Ask(Question):
    id: ID


class ReviewChoice(Model):
    part: int = Field(default=0, ge=0)
    file: ID
    token: str
    record: ID
    page: int = Field(ge=1)


class Changes(Model):
    links: list[tuple[ID, ID]] = Field(default_factory=list)
    reviewed: ReviewChoice | None = None
    revision: int = Field(ge=0)
    entries: list[Entry] = Field(default_factory=list)
    delete: list[ID] = Field(default_factory=list)
    restore: list[ID] = Field(default_factory=list)
    purge: list[ID] = Field(default_factory=list)
    favorite: ID | None = None
    ask: Ask | None = None
    removeChat: ID | None = None
    categories: list[Category] | None = Field(default=None, min_length=1)
    tags: list[Name] | None = None
    chats: list[Conversation] | None = None
    prefs: Preferences | None = None

    @model_validator(mode="after")
    def unique(self):
        groups = [
            [e.id for e in self.entries] + self.delete + self.restore + self.purge,
            [f.id for e in self.entries for f in e.files],
            [c.id for c in self.categories or []],
            [c.name for c in self.categories or []],
            self.tags or [],
            [c.id for c in self.chats or []],
        ]
        if any(len(g) != len(set(g)) for g in groups):
            raise ValueError("标识或名称重复")
        return self


class SavedPage(Model):
    decisions: list[int] = Field(default_factory=list)
    reviewed: bool = False
    position: int = Field(ge=0, lt=100000)
    text: str = Field(max_length=150000)
    engine: str = Field(max_length=64)
    corrected: bool
    warning: str = Field(max_length=512)


class SavedScan(Model):
    status: Literal["idle", "queued", "running", "done", "partial", "failed"]
    total: int = Field(ge=0, le=100000)
    done: int = Field(ge=0, le=100000)
    note: str = Field(max_length=512)
    ignored: bool
    pages: list[SavedPage]

    @model_validator(mode="after")
    def valid(self):
        if (
            self.done > self.total
            or len({p.position for p in self.pages}) != len(self.pages)
            or any(p.position >= max(1, self.total) for p in self.pages)
        ):
            raise ValueError("无效的识别页")
        return self


class Snapshot(Changes):
    ignoredPairs: list[tuple[ID, ID]] = Field(default_factory=list)
    scans: dict[ID, SavedScan] = Field(default_factory=dict)
    version: Literal[1]
    entries: list[Entry]
    categories: list[Category] = Field(min_length=1)
    tags: list[Name]
    chats: list[Conversation]
    prefs: Preferences
    delete: list[ID] = Field(default_factory=list, max_length=0)

    @model_validator(mode="after")
    def no_actions(self):
        ids = {entry.id for entry in self.entries}
        if any(
            a == b or a not in ids or b not in ids
            for a, b in self.links + self.ignoredPairs
        ):
            raise ValueError("无效的凭证关联")
        if (
            self.reviewed
            or self.restore
            or self.purge
            or self.ask
            or self.removeChat
            or self.favorite
        ):
            raise ValueError("备份不能包含操作指令")
        return self
