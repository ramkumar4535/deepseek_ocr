# Automated Document Processing Pipeline

A comprehensive document processing pipeline that monitors SFTP folders, processes documents using DeepSeek OCR, and extracts structured JSON using Google Gemini Flash 2.5.

## 🚀 Features

- **SFTP Monitoring**: Continuous monitoring of remote folders with file tracking
- **Concurrent Processing**: Process multiple files simultaneously with thread-safe operations
- **Two-Stage Processing**:
  - Stage 1: DeepSeek OCR (PDF/Images → Markdown)
  - Stage 2: Google Gemini Flash 2.5 (Markdown → Structured JSON)
- **Robust Error Handling**: Retry logic, individual file failure isolation
- **File Tracking**: SQLite database to prevent reprocessing
- **Comprehensive Logging**: Detailed logging for monitoring and debugging

## 📋 Prerequisites

### Hardware Requirements
- **NVIDIA GPU** with CUDA 11.8+ support (for DeepSeek OCR)
- **GPU Memory**: Minimum 12GB VRAM (for DeepSeek OCR model)
- **System RAM**: Minimum 16GB (recommended: 32GB+)
- **Storage**: 10GB+ free space for processing and outputs

### Software Requirements
- **Python 3.8+**
- **DeepSeek OCR API** running (see existing Docker setup)
- **Google Gemini API** access
- **SFTP Server** access

## 🛠️ Installation

### 1. Install Dependencies

```bash
# Install Python dependencies
pip install -r requirements.txt

# Ensure DeepSeek OCR is running (use existing Docker setup)
docker-compose up -d deepseek-ocr
```

### 2. Configure the Pipeline

Copy and edit the configuration file:

```bash
cp config.yaml config_production.yaml
nano config_production.yaml
```

**Required Configuration:**

```yaml
# SFTP Configuration
sftp:
  host: "your-sftp-server.com"
  username: "your-username"
  password: "your-password"  # Or use private_key_path
  remote_folder: "/rajesh/"

# Google Gemini Configuration
gemini:
  api_key: "your-gemini-api-key"

# DeepSeek OCR Configuration (should match your Docker setup)
deepseek_ocr:
  api_base_url: "http://localhost:8000"
```

### 3. Test the Setup

```bash
# Test API connections and configuration
python document_pipeline.py --mode status --config config_production.yaml

# Process files once (test run)
python document_pipeline.py --mode process-once --config config_production.yaml
```

## 🚀 Usage

### Option 1: FastAPI Server (Recommended)

Start the REST API server for full control and monitoring:

```bash
# Start API server
python api_server.py --host 0.0.0.0 --port 8001

# Or start all services at once
python start_services.py --all
```

**API Access:**
- **API Server**: http://localhost:8001
- **Interactive Docs**: http://localhost:8001/docs
- **Monitoring Dashboard**: http://localhost:5000

**Key API Features:**
- Upload and process files via REST API
- Real-time job status tracking
- Pipeline management and control
- File download and statistics
- Background processing with progress tracking

### Option 2: Command Line Interface

#### Continuous Monitoring Mode

Run the pipeline in continuous monitoring mode (recommended for production):

```bash
python document_pipeline.py --mode monitor --config config_production.yaml
```

This will:
- Monitor the SFTP folder every 5 minutes (configurable)
- Process new files automatically
- Retry failed files
- Log all activities

#### One-Time Processing

Process files once and exit:

```bash
python document_pipeline.py --mode process-once --config config_production.yaml
```

#### Check Status

Get current pipeline status and statistics:

```bash
python document_pipeline.py --mode status --config config_production.yaml
```

### Option 3: Service Manager

Use the service manager to start multiple components:

```bash
# Start all services
python start_services.py --all

# Start only API server
python start_services.py --api

# Start API and dashboard
python start_services.py --api --dashboard

# Start with custom ports
python start_services.py --api --api-port 8080 --dashboard --dashboard-port 3000
```

## 📁 File Organization

The pipeline creates the following directory structure:

```
./
├── config.yaml                 # Configuration file
├── processed_files.db          # SQLite database for file tracking
├── pipeline.log               # Main log file
├── temp_downloads/            # Temporary SFTP downloads
└── processed_output/          # Processing results
    ├── ocr_output/           # Stage 1: Markdown files from OCR
    └── json_output/          # Stage 2: JSON files from Gemini
```

## 🔧 Configuration Options

### SFTP Settings

```yaml
sftp:
  host: "sftp.example.com"
  port: 22
  username: "user"
  password: "pass"                    # Option 1: Password auth
  # private_key_path: "/path/to/key"  # Option 2: Key-based auth
  remote_folder: "/rajesh/"
  polling_interval_minutes: 5
  connection_timeout: 30
  max_retries: 3
```

### Processing Settings

```yaml
processing:
  max_concurrent_files: 5              # Number of files to process simultaneously
  supported_extensions: [".pdf", ".png", ".jpg", ".jpeg"]
  output_folder: "./processed_output/"

error_handling:
  max_file_retries: 3                  # Retry failed files up to 3 times
  retry_delay_minutes: 10              # Wait 10 minutes between retries
  continue_on_error: true              # Continue processing other files if one fails
```

### API Settings

```yaml
deepseek_ocr:
  api_base_url: "http://localhost:8000"
  timeout_seconds: 300
  max_retries: 3
  model_config:
    prompt: '<image>\n<|grounding|>Convert the document to markdown.'

gemini:
  api_key: "your-api-key"
  model: "gemini-2.0-flash-exp"
  timeout_seconds: 60
  max_retries: 3
  temperature: 0.1
```

## 📊 Monitoring and Logging

### Log Files

- **`pipeline.log`**: Main application log with all processing activities
- **`failed_files.log`**: List of files that failed processing (if enabled)

### Database Tracking

The pipeline uses SQLite to track processed files:

```sql
-- View processed files
SELECT filename, status, created_at, attempts FROM processed_files;

-- View failed files
SELECT filename, error_message, attempts FROM processed_files WHERE status = 'failed';

-- View processing statistics
SELECT status, COUNT(*) as count FROM processed_files GROUP BY status;
```

### Status Monitoring

Get real-time status:

```bash
# Check pipeline status
python document_pipeline.py --mode status

# Monitor logs in real-time
tail -f pipeline.log

# Check specific file processing
grep "filename.pdf" pipeline.log
```

## 🔄 Processing Flow

1. **SFTP Monitoring**: Scan `/rajesh/` folder for new files
2. **File Detection**: Check if files are new (using hash comparison)
3. **Download**: Download new files to temporary local storage
4. **Stage 1 - OCR**: Process with DeepSeek OCR → Markdown
5. **Stage 2 - JSON**: Process Markdown with Gemini → Structured JSON
6. **Storage**: Save results to output directories
7. **Cleanup**: Remove temporary files, update tracking database
8. **Retry**: Retry failed files in subsequent cycles

## 🛡️ Security Considerations

### Credential Management

- **Never commit credentials to version control**
- Use environment variables for sensitive data:

```bash
export SFTP_PASSWORD="your-password"
export GEMINI_API_KEY="your-api-key"
```

- Consider using SSH key-based authentication for SFTP

### File Security

- Temporary files are automatically cleaned up
- Use secure SFTP connections (SSH)
- Validate file types and sizes before processing

### API Security

- Use HTTPS for all API calls
- Implement rate limiting if needed
- Monitor API usage and costs

## 🚨 Troubleshooting

### Common Issues

#### 1. SFTP Connection Failures

```bash
# Test SFTP connection manually
sftp user@your-sftp-server.com

# Check configuration
python -c "
from document_pipeline import ConfigManager
config = ConfigManager('config.yaml')
print(f'SFTP Host: {config.get(\"sftp.host\")}')
print(f'Username: {config.get(\"sftp.username\")}')
"
```

#### 2. DeepSeek OCR API Issues

```bash
# Test OCR API
curl http://localhost:8000/health

# Check Docker container
docker-compose logs deepseek-ocr

# Restart if needed
docker-compose restart deepseek-ocr
```

#### 3. Gemini API Issues

```bash
# Test API key
python -c "
import google.generativeai as genai
genai.configure(api_key='your-api-key')
model = genai.GenerativeModel('gemini-2.0-flash-exp')
response = model.generate_content('Hello')
print(response.text)
"
```

#### 4. File Processing Failures

```bash
# Check failed files in database
sqlite3 processed_files.db "SELECT * FROM processed_files WHERE status='failed';"

# Reset file status for retry
sqlite3 processed_files.db "UPDATE processed_files SET status='pending', attempts=0 WHERE filename='problem_file.pdf';"
```

### Debug Mode

Run with debug logging:

```bash
python document_pipeline.py --mode monitor --log-level DEBUG
```

## 📈 Performance Tuning

### Concurrent Processing

Adjust based on your system resources:

```yaml
processing:
  max_concurrent_files: 10  # Increase for more powerful systems

deepseek_ocr:
  timeout_seconds: 600      # Increase for large files

gemini:
  timeout_seconds: 120      # Increase for complex documents
```

### Memory Management

For systems with limited memory:

```yaml
processing:
  max_concurrent_files: 2   # Reduce concurrent processing

file_tracking:
  cleanup_temp_files: true  # Ensure cleanup is enabled
```

## 🔄 Production Deployment

### Systemd Service (Linux)

Create `/etc/systemd/system/document-pipeline.service`:

```ini
[Unit]
Description=Document Processing Pipeline
After=network.target

[Service]
Type=simple
User=your-user
WorkingDirectory=/path/to/pipeline
ExecStart=/usr/bin/python3 document_pipeline.py --mode monitor --config config_production.yaml
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
sudo systemctl enable document-pipeline
sudo systemctl start document-pipeline
sudo systemctl status document-pipeline
```

### Docker Deployment

Create `Dockerfile.pipeline`:

```dockerfile
FROM python:3.9-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./
COPY config.yaml ./

CMD ["python", "document_pipeline.py", "--mode", "monitor"]
```

### Monitoring and Alerts

Set up log monitoring and alerts for production:

```bash
# Monitor for errors
tail -f pipeline.log | grep -i error

# Set up log rotation
logrotate -f /etc/logrotate.d/document-pipeline
```

## 📝 REST API Integration

The pipeline includes a comprehensive FastAPI server (`api_server.py`) that provides:

### 🔌 API Endpoints

| Category | Endpoint | Description |
|----------|----------|-------------|
| **Health** | `GET /health` | System health check |
| **Pipeline** | `GET /pipeline/status` | Pipeline status and statistics |
| **Pipeline** | `POST /pipeline/start` | Start background monitoring |
| **Processing** | `POST /process/file` | Upload and process single file |
| **Processing** | `POST /process/batch` | Process multiple files |
| **Processing** | `GET /process/job/{job_id}` | Get job status |
| **Files** | `GET /files/statistics` | Processing statistics |
| **Files** | `GET /files/download/{type}/{filename}` | Download results |
| **Config** | `GET /config` | Get configuration |
| **Monitor** | `GET /monitor/dashboard` | Dashboard data |

### 📊 API Usage Examples

**Upload and Process File:**
```bash
curl -X POST "http://localhost:8001/process/file" \
  -F "file=@document.pdf" \
  -F "document_type=invoice"
```

**Check Job Status:**
```bash
curl "http://localhost:8001/process/job/{job_id}"
```

**Get Pipeline Statistics:**
```bash
curl "http://localhost:8001/files/statistics"
```

**Download Results:**
```bash
curl -O "http://localhost:8001/files/download/json/document_extracted.json"
```

### 🐍 Python Client Example

```python
import requests

# Upload file
with open('document.pdf', 'rb') as f:
    response = requests.post(
        'http://localhost:8001/process/file',
        files={'file': f},
        data={'document_type': 'invoice'}
    )
    job_id = response.json()['job_id']

# Check status
status = requests.get(f'http://localhost:8001/process/job/{job_id}').json()
print(f"Status: {status['status']}")

# Download results when complete
if status['status'] == 'completed':
    result = requests.get(status['result_urls']['json'])
    with open('output.json', 'wb') as f:
        f.write(result.content)
```

For complete API documentation, see [API_DOCUMENTATION.md](API_DOCUMENTATION.md)

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Add tests for new functionality
4. Submit a pull request

## 📄 License

This project follows the same license as the DeepSeek-OCR project.

## 🆘 Support

For issues and questions:

1. Check the troubleshooting section
2. Review log files for error details
3. Test individual components (SFTP, OCR API, Gemini API)
4. Create an issue with detailed error information