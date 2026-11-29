from fastapi import APIRouter, HTTPException, Request
from ..services.jobs import list_jobs, get_job, cancel_job, retry_job

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("")
def jobs(limit: int = 50):
    return {"jobs": list_jobs(limit)}


@router.get("/{job_id}")
def detail(job_id: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.post("/{job_id}/cancel")
def cancel(job_id: str, request: Request):
    runner = getattr(request.app.state, "jobs", None)
    return {"cancelled": runner.cancel(job_id) if runner else cancel_job(job_id)}


@router.post("/{job_id}/retry")
def retry(job_id: str):
    return {"queued": retry_job(job_id)}
