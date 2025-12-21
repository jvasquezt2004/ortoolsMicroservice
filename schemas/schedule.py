from pydantic import BaseModel
from typing import List, Optional

class Room(BaseModel):
    id: str
    name: str
    is_lab: bool = False

class Subject(BaseModel):
    id: str
    name: str
    weekly_hours: float
    is_lab: bool = False
    consecutive_blocks: int = 1
    # NUEVO CAMPO: Lista de IDs de salones permitidos (opcional)
    # Si está vacío, usa la lógica por defecto (cualquier lab o cualquier aula)
    allowed_room_ids: List[str] = [] 

class Group(BaseModel):
    id: str
    name: str
    shift: str
    subjects: List[Subject]

class ScheduleRequest(BaseModel):
    rooms: List[Room]
    groups: List[Group]
    slots_per_day: int = 8

class ScheduleEntry(BaseModel):
    class_id: str
    day: str
    start_time: int
    end_time: int
    room_id: str
    is_lab: bool

class ScheduleResponse(BaseModel):
    status: str
    schedule: Optional[List[ScheduleEntry]] = None
    message: Optional[str] = None