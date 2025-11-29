import heapq
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import List, Dict, Any

app = FastAPI()

class Subject(BaseModel):
    name: str
    cost: int

class Professor(BaseModel):
    name: str
    priority: int
    hours: int
    subjects: List[str]

class Config(BaseModel):
    professors: List[Professor]
    subjects: List[Subject]


def process_assignment(priority: Dict[str, Any]):
    output = {}

    professors = priority['professors']
    subjects_data = {s['name']: s['cost'] for s in priority['subjects']}

    available_subjects = set(subjects_data.keys())

    # Sort professors by priority
    professors_sorted = sorted(
        enumerate(professors),
        key=lambda x: x[1]['priority'],
        reverse=True
    )

    heap = []

    # Initialize heap with first subject of each professor
    for prof_idx, prof in professors_sorted:
        if prof['subjects']:
            first_subject = prof['subjects'][0]
            heapq.heappush(heap, (
                -prof['priority'],        # max priority via negation
                prof_idx,
                0,
                first_subject
            ))

    loads = {i: 0 for i in range(len(professors))}

    while heap and available_subjects:
        prio, prof_idx, subj_idx, subj_name = heapq.heappop(heap)
        prof = professors[prof_idx]

        if subj_name not in available_subjects:
            continue

        if loads[prof_idx] + subjects_data[subj_name] > prof['hours']:
            continue

        # Assign subject
        available_subjects.remove(subj_name)
        loads[prof_idx] += subjects_data[subj_name]

        output.setdefault(prof['name'], []).append(subj_name)

        # Push next subject
        next_idx = subj_idx + 1
        if next_idx < len(prof['subjects']):
            next_subj = prof['subjects'][next_idx]
            heapq.heappush(heap, (
                -prof['priority'],
                prof_idx,
                next_idx,
                next_subj
            ))

    return output


@app.post("/data")
def assign(config: Config):
    result = process_assignment(config.dict())
    return JSONResponse(content=result)
