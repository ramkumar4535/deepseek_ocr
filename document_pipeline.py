#!/usr/bin/env python3
"""
Automated Document Processing Pipeline

This pipeline monitors an SFTP folder, processes documents using DeepSeek OCR,
and converts the results to structured JSON using Google Gemini Flash 2.5.

Features:
- SFTP folder monitoring with file tracking
- Concurrent document processing
- DeepSeek OCR integration (Stage 1: PDF/Images -> Markdown)
- Google Gemini integration (Stage 2: Markdown -> JSON)
- Robust error handling and retry logic
- Thread-safe file tracking
"""

import asyncio
import json
import logging
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
import hashlib
import os
import sys
import yaml
import threading
from dataclasses import dataclass, asdict
from enum import Enum

import paramiko
import requests
import google.generativeai as genai
from PIL import Image
import fitz  # PyMuPDF

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('pipeline.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class ProcessingStatus(Enum):
    """File processing status enumeration"""
    PENDING = "pending"
    DOWNLOADING = "downloading"
    OCR_PROCESSING = "ocr_processing"
    JSON_EXTRACTION = "json_extraction"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRYING = "retrying"


@dataclass
class FileRecord:
    """Data class for tracking file processing"""
    filename: str
    remote_path: str
    file_hash: str
    file_size: int
    status: ProcessingStatus
    created_at: datetime
    updated_at: datetime
    attempts: int = 0
    error_message: Optional[str] = None
    ocr_output_path: Optional[str] = None
    json_output_path: Optional[str] = None


@dataclass
class ProcessingResult:
    """Data class for processing results"""
    success: bool
    file_record: FileRecord
    ocr_content: Optional[str] = None
    json_content: Optional[Dict] = None
    error_message: Optional[str] = None


class ConfigManager:
    """Configuration management with validation"""
    
    def __init__(self, config_path: str = "config.yaml"):
        self.config_path = config_path
        self.config = self._load_config()
        self._validate_config()
    
    def _load_config(self) -> Dict:
        """Load configuration from YAML file"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as file:
                config = yaml.safe_load(file)
                logger.info(f"Configuration loaded from {self.config_path}")
                return config
        except FileNotFoundError:
            logger.error(f"Configuration file not found: {self.config_path}")
            raise
        except yaml.YAMLError as e:
            logger.error(f"Error parsing configuration file: {e}")
            raise
    
    def _validate_config(self):
        """Validate required configuration sections"""
        required_sections = ['sftp', 'deepseek_ocr', 'gemini', 'processing', 'file_tracking']
        for section in required_sections:
            if section not in self.config:
                raise ValueError(f"Missing required configuration section: {section}")
        
        # Validate critical settings
        if not self.config['gemini'].get('api_key'):
            logger.warning("Gemini API key not configured")
        
        if not self.config['sftp'].get('host'):
            raise ValueError("SFTP host not configured")
    
    def get(self, key_path: str, default=None):
        """Get configuration value using dot notation (e.g., 'sftp.host')"""
        keys = key_path.split('.')
        value = self.config
        
        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return default
        
        return value


class FileTracker:
    """Thread-safe file tracking using SQLite database"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.lock = threading.Lock()
        self._init_database()
    
    def _init_database(self):
        """Initialize SQLite database for file tracking"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS processed_files (
                    filename TEXT PRIMARY KEY,
                    remote_path TEXT NOT NULL,
                    file_hash TEXT NOT NULL,
                    file_size INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TIMESTAMP NOT NULL,
                    updated_at TIMESTAMP NOT NULL,
                    attempts INTEGER DEFAULT 0,
                    error_message TEXT,
                    ocr_output_path TEXT,
                    json_output_path TEXT
                )
            ''')
            conn.commit()
            logger.info(f"File tracking database initialized: {self.db_path}")
    
    def add_file(self, file_record: FileRecord) -> bool:
        """Add a new file record to tracking database"""
        with self.lock:
            try:
                with sqlite3.connect(self.db_path) as conn:
                    conn.execute('''
                        INSERT OR REPLACE INTO processed_files 
                        (filename, remote_path, file_hash, file_size, status, 
                         created_at, updated_at, attempts, error_message, 
                         ocr_output_path, json_output_path)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        file_record.filename,
                        file_record.remote_path,
                        file_record.file_hash,
                        file_record.file_size,
                        file_record.status.value,
                        file_record.created_at,
                        file_record.updated_at,
                        file_record.attempts,
                        file_record.error_message,
                        file_record.ocr_output_path,
                        file_record.json_output_path
                    ))
                    conn.commit()
                    return True
            except sqlite3.Error as e:
                logger.error(f"Error adding file record: {e}")
                return False
    
    def update_file_status(self, filename: str, status: ProcessingStatus, 
                          error_message: Optional[str] = None,
                          ocr_output_path: Optional[str] = None,
                          json_output_path: Optional[str] = None) -> bool:
        """Update file processing status"""
        with self.lock:
            try:
                with sqlite3.connect(self.db_path) as conn:
                    conn.execute('''
                        UPDATE processed_files 
                        SET status = ?, updated_at = ?, error_message = ?,
                            ocr_output_path = ?, json_output_path = ?
                        WHERE filename = ?
                    ''', (
                        status.value,
                        datetime.now(),
                        error_message,
                        ocr_output_path,
                        json_output_path,
                        filename
                    ))
                    conn.commit()
                    return True
            except sqlite3.Error as e:
                logger.error(f"Error updating file status: {e}")
                return False
    
    def increment_attempts(self, filename: str) -> bool:
        """Increment retry attempts for a file"""
        with self.lock:
            try:
                with sqlite3.connect(self.db_path) as conn:
                    conn.execute('''
                        UPDATE processed_files 
                        SET attempts = attempts + 1, updated_at = ?
                        WHERE filename = ?
                    ''', (datetime.now(), filename))
                    conn.commit()
                    return True
            except sqlite3.Error as e:
                logger.error(f"Error incrementing attempts: {e}")
                return False
    
    def is_file_processed(self, filename: str, file_hash: str) -> bool:
        """Check if file has been successfully processed"""
        with self.lock:
            try:
                with sqlite3.connect(self.db_path) as conn:
                    cursor = conn.execute('''
                        SELECT status FROM processed_files 
                        WHERE filename = ? AND file_hash = ? AND status = ?
                    ''', (filename, file_hash, ProcessingStatus.COMPLETED.value))
                    return cursor.fetchone() is not None
            except sqlite3.Error as e:
                logger.error(f"Error checking file status: {e}")
                return False
    
    def get_file_record(self, filename: str) -> Optional[FileRecord]:
        """Get file record by filename"""
        with self.lock:
            try:
                with sqlite3.connect(self.db_path) as conn:
                    cursor = conn.execute('''
                        SELECT * FROM processed_files WHERE filename = ?
                    ''', (filename,))
                    row = cursor.fetchone()
                    
                    if row:
                        return FileRecord(
                            filename=row[0],
                            remote_path=row[1],
                            file_hash=row[2],
                            file_size=row[3],
                            status=ProcessingStatus(row[4]),
                            created_at=datetime.fromisoformat(row[5]),
                            updated_at=datetime.fromisoformat(row[6]),
                            attempts=row[7],
                            error_message=row[8],
                            ocr_output_path=row[9],
                            json_output_path=row[10]
                        )
                    return None
            except sqlite3.Error as e:
                logger.error(f"Error getting file record: {e}")
                return None
    
    def get_failed_files(self, max_attempts: int) -> List[FileRecord]:
        """Get files that failed processing and can be retried"""
        with self.lock:
            try:
                with sqlite3.connect(self.db_path) as conn:
                    cursor = conn.execute('''
                        SELECT * FROM processed_files 
                        WHERE status = ? AND attempts < ?
                    ''', (ProcessingStatus.FAILED.value, max_attempts))
                    
                    failed_files = []
                    for row in cursor.fetchall():
                        failed_files.append(FileRecord(
                            filename=row[0],
                            remote_path=row[1],
                            file_hash=row[2],
                            file_size=row[3],
                            status=ProcessingStatus(row[4]),
                            created_at=datetime.fromisoformat(row[5]),
                            updated_at=datetime.fromisoformat(row[6]),
                            attempts=row[7],
                            error_message=row[8],
                            ocr_output_path=row[9],
                            json_output_path=row[10]
                        ))
                    return failed_files
            except sqlite3.Error as e:
                logger.error(f"Error getting failed files: {e}")
                return []


class SFTPMonitor:
    """SFTP folder monitoring with secure connection handling"""
    
    def __init__(self, config: ConfigManager, file_tracker: FileTracker):
        self.config = config
        self.file_tracker = file_tracker
        self.sftp_client = None
        self.ssh_client = None
        
        # Create local temp directory
        self.temp_dir = Path(config.get('sftp.local_temp_folder', './temp_downloads/'))
        self.temp_dir.mkdir(parents=True, exist_ok=True)
    
    def _connect_sftp(self) -> bool:
        """Establish SFTP connection with retry logic"""
        max_retries = self.config.get('sftp.max_retries', 3)
        
        for attempt in range(max_retries):
            try:
                # Create SSH client
                self.ssh_client = paramiko.SSHClient()
                self.ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                
                # Connection parameters
                connect_params = {
                    'hostname': self.config.get('sftp.host'),
                    'port': self.config.get('sftp.port', 22),
                    'username': self.config.get('sftp.username'),
                    'timeout': self.config.get('sftp.connection_timeout', 30)
                }
                
                # Use password or private key authentication
                if self.config.get('sftp.password'):
                    connect_params['password'] = self.config.get('sftp.password')
                elif self.config.get('sftp.private_key_path'):
                    connect_params['key_filename'] = self.config.get('sftp.private_key_path')
                else:
                    logger.error("No authentication method configured for SFTP")
                    return False
                
                # Connect
                self.ssh_client.connect(**connect_params)
                self.sftp_client = self.ssh_client.open_sftp()
                
                logger.info(f"SFTP connection established to {self.config.get('sftp.host')}")
                return True
                
            except Exception as e:
                logger.warning(f"SFTP connection attempt {attempt + 1} failed: {e}")
                self._disconnect_sftp()
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)  # Exponential backoff
        
        logger.error("Failed to establish SFTP connection after all retries")
        return False
    
    def _disconnect_sftp(self):
        """Safely disconnect SFTP connection"""
        try:
            if self.sftp_client:
                self.sftp_client.close()
                self.sftp_client = None
            if self.ssh_client:
                self.ssh_client.close()
                self.ssh_client = None
        except Exception as e:
            logger.warning(f"Error during SFTP disconnection: {e}")
    
    def _calculate_file_hash(self, file_path: Path) -> str:
        """Calculate SHA-256 hash of a file"""
        hash_sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_sha256.update(chunk)
        return hash_sha256.hexdigest()
    
    def scan_remote_folder(self) -> List[Tuple[str, int]]:
        """Scan remote SFTP folder for supported files"""
        if not self.sftp_client:
            if not self._connect_sftp():
                return []
        
        try:
            remote_folder = self.config.get('sftp.remote_folder', '/rajesh/')
            supported_extensions = self.config.get('processing.supported_extensions', ['.pdf', '.png', '.jpg', '.jpeg'])
            
            files = []
            file_list = self.sftp_client.listdir_attr(remote_folder)
            
            for file_attr in file_list:
                filename = file_attr.filename
                file_path = f"{remote_folder.rstrip('/')}/{filename}"
                
                # Check if file has supported extension
                if any(filename.lower().endswith(ext.lower()) for ext in supported_extensions):
                    files.append((file_path, file_attr.st_size))
                    logger.debug(f"Found supported file: {filename} ({file_attr.st_size} bytes)")
            
            logger.info(f"Found {len(files)} supported files in remote folder")
            return files
            
        except Exception as e:
            logger.error(f"Error scanning remote folder: {e}")
            self._disconnect_sftp()
            return []
    
    def download_file(self, remote_path: str, file_size: int) -> Optional[Path]:
        """Download file from SFTP server"""
        if not self.sftp_client:
            if not self._connect_sftp():
                return None
        
        try:
            filename = Path(remote_path).name
            local_path = self.temp_dir / filename
            
            logger.info(f"Downloading {filename} ({file_size} bytes)")
            self.sftp_client.get(remote_path, str(local_path))
            
            # Verify download
            if local_path.exists() and local_path.stat().st_size == file_size:
                logger.info(f"Successfully downloaded {filename}")
                return local_path
            else:
                logger.error(f"Download verification failed for {filename}")
                if local_path.exists():
                    local_path.unlink()
                return None
                
        except Exception as e:
            logger.error(f"Error downloading file {remote_path}: {e}")
            return None
    
    def get_new_files(self) -> List[FileRecord]:
        """Get list of new files that need processing"""
        remote_files = self.scan_remote_folder()
        new_files = []
        
        for remote_path, file_size in remote_files:
            filename = Path(remote_path).name
            
            # Download file temporarily to calculate hash
            local_path = self.download_file(remote_path, file_size)
            if not local_path:
                continue
            
            try:
                file_hash = self._calculate_file_hash(local_path)
                
                # Check if file is already processed
                if not self.file_tracker.is_file_processed(filename, file_hash):
                    file_record = FileRecord(
                        filename=filename,
                        remote_path=remote_path,
                        file_hash=file_hash,
                        file_size=file_size,
                        status=ProcessingStatus.PENDING,
                        created_at=datetime.now(),
                        updated_at=datetime.now()
                    )
                    new_files.append(file_record)
                    logger.info(f"New file detected: {filename}")
                else:
                    logger.debug(f"File already processed: {filename}")
                    # Clean up downloaded file
                    local_path.unlink()
                    
            except Exception as e:
                logger.error(f"Error processing file {filename}: {e}")
                if local_path.exists():
                    local_path.unlink()
        
        return new_files


class DocumentProcessor:
    """Main document processing pipeline with concurrent processing support"""
    
    def __init__(self, config_path: str = "config.yaml"):
        self.config = ConfigManager(config_path)
        self.file_tracker = FileTracker(self.config.get('file_tracking.database_path', './processed_files.db'))
        self.sftp_monitor = SFTPMonitor(self.config, self.file_tracker)
        
        # Import processors (lazy loading to avoid import issues)
        from ocr_processor import DeepSeekOCRProcessor
        from gemini_processor import GeminiJSONProcessor
        
        self.ocr_processor = DeepSeekOCRProcessor(self.config)
        self.gemini_processor = GeminiJSONProcessor(self.config)
        
        # Create output directories
        self.output_dir = Path(self.config.get('processing.output_folder', './processed_output/'))
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Processing configuration
        self.max_concurrent = self.config.get('processing.max_concurrent_files', 5)
        self.max_file_retries = self.config.get('error_handling.max_file_retries', 3)
        
        logger.info("Document processing pipeline initialized")
    
    def _process_single_file(self, file_record: FileRecord) -> ProcessingResult:
        """Process a single file through the complete pipeline"""
        try:
            logger.info(f"Starting processing for file: {file_record.filename}")
            
            # Update status to downloading
            self.file_tracker.update_file_status(file_record.filename, ProcessingStatus.DOWNLOADING)
            
            # Download file from SFTP
            local_file_path = self.sftp_monitor.download_file(file_record.remote_path, file_record.file_size)
            if not local_file_path:
                error_msg = f"Failed to download file: {file_record.filename}"
                logger.error(error_msg)
                self.file_tracker.update_file_status(file_record.filename, ProcessingStatus.FAILED, error_msg)
                return ProcessingResult(success=False, file_record=file_record, error_message=error_msg)
            
            try:
                # Stage 1: OCR Processing
                logger.info(f"Stage 1: OCR processing for {file_record.filename}")
                self.file_tracker.update_file_status(file_record.filename, ProcessingStatus.OCR_PROCESSING)
                
                ocr_output_path = self.ocr_processor.process_document(
                    local_file_path, 
                    self.output_dir / "ocr_output"
                )
                
                if not ocr_output_path:
                    error_msg = f"OCR processing failed for: {file_record.filename}"
                    logger.error(error_msg)
                    self.file_tracker.update_file_status(file_record.filename, ProcessingStatus.FAILED, error_msg)
                    return ProcessingResult(success=False, file_record=file_record, error_message=error_msg)
                
                # Read OCR content
                with open(ocr_output_path, 'r', encoding='utf-8') as f:
                    ocr_content = f.read()
                
                # Stage 2: JSON Extraction
                logger.info(f"Stage 2: JSON extraction for {file_record.filename}")
                self.file_tracker.update_file_status(file_record.filename, ProcessingStatus.JSON_EXTRACTION)
                
                json_output_path = self.gemini_processor.process_markdown_file(
                    ocr_output_path,
                    self.output_dir / "json_output"
                )
                
                if not json_output_path:
                    error_msg = f"JSON extraction failed for: {file_record.filename}"
                    logger.error(error_msg)
                    self.file_tracker.update_file_status(file_record.filename, ProcessingStatus.FAILED, error_msg)
                    return ProcessingResult(success=False, file_record=file_record, error_message=error_msg)
                
                # Read JSON content
                with open(json_output_path, 'r', encoding='utf-8') as f:
                    json_content = json.load(f)
                
                # Update file record with success
                self.file_tracker.update_file_status(
                    file_record.filename, 
                    ProcessingStatus.COMPLETED,
                    ocr_output_path=str(ocr_output_path),
                    json_output_path=str(json_output_path)
                )
                
                logger.info(f"Successfully completed processing for: {file_record.filename}")
                
                return ProcessingResult(
                    success=True,
                    file_record=file_record,
                    ocr_content=ocr_content,
                    json_content=json_content
                )
                
            finally:
                # Clean up temporary downloaded file
                if self.config.get('file_tracking.cleanup_temp_files', True):
                    if local_file_path and local_file_path.exists():
                        local_file_path.unlink()
                        logger.debug(f"Cleaned up temporary file: {local_file_path}")
        
        except Exception as e:
            error_msg = f"Unexpected error processing {file_record.filename}: {str(e)}"
            logger.error(error_msg)
            self.file_tracker.update_file_status(file_record.filename, ProcessingStatus.FAILED, error_msg)
            return ProcessingResult(success=False, file_record=file_record, error_message=error_msg)
    
    def _process_files_concurrently(self, file_records: List[FileRecord]) -> List[ProcessingResult]:
        """Process multiple files concurrently using ThreadPoolExecutor"""
        if not file_records:
            return []
        
        logger.info(f"Starting concurrent processing of {len(file_records)} files")
        results = []
        
        with ThreadPoolExecutor(max_workers=self.max_concurrent) as executor:
            # Submit all files for processing
            future_to_file = {
                executor.submit(self._process_single_file, file_record): file_record 
                for file_record in file_records
            }
            
            # Collect results as they complete
            for future in as_completed(future_to_file):
                file_record = future_to_file[future]
                try:
                    result = future.result()
                    results.append(result)
                    
                    if result.success:
                        logger.info(f"✅ Successfully processed: {file_record.filename}")
                    else:
                        logger.error(f"❌ Failed to process: {file_record.filename} - {result.error_message}")
                        
                except Exception as e:
                    error_msg = f"Exception in concurrent processing: {str(e)}"
                    logger.error(error_msg)
                    results.append(ProcessingResult(
                        success=False, 
                        file_record=file_record, 
                        error_message=error_msg
                    ))
        
        return results
    
    def _retry_failed_files(self) -> List[ProcessingResult]:
        """Retry processing of previously failed files"""
        failed_files = self.file_tracker.get_failed_files(self.max_file_retries)
        
        if not failed_files:
            logger.info("No failed files to retry")
            return []
        
        logger.info(f"Retrying {len(failed_files)} failed files")
        
        # Increment attempt count and update status
        for file_record in failed_files:
            self.file_tracker.increment_attempts(file_record.filename)
            self.file_tracker.update_file_status(file_record.filename, ProcessingStatus.RETRYING)
        
        # Process the failed files
        return self._process_files_concurrently(failed_files)
    
    def process_new_files(self) -> Dict[str, Any]:
        """Process all new files found in the SFTP folder"""
        try:
            logger.info("Starting new file processing cycle")
            
            # Get new files from SFTP
            new_files = self.sftp_monitor.get_new_files()
            
            if not new_files:
                logger.info("No new files found")
                return {
                    "status": "success",
                    "new_files_processed": 0,
                    "retry_files_processed": 0,
                    "total_processed": 0,
                    "results": []
                }
            
            # Add new files to tracking database
            for file_record in new_files:
                self.file_tracker.add_file(file_record)
            
            logger.info(f"Found {len(new_files)} new files to process")
            
            # Process new files concurrently
            new_results = self._process_files_concurrently(new_files)
            
            # Retry failed files
            retry_results = self._retry_failed_files()
            
            # Combine results
            all_results = new_results + retry_results
            
            # Generate summary
            successful_count = sum(1 for r in all_results if r.success)
            failed_count = len(all_results) - successful_count
            
            summary = {
                "status": "success",
                "new_files_processed": len(new_files),
                "retry_files_processed": len(retry_results),
                "total_processed": len(all_results),
                "successful": successful_count,
                "failed": failed_count,
                "results": [
                    {
                        "filename": r.file_record.filename,
                        "success": r.success,
                        "error_message": r.error_message,
                        "ocr_output": r.file_record.ocr_output_path,
                        "json_output": r.file_record.json_output_path
                    }
                    for r in all_results
                ]
            }
            
            logger.info(f"Processing cycle completed: {successful_count} successful, {failed_count} failed")
            return summary
            
        except Exception as e:
            error_msg = f"Error in processing cycle: {str(e)}"
            logger.error(error_msg)
            return {
                "status": "error",
                "error_message": error_msg,
                "new_files_processed": 0,
                "retry_files_processed": 0,
                "total_processed": 0,
                "results": []
            }
    
    def run_monitoring_loop(self):
        """Run the continuous monitoring loop"""
        polling_interval = self.config.get('sftp.polling_interval_minutes', 5) * 60  # Convert to seconds
        
        logger.info(f"Starting monitoring loop with {polling_interval/60} minute intervals")
        
        while True:
            try:
                logger.info("=" * 50)
                logger.info("Starting new monitoring cycle")
                
                # Process files
                results = self.process_new_files()
                
                # Log summary
                if results["total_processed"] > 0:
                    logger.info(f"Cycle summary: {results['successful']} successful, {results['failed']} failed")
                else:
                    logger.info("No files processed in this cycle")
                
                # Wait for next cycle
                logger.info(f"Waiting {polling_interval/60} minutes until next cycle...")
                time.sleep(polling_interval)
                
            except KeyboardInterrupt:
                logger.info("Monitoring loop interrupted by user")
                break
            except Exception as e:
                logger.error(f"Error in monitoring loop: {e}")
                logger.info(f"Continuing after error, waiting {polling_interval/60} minutes...")
                time.sleep(polling_interval)
    
    def get_processing_status(self) -> Dict[str, Any]:
        """Get current processing status and statistics"""
        try:
            # Get API status
            ocr_status = self.ocr_processor.get_api_status()
            gemini_status = self.gemini_processor.test_api_connection()
            
            # Get file statistics from database
            with sqlite3.connect(self.file_tracker.db_path) as conn:
                cursor = conn.execute('''
                    SELECT status, COUNT(*) as count 
                    FROM processed_files 
                    GROUP BY status
                ''')
                status_counts = dict(cursor.fetchall())
                
                cursor = conn.execute('SELECT COUNT(*) FROM processed_files')
                total_files = cursor.fetchone()[0]
            
            return {
                "pipeline_status": "healthy",
                "ocr_api_status": ocr_status,
                "gemini_api_status": "healthy" if gemini_status else "unhealthy",
                "file_statistics": {
                    "total_files": total_files,
                    "status_breakdown": status_counts
                },
                "configuration": {
                    "max_concurrent_files": self.max_concurrent,
                    "polling_interval_minutes": self.config.get('sftp.polling_interval_minutes', 5),
                    "output_directory": str(self.output_dir)
                }
            }
            
        except Exception as e:
            return {
                "pipeline_status": "error",
                "error_message": str(e)
            }


def main():
    """Main entry point for the document processing pipeline"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Automated Document Processing Pipeline')
    parser.add_argument('--config', default='config.yaml', help='Configuration file path')
    parser.add_argument('--mode', choices=['monitor', 'process-once', 'status'], 
                       default='monitor', help='Operation mode')
    parser.add_argument('--log-level', choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'], 
                       default='INFO', help='Logging level')
    
    args = parser.parse_args()
    
    # Set logging level
    logging.getLogger().setLevel(getattr(logging, args.log_level))
    
    try:
        # Initialize pipeline
        processor = DocumentProcessor(args.config)
        
        if args.mode == 'monitor':
            # Run continuous monitoring
            processor.run_monitoring_loop()
            
        elif args.mode == 'process-once':
            # Process files once and exit
            results = processor.process_new_files()
            print(json.dumps(results, indent=2))
            
        elif args.mode == 'status':
            # Show current status
            status = processor.get_processing_status()
            print(json.dumps(status, indent=2))
            
    except KeyboardInterrupt:
        logger.info("Pipeline stopped by user")
    except Exception as e:
        logger.error(f"Pipeline error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()