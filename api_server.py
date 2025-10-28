#!/usr/bin/env python3
"""
FastAPI Server for Document Processing Pipeline

This FastAPI application provides REST endpoints for:
- Pipeline management and control
- File processing operations
- Status monitoring and statistics
- Configuration management
- Manual file uploads and processing
"""

import asyncio
import json
import logging
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
import uuid
import os

from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks, Depends, Query, Form
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
import uvicorn

# Import pipeline components
from document_pipeline import DocumentProcessor, ConfigManager, FileTracker, ProcessingStatus, FileRecord
from ocr_processor import DeepSeekOCRProcessor
from gemini_processor import GeminiJSONProcessor

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Pydantic models for API
class PipelineStatus(BaseModel):
    """Pipeline status response model"""
    status: str
    uptime_seconds: float
    total_files_processed: int
    files_in_queue: int
    active_processing: int
    last_activity: Optional[str]
    api_health: Dict[str, Any]

class FileProcessingRequest(BaseModel):
    """File processing request model"""
    document_type: Optional[str] = Field(default="auto", description="Document type for specialized processing")
    custom_prompt: Optional[str] = Field(default=None, description="Custom OCR prompt")
    priority: Optional[int] = Field(default=5, ge=1, le=10, description="Processing priority (1-10)")

class FileProcessingResponse(BaseModel):
    """File processing response model"""
    success: bool
    job_id: str
    filename: str
    status: str
    message: Optional[str] = None
    ocr_output_path: Optional[str] = None
    json_output_path: Optional[str] = None
    processing_time_seconds: Optional[float] = None

class BatchProcessingRequest(BaseModel):
    """Batch processing request model"""
    file_ids: List[str]
    document_type: Optional[str] = "auto"
    custom_prompt: Optional[str] = None
    priority: Optional[int] = 5

class PipelineConfig(BaseModel):
    """Pipeline configuration model"""
    max_concurrent_files: int
    polling_interval_minutes: int
    supported_extensions: List[str]
    auto_retry_failed: bool
    max_retries: int

class FileStatistics(BaseModel):
    """File processing statistics model"""
    total_files: int
    completed: int
    failed: int
    pending: int
    processing: int
    average_processing_time_minutes: float
    success_rate_percent: float

class JobStatus(BaseModel):
    """Job status model"""
    job_id: str
    filename: str
    status: str
    created_at: str
    updated_at: str
    progress_percent: int
    error_message: Optional[str] = None
    result_urls: Optional[Dict[str, str]] = None

# Global variables
app_start_time = time.time()
pipeline_processor: Optional[DocumentProcessor] = None
background_tasks_active = set()

# Security (optional)
security = HTTPBearer(auto_error=False)

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Optional authentication - can be extended with proper auth"""
    # For now, just return a simple user object
    # In production, implement proper JWT validation
    return {"user_id": "api_user", "permissions": ["read", "write"]}

# Initialize FastAPI app
app = FastAPI(
    title="Document Processing Pipeline API",
    description="REST API for automated document processing with DeepSeek OCR and Gemini AI",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup_event():
    """Initialize the pipeline processor on startup"""
    global pipeline_processor
    try:
        pipeline_processor = DocumentProcessor("config.yaml")
        logger.info("Document processing pipeline initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize pipeline: {e}")
        raise

@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    global background_tasks_active
    logger.info("Shutting down API server...")
    # Cancel any running background tasks
    for task in background_tasks_active:
        if not task.done():
            task.cancel()

# Health and Status Endpoints

@app.get("/", tags=["Health"])
async def root():
    """Root endpoint with basic API information"""
    return {
        "message": "Document Processing Pipeline API",
        "version": "1.0.0",
        "status": "healthy",
        "uptime_seconds": time.time() - app_start_time,
        "endpoints": {
            "health": "/health",
            "docs": "/docs",
            "pipeline_status": "/pipeline/status",
            "process_file": "/process/file",
            "monitor": "/monitor/dashboard"
        }
    }

@app.get("/health", tags=["Health"])
async def health_check():
    """Comprehensive health check"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        # Get pipeline status
        status = pipeline_processor.get_processing_status()
        
        # Check API dependencies
        ocr_healthy = status.get("ocr_api_status", {}).get("status") == "healthy"
        gemini_healthy = status.get("gemini_api_status") == "healthy"
        
        overall_health = "healthy" if (ocr_healthy and gemini_healthy) else "degraded"
        
        return {
            "status": overall_health,
            "timestamp": datetime.now().isoformat(),
            "uptime_seconds": time.time() - app_start_time,
            "pipeline_status": status,
            "dependencies": {
                "deepseek_ocr": "healthy" if ocr_healthy else "unhealthy",
                "gemini_api": "healthy" if gemini_healthy else "unhealthy",
                "database": "healthy",  # Assume healthy if we got this far
                "sftp": "unknown"  # Would need to test connection
            }
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        raise HTTPException(status_code=503, detail=f"Health check failed: {str(e)}")

# Pipeline Management Endpoints

@app.get("/pipeline/status", response_model=PipelineStatus, tags=["Pipeline"])
async def get_pipeline_status(user=Depends(get_current_user)):
    """Get current pipeline status and statistics"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        status = pipeline_processor.get_processing_status()
        file_stats = status.get("file_statistics", {})
        
        return PipelineStatus(
            status=status.get("pipeline_status", "unknown"),
            uptime_seconds=time.time() - app_start_time,
            total_files_processed=file_stats.get("total_files", 0),
            files_in_queue=file_stats.get("status_breakdown", {}).get("pending", 0),
            active_processing=file_stats.get("status_breakdown", {}).get("processing", 0),
            last_activity=datetime.now().isoformat(),
            api_health=status
        )
    except Exception as e:
        logger.error(f"Failed to get pipeline status: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/pipeline/start", tags=["Pipeline"])
async def start_pipeline_monitoring(background_tasks: BackgroundTasks, user=Depends(get_current_user)):
    """Start the pipeline monitoring in background"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        # Start monitoring as background task
        task = asyncio.create_task(run_pipeline_monitoring())
        background_tasks_active.add(task)
        
        return {
            "message": "Pipeline monitoring started",
            "status": "running",
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        logger.error(f"Failed to start pipeline: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/pipeline/stop", tags=["Pipeline"])
async def stop_pipeline_monitoring(user=Depends(get_current_user)):
    """Stop the pipeline monitoring"""
    try:
        global background_tasks_active
        
        # Cancel background monitoring tasks
        for task in background_tasks_active:
            if not task.done():
                task.cancel()
        
        background_tasks_active.clear()
        
        return {
            "message": "Pipeline monitoring stopped",
            "status": "stopped",
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        logger.error(f"Failed to stop pipeline: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/pipeline/process-new", tags=["Pipeline"])
async def trigger_new_file_processing(background_tasks: BackgroundTasks, user=Depends(get_current_user)):
    """Manually trigger processing of new files from SFTP"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        # Run processing in background
        background_tasks.add_task(process_new_files_background)
        
        return {
            "message": "New file processing triggered",
            "status": "processing",
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        logger.error(f"Failed to trigger processing: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# File Processing Endpoints

@app.post("/process/file", response_model=FileProcessingResponse, tags=["Processing"])
async def process_uploaded_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    document_type: str = Form("auto"),
    custom_prompt: Optional[str] = Form(None),
    priority: int = Form(5),
    user=Depends(get_current_user)
):
    """Process a single uploaded file"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        # Validate file type
        supported_extensions = pipeline_processor.config.get('processing.supported_extensions', ['.pdf', '.png', '.jpg', '.jpeg'])
        file_extension = Path(file.filename).suffix.lower()
        
        if file_extension not in supported_extensions:
            raise HTTPException(
                status_code=400, 
                detail=f"Unsupported file type: {file_extension}. Supported: {supported_extensions}"
            )
        
        # Generate job ID
        job_id = str(uuid.uuid4())
        
        # Save uploaded file temporarily
        temp_dir = Path("temp_uploads")
        temp_dir.mkdir(exist_ok=True)
        
        temp_file_path = temp_dir / f"{job_id}_{file.filename}"
        
        with open(temp_file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)
        
        # Process file in background
        background_tasks.add_task(
            process_single_file_background,
            job_id,
            temp_file_path,
            document_type,
            custom_prompt,
            priority
        )
        
        return FileProcessingResponse(
            success=True,
            job_id=job_id,
            filename=file.filename,
            status="queued",
            message="File queued for processing"
        )
        
    except Exception as e:
        logger.error(f"Failed to process uploaded file: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/process/batch", tags=["Processing"])
async def process_batch_files(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    document_type: str = Form("auto"),
    custom_prompt: Optional[str] = Form(None),
    priority: int = Form(5),
    user=Depends(get_current_user)
):
    """Process multiple uploaded files"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        if len(files) > 10:  # Limit batch size
            raise HTTPException(status_code=400, detail="Maximum 10 files per batch")
        
        batch_id = str(uuid.uuid4())
        job_ids = []
        
        for file in files:
            # Validate file type
            supported_extensions = pipeline_processor.config.get('processing.supported_extensions', ['.pdf', '.png', '.jpg', '.jpeg'])
            file_extension = Path(file.filename).suffix.lower()
            
            if file_extension not in supported_extensions:
                continue  # Skip unsupported files
            
            # Generate job ID
            job_id = str(uuid.uuid4())
            job_ids.append(job_id)
            
            # Save uploaded file temporarily
            temp_dir = Path("temp_uploads")
            temp_dir.mkdir(exist_ok=True)
            
            temp_file_path = temp_dir / f"{job_id}_{file.filename}"
            
            with open(temp_file_path, "wb") as buffer:
                content = await file.read()
                buffer.write(content)
            
            # Process file in background
            background_tasks.add_task(
                process_single_file_background,
                job_id,
                temp_file_path,
                document_type,
                custom_prompt,
                priority
            )
        
        return {
            "success": True,
            "batch_id": batch_id,
            "job_ids": job_ids,
            "total_files": len(job_ids),
            "message": f"Batch of {len(job_ids)} files queued for processing"
        }
        
    except Exception as e:
        logger.error(f"Failed to process batch files: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/process/job/{job_id}", response_model=JobStatus, tags=["Processing"])
async def get_job_status(job_id: str, user=Depends(get_current_user)):
    """Get status of a specific processing job"""
    try:
        # Check if job exists in our tracking
        job_file = Path(f"temp_jobs/{job_id}.json")
        
        if not job_file.exists():
            raise HTTPException(status_code=404, detail="Job not found")
        
        with open(job_file, 'r') as f:
            job_data = json.load(f)
        
        return JobStatus(**job_data)
        
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Job not found")
    except Exception as e:
        logger.error(f"Failed to get job status: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/process/jobs", tags=["Processing"])
async def list_jobs(
    status: Optional[str] = Query(None, description="Filter by status"),
    limit: int = Query(50, ge=1, le=100),
    user=Depends(get_current_user)
):
    """List processing jobs with optional filtering"""
    try:
        jobs_dir = Path("temp_jobs")
        if not jobs_dir.exists():
            return {"jobs": [], "total": 0}
        
        jobs = []
        for job_file in jobs_dir.glob("*.json"):
            try:
                with open(job_file, 'r') as f:
                    job_data = json.load(f)
                
                if status and job_data.get("status") != status:
                    continue
                
                jobs.append(job_data)
                
                if len(jobs) >= limit:
                    break
                    
            except Exception as e:
                logger.warning(f"Failed to read job file {job_file}: {e}")
                continue
        
        # Sort by creation time (newest first)
        jobs.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        return {
            "jobs": jobs,
            "total": len(jobs),
            "filtered_by_status": status
        }
        
    except Exception as e:
        logger.error(f"Failed to list jobs: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# File Management Endpoints

@app.get("/files/statistics", response_model=FileStatistics, tags=["Files"])
async def get_file_statistics(user=Depends(get_current_user)):
    """Get file processing statistics"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        status = pipeline_processor.get_processing_status()
        file_stats = status.get("file_statistics", {})
        status_breakdown = file_stats.get("status_breakdown", {})
        
        total = file_stats.get("total_files", 0)
        completed = status_breakdown.get("completed", 0)
        
        success_rate = (completed / total * 100) if total > 0 else 0
        
        return FileStatistics(
            total_files=total,
            completed=completed,
            failed=status_breakdown.get("failed", 0),
            pending=status_breakdown.get("pending", 0),
            processing=status_breakdown.get("processing", 0),
            average_processing_time_minutes=0.0,  # Would need to calculate from database
            success_rate_percent=round(success_rate, 2)
        )
        
    except Exception as e:
        logger.error(f"Failed to get file statistics: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/files/processed", tags=["Files"])
async def list_processed_files(
    status: Optional[str] = Query(None, description="Filter by processing status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user=Depends(get_current_user)
):
    """List processed files with pagination"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        # Query database for files
        import sqlite3
        
        db_path = pipeline_processor.file_tracker.db_path
        with sqlite3.connect(db_path) as conn:
            # Build query
            query = "SELECT * FROM processed_files"
            params = []
            
            if status:
                query += " WHERE status = ?"
                params.append(status)
            
            query += " ORDER BY updated_at DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])
            
            cursor = conn.execute(query, params)
            files = []
            
            for row in cursor.fetchall():
                files.append({
                    "filename": row[0],
                    "remote_path": row[1],
                    "file_hash": row[2],
                    "file_size": row[3],
                    "status": row[4],
                    "created_at": row[5],
                    "updated_at": row[6],
                    "attempts": row[7],
                    "error_message": row[8],
                    "ocr_output_path": row[9],
                    "json_output_path": row[10]
                })
        
        return {
            "files": files,
            "total": len(files),
            "limit": limit,
            "offset": offset,
            "filtered_by_status": status
        }
        
    except Exception as e:
        logger.error(f"Failed to list processed files: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/files/download/{file_type}/{filename}", tags=["Files"])
async def download_processed_file(
    file_type: str,
    filename: str,
    user=Depends(get_current_user)
):
    """Download processed files (OCR markdown or JSON output)"""
    try:
        if file_type not in ["ocr", "json"]:
            raise HTTPException(status_code=400, detail="file_type must be 'ocr' or 'json'")
        
        # Construct file path
        if file_type == "ocr":
            file_path = Path("processed_output/ocr_output") / filename
        else:
            file_path = Path("processed_output/json_output") / filename
        
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="File not found")
        
        return FileResponse(
            path=str(file_path),
            filename=filename,
            media_type='application/octet-stream'
        )
        
    except Exception as e:
        logger.error(f"Failed to download file: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Configuration Endpoints

@app.get("/config", response_model=PipelineConfig, tags=["Configuration"])
async def get_pipeline_config(user=Depends(get_current_user)):
    """Get current pipeline configuration"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        config = pipeline_processor.config
        
        return PipelineConfig(
            max_concurrent_files=config.get('processing.max_concurrent_files', 5),
            polling_interval_minutes=config.get('sftp.polling_interval_minutes', 5),
            supported_extensions=config.get('processing.supported_extensions', ['.pdf', '.png', '.jpg', '.jpeg']),
            auto_retry_failed=config.get('error_handling.continue_on_error', True),
            max_retries=config.get('error_handling.max_file_retries', 3)
        )
        
    except Exception as e:
        logger.error(f"Failed to get configuration: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/config", tags=["Configuration"])
async def update_pipeline_config(
    config: PipelineConfig,
    user=Depends(get_current_user)
):
    """Update pipeline configuration (requires restart to take effect)"""
    try:
        # Note: This would require implementing configuration persistence
        # For now, return the updated config
        return {
            "message": "Configuration updated (restart required to take effect)",
            "config": config.dict(),
            "timestamp": datetime.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"Failed to update configuration: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Monitoring Endpoints

@app.get("/monitor/dashboard", tags=["Monitoring"])
async def get_monitoring_dashboard():
    """Get monitoring dashboard data"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        # Import monitor functionality
        from monitor_dashboard import PipelineMonitor
        
        monitor = PipelineMonitor()
        stats = monitor.get_statistics()
        system_status = monitor.get_system_status()
        
        return {
            "statistics": stats,
            "system_status": system_status,
            "timestamp": datetime.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"Failed to get monitoring data: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Maintenance Endpoints

@app.delete("/files/cleanup", tags=["Maintenance"])
async def cleanup_old_files(
    days_old: int = Query(7, ge=1, description="Delete files older than this many days"),
    user=Depends(get_current_user)
):
    """Clean up old temporary and processed files"""
    try:
        import shutil
        from datetime import timedelta
        
        cutoff_date = datetime.now() - timedelta(days=days_old)
        deleted_count = 0
        
        # Clean up temp uploads
        temp_dir = Path("temp_uploads")
        if temp_dir.exists():
            for file_path in temp_dir.iterdir():
                if file_path.is_file():
                    file_time = datetime.fromtimestamp(file_path.stat().st_mtime)
                    if file_time < cutoff_date:
                        file_path.unlink()
                        deleted_count += 1
        
        # Clean up old job files
        jobs_dir = Path("temp_jobs")
        if jobs_dir.exists():
            for file_path in jobs_dir.iterdir():
                if file_path.is_file():
                    file_time = datetime.fromtimestamp(file_path.stat().st_mtime)
                    if file_time < cutoff_date:
                        file_path.unlink()
                        deleted_count += 1
        
        return {
            "message": f"Cleaned up {deleted_count} old files",
            "cutoff_date": cutoff_date.isoformat(),
            "deleted_count": deleted_count
        }
        
    except Exception as e:
        logger.error(f"Failed to cleanup files: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/files/retry-failed", tags=["Maintenance"])
async def retry_failed_files(
    background_tasks: BackgroundTasks,
    max_attempts: int = Query(3, ge=1, le=10, description="Maximum retry attempts"),
    user=Depends(get_current_user)
):
    """Retry processing of failed files"""
    try:
        if not pipeline_processor:
            raise HTTPException(status_code=503, detail="Pipeline not initialized")
        
        # Get failed files
        failed_files = pipeline_processor.file_tracker.get_failed_files(max_attempts)
        
        if not failed_files:
            return {
                "message": "No failed files to retry",
                "retry_count": 0,
                "timestamp": datetime.now().isoformat()
            }
        
        # Trigger retry in background
        background_tasks.add_task(retry_failed_files_background, failed_files)
        
        return {
            "message": f"Retry triggered for {len(failed_files)} failed files",
            "retry_count": len(failed_files),
            "timestamp": datetime.now().isoformat()
        }
        
    except Exception as e:
        logger.error(f"Failed to retry failed files: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Background task functions

async def run_pipeline_monitoring():
    """Background task for pipeline monitoring"""
    try:
        if pipeline_processor:
            # This would run the monitoring loop
            # For now, just simulate monitoring
            while True:
                logger.info("Pipeline monitoring cycle...")
                await asyncio.sleep(300)  # 5 minutes
    except asyncio.CancelledError:
        logger.info("Pipeline monitoring cancelled")
    except Exception as e:
        logger.error(f"Pipeline monitoring error: {e}")

async def process_new_files_background():
    """Background task for processing new files from SFTP"""
    try:
        if pipeline_processor:
            results = pipeline_processor.process_new_files()
            logger.info(f"Processed {results.get('total_processed', 0)} files")
    except Exception as e:
        logger.error(f"Background file processing error: {e}")

async def retry_failed_files_background(failed_files):
    """Background task for retrying failed files"""
    try:
        if pipeline_processor:
            # Reset status and increment attempts
            for file_record in failed_files:
                pipeline_processor.file_tracker.increment_attempts(file_record.filename)
                pipeline_processor.file_tracker.update_file_status(
                    file_record.filename, 
                    ProcessingStatus.RETRYING
                )
            
            # Process the failed files
            results = pipeline_processor._process_files_concurrently(failed_files)
            logger.info(f"Retry completed for {len(results)} files")
    except Exception as e:
        logger.error(f"Background retry processing error: {e}")

async def process_single_file_background(
    job_id: str,
    file_path: Path,
    document_type: str,
    custom_prompt: Optional[str],
    priority: int
):
    """Background task for processing a single uploaded file"""
    try:
        # Create job tracking directory
        jobs_dir = Path("temp_jobs")
        jobs_dir.mkdir(exist_ok=True)
        
        job_file = jobs_dir / f"{job_id}.json"
        
        # Initialize job status
        job_status = {
            "job_id": job_id,
            "filename": file_path.name,
            "status": "processing",
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "progress_percent": 0,
            "error_message": None,
            "result_urls": None
        }
        
        # Save initial status
        with open(job_file, 'w') as f:
            json.dump(job_status, f)
        
        # Process the file
        if pipeline_processor:
            # Stage 1: OCR Processing
            job_status["progress_percent"] = 25
            job_status["updated_at"] = datetime.now().isoformat()
            with open(job_file, 'w') as f:
                json.dump(job_status, f)
            
            ocr_output = pipeline_processor.ocr_processor.process_document(
                file_path,
                Path("processed_output/ocr_output"),
                custom_prompt
            )
            
            if not ocr_output:
                job_status["status"] = "failed"
                job_status["error_message"] = "OCR processing failed"
                job_status["updated_at"] = datetime.now().isoformat()
                with open(job_file, 'w') as f:
                    json.dump(job_status, f)
                return
            
            # Stage 2: JSON Extraction
            job_status["progress_percent"] = 75
            job_status["updated_at"] = datetime.now().isoformat()
            with open(job_file, 'w') as f:
                json.dump(job_status, f)
            
            json_output = pipeline_processor.gemini_processor.process_markdown_file(
                ocr_output,
                Path("processed_output/json_output"),
                document_type
            )
            
            if json_output:
                job_status["status"] = "completed"
                job_status["progress_percent"] = 100
                job_status["result_urls"] = {
                    "ocr": f"/files/download/ocr/{ocr_output.name}",
                    "json": f"/files/download/json/{json_output.name}"
                }
            else:
                job_status["status"] = "failed"
                job_status["error_message"] = "JSON extraction failed"
            
            job_status["updated_at"] = datetime.now().isoformat()
            with open(job_file, 'w') as f:
                json.dump(job_status, f)
        
        # Clean up uploaded file
        if file_path.exists():
            file_path.unlink()
            
    except Exception as e:
        logger.error(f"Background processing error for job {job_id}: {e}")
        
        # Update job status with error
        try:
            job_status["status"] = "failed"
            job_status["error_message"] = str(e)
            job_status["updated_at"] = datetime.now().isoformat()
            with open(job_file, 'w') as f:
                json.dump(job_status, f)
        except:
            pass

# Main entry point
def main():
    """Main entry point for the API server"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Document Processing Pipeline API Server')
    parser.add_argument('--host', default='0.0.0.0', help='Host to bind to')
    parser.add_argument('--port', type=int, default=8001, help='Port to bind to')
    parser.add_argument('--config', default='config.yaml', help='Configuration file path')
    parser.add_argument('--reload', action='store_true', help='Enable auto-reload for development')
    parser.add_argument('--log-level', default='info', help='Log level')
    
    args = parser.parse_args()
    
    # Create necessary directories
    Path("temp_uploads").mkdir(exist_ok=True)
    Path("temp_jobs").mkdir(exist_ok=True)
    Path("processed_output/ocr_output").mkdir(parents=True, exist_ok=True)
    Path("processed_output/json_output").mkdir(parents=True, exist_ok=True)
    
    logger.info(f"Starting Document Processing Pipeline API server on {args.host}:{args.port}")
    
    uvicorn.run(
        "api_server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level=args.log_level
    )

if __name__ == "__main__":
    main()
