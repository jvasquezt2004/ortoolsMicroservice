from pydantic import BaseModel, Field, ConfigDict
from typing import List

class SubjectInstance(BaseModel):
    id: str
    name: str
    cost: float
    groupName: str


class Professor(BaseModel):
    id: str
    name: str
    priority: int
    hours: float
    subjects: List[str]


class AllocationRequest(BaseModel):
    professors: List[Professor]
    subjects: List[SubjectInstance]


class AssignedSubject(BaseModel):
    subject_id: str
    name: str
    group: str
    cost: float


class ProfessorResult(BaseModel):
    professor_id: str
    professor_name: str
    assigned_hours: float
    max_hours: float
    assignments: List[AssignedSubject]