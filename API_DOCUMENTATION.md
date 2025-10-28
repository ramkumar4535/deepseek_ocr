# Document Processing Pipeline - FastAPI Documentation

A comprehensive REST API for the automated document processing pipeline that provides endpoints for file processing, pipeline management, monitoring, and configuration.

## 🚀 Quick Start

### Starting the API Server

```bash
# Install dependencies
pip install -r requirements.txt

# Start the API server
python api_server.py --host 0.0.0.0 --port 8001

# Or with auto-reload for development
python api_server.py --reload --log-level debug
```

### Access the API

- **API Server**: http://localhost:8001
- **Interactive Docs**: http://localhost:8001/docs
- **ReDoc**: http://localhost:8001/redoc
- **OpenAPI Schema**: http://localhost:8001/openapi.json

## 📋 API Overview

The API is organized into the following categories:

| Category | Description | Endpoints |
|----------|-------------|-----------|
| **Health** | System health and status | `/`, `/health` |
| **Pipeline** | Pipeline control and monitoring | `/pipeline/*` |
| **Processing** | File processing operations | `/process/*` |
| **Files** | File management and downloads | `/files/*` |
| **Configuration** | Pipeline configuration | `/config` |
| **Monitoring** | Dashboard and statistics | `/monitor/*` |
| **Maintenance** | Cleanup and maintenance | `/files/cleanup`, `/files/retry-failed` |

## 🔐 Authentication

The API uses optional Bearer token authentication. For production use, implement proper JWT validation in the `get_current_user` function.

```bash
# Example with authentication
curl -H "Authorization: Bearer your-token" http://localhost:8001/pipeline/status
```

## 📖 API Endpoints

### Health Endpoints

#### `GET /` - Root Information
Basic API information and available endpoints.

**Response:**
```json
{
  "message": "Document Processing Pipeline API",
  "version": "1.0.0",
  "status": "healthy",
  "uptime_seconds": 3600.5,
  "endpoints": {
    "health": "/health",
    "docs": "/docs",
    "pipeline_status": "/pipeline/status",
    "process_file": "/process/file",
    "monitor": "/monitor/dashboard"
  }
}
```

#### `GET /health` - Health Check
Comprehensive health check including dependency status.

**Response:**
```json
{
  "status": "healthy",
  "timestamp": "2024-01-15T10:30:00Z",
  "uptime_seconds": 3600.5,
  "pipeline_status": {
    "pipeline_status": "healthy",
    "ocr_api_status": {"status": "healthy"},
    "gemini_api_status": "healthy"
  },
  "dependencies": {
    "deepseek_ocr": "healthy",
    "gemini_api": "healthy",
    "database": "healthy",
    "sftp": "unknown"
  }
}
```

### Pipeline Management

#### `GET /pipeline/status` - Get Pipeline Status
Get current pipeline status and statistics.

**Response:**
```json
{
  "status": "healthy",
  "uptime_seconds": 3600.5,
  "total_files_processed": 150,
  "files_in_queue": 5,
  "active_processing": 2,
  "last_activity": "2024-01-15T10:30:00Z",
  "api_health": {
    "pipeline_status": "healthy",
    "file_statistics": {
      "total_files": 150,
      "status_breakdown": {
        "completed": 140,
        "failed": 5,
        "pending": 5
      }
    }
  }
}
```

#### `POST /pipeline/start` - Start Pipeline Monitoring
Start background SFTP monitoring.

**Response:**
```json
{
  "message": "Pipeline monitoring started",
  "status": "running",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

#### `POST /pipeline/stop` - Stop Pipeline Monitoring
Stop background SFTP monitoring.

**Response:**
```json
{
  "message": "Pipeline monitoring stopped",
  "status": "stopped",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

#### `POST /pipeline/process-new` - Trigger Manual Processing
Manually trigger processing of new files from SFTP.

**Response:**
```json
{
  "message": "New file processing triggered",
  "status": "processing",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

### File Processing

#### `POST /process/file` - Process Single File
Upload and process a single file.

**Parameters:**
- `file` (form-data): File to upload (PDF, PNG, JPG, JPEG)
- `document_type` (form): Document type for specialized processing (default: "auto")
- `custom_prompt` (form): Custom OCR prompt (optional)
- `priority` (form): Processing priority 1-10 (default: 5)

**Example:**
```bash
curl -X POST "http://localhost:8001/process/file" \
  -F "file=@document.pdf" \
  -F "document_type=invoice" \
  -F "custom_prompt=<image>\nExtract invoice data as markdown"
```

**Response:**
```json
{
  "success": true,
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "filename": "document.pdf",
  "status": "queued",
  "message": "File queued for processing"
}
```

#### `POST /process/batch` - Process Multiple Files
Upload and process multiple files in batch.

**Parameters:**
- `files` (form-data): Multiple files to upload
- `document_type` (form): Document type for all files
- `custom_prompt` (form): Custom OCR prompt (optional)
- `priority` (form): Processing priority 1-10

**Response:**
```json
{
  "success": true,
  "batch_id": "batch-550e8400-e29b-41d4-a716-446655440000",
  "job_ids": [
    "550e8400-e29b-41d4-a716-446655440001",
    "550e8400-e29b-41d4-a716-446655440002"
  ],
  "total_files": 2,
  "message": "Batch of 2 files queued for processing"
}
```

#### `GET /process/job/{job_id}` - Get Job Status
Get status of a specific processing job.

**Response:**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "filename": "document.pdf",
  "status": "completed",
  "created_at": "2024-01-15T10:00:00Z",
  "updated_at": "2024-01-15T10:05:00Z",
  "progress_percent": 100,
  "error_message": null,
  "result_urls": {
    "ocr": "/files/download/ocr/document_ocr.md",
    "json": "/files/download/json/document_extracted.json"
  }
}
```

#### `GET /process/jobs` - List Processing Jobs
List processing jobs with optional filtering.

**Query Parameters:**
- `status` (optional): Filter by status (queued, processing, completed, failed)
- `limit` (optional): Number of results (1-100, default: 50)

**Response:**
```json
{
  "jobs": [
    {
      "job_id": "550e8400-e29b-41d4-a716-446655440000",
      "filename": "document.pdf",
      "status": "completed",
      "created_at": "2024-01-15T10:00:00Z",
      "updated_at": "2024-01-15T10:05:00Z",
      "progress_percent": 100
    }
  ],
  "total": 1,
  "filtered_by_status": "completed"
}
```

### File Management

#### `GET /files/statistics` - Get File Statistics
Get comprehensive file processing statistics.

**Response:**
```json
{
  "total_files": 150,
  "completed": 140,
  "failed": 5,
  "pending": 3,
  "processing": 2,
  "average_processing_time_minutes": 2.5,
  "success_rate_percent": 93.33
}
```

#### `GET /files/processed` - List Processed Files
List processed files with pagination and filtering.

**Query Parameters:**
- `status` (optional): Filter by processing status
- `limit` (optional): Number of results (1-100, default: 50)
- `offset` (optional): Pagination offset (default: 0)

**Response:**
```json
{
  "files": [
    {
      "filename": "document.pdf",
      "remote_path": "/rajesh/document.pdf",
      "file_hash": "abc123...",
      "file_size": 1024000,
      "status": "completed",
      "created_at": "2024-01-15T10:00:00Z",
      "updated_at": "2024-01-15T10:05:00Z",
      "attempts": 1,
      "error_message": null,
      "ocr_output_path": "/path/to/ocr/output.md",
      "json_output_path": "/path/to/json/output.json"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0,
  "filtered_by_status": "completed"
}
```

#### `GET /files/download/{file_type}/{filename}` - Download Processed Files
Download OCR or JSON output files.

**Parameters:**
- `file_type`: "ocr" or "json"
- `filename`: Name of the file to download

**Example:**
```bash
curl -O "http://localhost:8001/files/download/ocr/document_ocr.md"
curl -O "http://localhost:8001/files/download/json/document_extracted.json"
```

### Configuration

#### `GET /config` - Get Pipeline Configuration
Get current pipeline configuration.

**Response:**
```json
{
  "max_concurrent_files": 5,
  "polling_interval_minutes": 5,
  "supported_extensions": [".pdf", ".png", ".jpg", ".jpeg"],
  "auto_retry_failed": true,
  "max_retries": 3
}
```

#### `PUT /config` - Update Pipeline Configuration
Update pipeline configuration (requires restart).

**Request Body:**
```json
{
  "max_concurrent_files": 10,
  "polling_interval_minutes": 3,
  "supported_extensions": [".pdf", ".png", ".jpg", ".jpeg"],
  "auto_retry_failed": true,
  "max_retries": 5
}
```

**Response:**
```json
{
  "message": "Configuration updated (restart required to take effect)",
  "config": {
    "max_concurrent_files": 10,
    "polling_interval_minutes": 3,
    "supported_extensions": [".pdf", ".png", ".jpg", ".jpeg"],
    "auto_retry_failed": true,
    "max_retries": 5
  },
  "timestamp": "2024-01-15T10:30:00Z"
}
```

### Monitoring

#### `GET /monitor/dashboard` - Get Dashboard Data
Get comprehensive monitoring dashboard data.

**Response:**
```json
{
  "statistics": {
    "total_files": 150,
    "status_counts": {
      "completed": 140,
      "failed": 5,
      "pending": 5
    },
    "recent_files_24h": 25,
    "processing_time": {
      "average_minutes": 2.5,
      "min_minutes": 0.5,
      "max_minutes": 10.0
    }
  },
  "system_status": {
    "ocr_api": {
      "status": "healthy",
      "response_time_ms": 150
    },
    "gemini_api": {
      "status": "healthy",
      "response_time_ms": 500
    },
    "disk_usage": {
      "total_gb": 100.0,
      "used_gb": 45.2,
      "free_gb": 54.8,
      "usage_percent": 45.2
    }
  },
  "timestamp": "2024-01-15T10:30:00Z"
}
```

### Maintenance

#### `DELETE /files/cleanup` - Clean Up Old Files
Clean up old temporary and processed files.

**Query Parameters:**
- `days_old` (optional): Delete files older than this many days (default: 7)

**Response:**
```json
{
  "message": "Cleaned up 15 old files",
  "cutoff_date": "2024-01-08T10:30:00Z",
  "deleted_count": 15
}
```

#### `POST /files/retry-failed` - Retry Failed Files
Retry processing of failed files.

**Query Parameters:**
- `max_attempts` (optional): Maximum retry attempts (1-10, default: 3)

**Response:**
```json
{
  "message": "Retry triggered for 3 failed files",
  "retry_count": 3,
  "timestamp": "2024-01-15T10:30:00Z"
}
```

## 🔧 Error Handling

The API uses standard HTTP status codes and returns detailed error information:

### Common Status Codes

- `200` - Success
- `400` - Bad Request (invalid parameters)
- `401` - Unauthorized (authentication required)
- `404` - Not Found (resource doesn't exist)
- `422` - Unprocessable Entity (validation error)
- `500` - Internal Server Error
- `503` - Service Unavailable (pipeline not initialized)

### Error Response Format

```json
{
  "detail": "Error description",
  "error_code": "SPECIFIC_ERROR_CODE",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

## 📊 Usage Examples

### Python Client Example

```python
import requests
import json

class DocumentPipelineClient:
    def __init__(self, base_url="http://localhost:8001", token=None):
        self.base_url = base_url
        self.headers = {}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
    
    def upload_file(self, file_path, document_type="auto"):
        """Upload and process a file"""
        with open(file_path, 'rb') as f:
            files = {'file': f}
            data = {'document_type': document_type}
            
            response = requests.post(
                f"{self.base_url}/process/file",
                files=files,
                data=data,
                headers=self.headers
            )
            return response.json()
    
    def get_job_status(self, job_id):
        """Get job processing status"""
        response = requests.get(
            f"{self.base_url}/process/job/{job_id}",
            headers=self.headers
        )
        return response.json()
    
    def download_result(self, file_type, filename, output_path):
        """Download processed file"""
        response = requests.get(
            f"{self.base_url}/files/download/{file_type}/{filename}",
            headers=self.headers
        )
        
        with open(output_path, 'wb') as f:
            f.write(response.content)
    
    def get_statistics(self):
        """Get processing statistics"""
        response = requests.get(
            f"{self.base_url}/files/statistics",
            headers=self.headers
        )
        return response.json()

# Usage
client = DocumentPipelineClient()

# Upload file
result = client.upload_file("document.pdf", "invoice")
job_id = result["job_id"]

# Check status
status = client.get_job_status(job_id)
print(f"Status: {status['status']}")

# Download results when complete
if status["status"] == "completed":
    client.download_result("json", "document_extracted.json", "output.json")
```

### JavaScript/Node.js Example

```javascript
const axios = require('axios');
const FormData = require('form-data');
const fs = require('fs');

class DocumentPipelineClient {
    constructor(baseUrl = 'http://localhost:8001', token = null) {
        this.baseUrl = baseUrl;
        this.headers = {};
        if (token) {
            this.headers.Authorization = `Bearer ${token}`;
        }
    }
    
    async uploadFile(filePath, documentType = 'auto') {
        const form = new FormData();
        form.append('file', fs.createReadStream(filePath));
        form.append('document_type', documentType);
        
        const response = await axios.post(
            `${this.baseUrl}/process/file`,
            form,
            {
                headers: {
                    ...this.headers,
                    ...form.getHeaders()
                }
            }
        );
        
        return response.data;
    }
    
    async getJobStatus(jobId) {
        const response = await axios.get(
            `${this.baseUrl}/process/job/${jobId}`,
            { headers: this.headers }
        );
        
        return response.data;
    }
    
    async downloadResult(fileType, filename, outputPath) {
        const response = await axios.get(
            `${this.baseUrl}/files/download/${fileType}/${filename}`,
            {
                headers: this.headers,
                responseType: 'stream'
            }
        );
        
        const writer = fs.createWriteStream(outputPath);
        response.data.pipe(writer);
        
        return new Promise((resolve, reject) => {
            writer.on('finish', resolve);
            writer.on('error', reject);
        });
    }
}

// Usage
const client = new DocumentPipelineClient();

async function processDocument() {
    try {
        // Upload file
        const result = await client.uploadFile('document.pdf', 'invoice');
        console.log('Job ID:', result.job_id);
        
        // Poll for completion
        let status;
        do {
            await new Promise(resolve => setTimeout(resolve, 5000)); // Wait 5 seconds
            status = await client.getJobStatus(result.job_id);
            console.log('Status:', status.status);
        } while (status.status === 'processing' || status.status === 'queued');
        
        // Download results
        if (status.status === 'completed') {
            await client.downloadResult('json', 'document_extracted.json', 'output.json');
            console.log('Results downloaded successfully');
        }
        
    } catch (error) {
        console.error('Error:', error.response?.data || error.message);
    }
}

processDocument();
```

### cURL Examples

```bash
# Upload a file
curl -X POST "http://localhost:8001/process/file" \
  -F "file=@document.pdf" \
  -F "document_type=invoice"

# Check job status
curl "http://localhost:8001/process/job/550e8400-e29b-41d4-a716-446655440000"

# Get pipeline status
curl "http://localhost:8001/pipeline/status"

# Download processed file
curl -O "http://localhost:8001/files/download/json/document_extracted.json"

# Get statistics
curl "http://localhost:8001/files/statistics"

# Trigger manual processing
curl -X POST "http://localhost:8001/pipeline/process-new"

# Clean up old files
curl -X DELETE "http://localhost:8001/files/cleanup?days_old=7"
```

## 🚀 Deployment

### Production Configuration

```python
# api_server.py production settings
app = FastAPI(
    title="Document Processing Pipeline API",
    description="Production OCR processing service",
    version="1.0.0",
    docs_url=None,  # Disable in production
    redoc_url=None  # Disable in production
)

# Add proper authentication
def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if not credentials:
        raise HTTPException(status_code=401, detail="Authentication required")
    
    # Implement JWT validation
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=["HS256"])
        return payload
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")
```

### Docker Deployment

```dockerfile
FROM python:3.9-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./
COPY config.yaml ./

EXPOSE 8001

CMD ["python", "api_server.py", "--host", "0.0.0.0", "--port", "8001"]
```

### Nginx Reverse Proxy

```nginx
server {
    listen 80;
    server_name api.yourdomain.com;
    
    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Handle large file uploads
        client_max_body_size 100M;
        proxy_read_timeout 300s;
        proxy_connect_timeout 75s;
    }
}
```

## 📝 Development

### Running in Development Mode

```bash
# Start with auto-reload
python api_server.py --reload --log-level debug

# Run tests
python -m pytest tests/

# Generate OpenAPI client
openapi-generator generate -i http://localhost:8001/openapi.json -g python -o client/
```

### Adding New Endpoints

```python
@app.post("/custom/endpoint", tags=["Custom"])
async def custom_endpoint(
    data: CustomModel,
    user=Depends(get_current_user)
):
    """Custom endpoint documentation"""
    try:
        # Implementation
        return {"result": "success"}
    except Exception as e:
        logger.error(f"Custom endpoint error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
```

This comprehensive API provides full control over the document processing pipeline with robust error handling, monitoring, and maintenance capabilities.