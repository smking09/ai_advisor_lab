from typing import Literal
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    assistant: Literal["lawyer", "cofounder", "pa"]
    message: str = Field(min_length=1, max_length=12000)
    conversation_id: int | None = None
    system_prompt: str | None = Field(default=None, max_length=4000)


class TaskRequest(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    due_date: str | None = None


class BulkTaskRequest(BaseModel):
    tasks: list[TaskRequest] = Field(min_length=1, max_length=25)


class TaskExtractRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    source_note: str | None = None


class TaskUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    due_date: str | None = None
    status: Literal["pending", "completed"] | None = None


class MemoryRequest(BaseModel):
    fact: str = Field(min_length=1, max_length=1500)
    category: str = "general"


class EvalRunRequest(BaseModel):
    chat_model: str | None = Field(default=None, max_length=120)
    retrieve_only: bool = False
    max_questions: int = Field(default=12, ge=1, le=50)
