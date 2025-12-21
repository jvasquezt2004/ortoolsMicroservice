from fastapi import APIRouter, HTTPException
from services.priorities import run_allocation_algorithm
from schemas.priorities import AllocationRequest

router = APIRouter()

@router.post('/set-priorities')
async def allocate_subjects(data: AllocationRequest):
    try:
        allocation_results = run_allocation_algorithm(data=data)
        return {
            "status": "success",
            "data": allocation_results,
            "unassigned_subjects": []
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))