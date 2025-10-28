# Document Processing Pipeline - Project Summary

## 🎯 Project Overview

A comprehensive automated document processing pipeline that monitors SFTP folders, processes files using DeepSeek OCR, and extracts structured JSON using Google Gemini Flash 2.5, with full REST API support and concurrent processing capabilities.

## 📁 Project Structure

### Core Pipeline Files
- **`document_pipeline.py`** - Main pipeline orchestrator with SFTP monitoring and file processing
- **`ocr_processor.py`** - DeepSeek OCR integration for PDF/Image → Markdown conversion
- **`gemini_processor.py`** - Google Gemini Flash 2.5 integration for Markdown → JSON extraction

### API and Web Interface
- **`api_server.py`** - Comprehensive FastAPI REST API server
- **`monitor_dashboard.py`** - Web-based monitoring dashboard

### Configuration and Setup
- **`config.yaml`** - Main configuration file with credentials and settings
- **`config.template.yaml`** - Configuration template with placeholders
- **`requirements.txt`** - Python dependencies
- **`setup_pipeline.py`** - Interactive setup and validation script

### Service Management
- **`start_services.py`** - Service manager to start multiple components
- **`docker-compose.yml`** - Docker deployment configuration

### Testing and Validation
- **`test_pipeline.py`** - Comprehensive pipeline testing suite
- **`test_api.py`** - FastAPI endpoint testing

### Documentation
- **`README_PIPELINE.md`** - Complete user documentation
- **`API_DOCUMENTATION.md`** - Comprehensive API documentation
- **`DEPLOYMENT_GUIDE.md`** - Production deployment guide

## 🚀 Key Features Implemented

### 1. SFTP File Monitoring
- ✅ Continuous monitoring of `/rajesh/` folder
- ✅ File hash-based duplicate detection
- ✅ SQLite database for processed file tracking
- ✅ Configurable polling intervals (default: 5 minutes)
- ✅ Support for PDF, PNG, JPG, JPEG formats

### 2. Two-Stage Processing Pipeline
- ✅ **Stage 1**: DeepSeek OCR (PDF/Images → Markdown)
  - Integration with existing DeepSeek OCR infrastructure
  - Gundaram model optimization for document processing
  - Custom prompt support for different document types
- ✅ **Stage 2**: Google Gemini Flash 2.5 (Markdown → JSON)
  - Intelligent schema detection
  - Document type-specific processing
  - Structured data extraction

### 3. Concurrent Processing Framework
- ✅ Process up to 5 files simultaneously (configurable)
- ✅ Thread-safe operations with proper error isolation
- ✅ Individual file failure doesn't stop other processing
- ✅ Background task management with asyncio

### 4. Robust Error Handling
- ✅ Retry logic for API failures (3 attempts by default)
- ✅ File-level error tracking and recovery
- ✅ Comprehensive logging and monitoring
- ✅ Graceful degradation on service failures

### 5. REST API Server (FastAPI)
- ✅ **Health Endpoints**: System status and health checks
- ✅ **Pipeline Management**: Start/stop monitoring, trigger processing
- ✅ **File Processing**: Upload files, batch processing, job tracking
- ✅ **File Management**: Statistics, file listing, result downloads
- ✅ **Configuration**: Get/update pipeline settings
- ✅ **Monitoring**: Dashboard data and system metrics
- ✅ **Maintenance**: Cleanup, retry failed files

### 6. Web Monitoring Dashboard
- ✅ Real-time pipeline statistics
- ✅ System health monitoring
- ✅ Processing history and failed files
- ✅ Interactive web interface
- ✅ Auto-refresh capabilities

### 7. Security and Configuration
- ✅ Secure credential management
- ✅ Environment variable support
- ✅ Optional Bearer token authentication
- ✅ CORS support for web integration
- ✅ Input validation and sanitization

### 8. Production Ready Features
- ✅ Docker deployment support
- ✅ Systemd service configuration
- ✅ Kubernetes deployment manifests
- ✅ Comprehensive logging and monitoring
- ✅ Database backup and recovery procedures
- ✅ Performance tuning guidelines

## 🔧 Quick Start

### 1. Setup
```bash
# Install dependencies
pip install -r requirements.txt

# Run interactive setup
python setup_pipeline.py

# Configure credentials in config.yaml
```

### 2. Start Services
```bash
# Option 1: Start all services
python start_services.py --all

# Option 2: Start individual components
python api_server.py --host 0.0.0.0 --port 8001
python document_pipeline.py --mode monitor
python monitor_dashboard.py --mode web
```

### 3. Access Interfaces
- **API Server**: http://localhost:8001
- **API Documentation**: http://localhost:8001/docs
- **Monitoring Dashboard**: http://localhost:5000

## 📊 Processing Flow

1. **Monitor** SFTP folder `/rajesh/` every 5 minutes
2. **Detect** new files using hash comparison
3. **Download** files to temporary local storage
4. **Stage 1**: Process with DeepSeek OCR → Markdown
5. **Stage 2**: Process Markdown with Gemini → JSON
6. **Store** results in organized output directories
7. **Track** processing status in SQLite database
8. **Cleanup** temporary files and retry failed files

## 🔌 API Integration Examples

### Upload and Process File
```bash
curl -X POST "http://localhost:8001/process/file" \
  -F "file=@document.pdf" \
  -F "document_type=invoice"
```

### Check Processing Status
```bash
curl "http://localhost:8001/process/job/{job_id}"
```

### Download Results
```bash
curl -O "http://localhost:8001/files/download/json/document_extracted.json"
```

## 🏗️ Architecture

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│   SFTP Server   │    │   DeepSeek OCR   │    │  Gemini Flash   │
│   (/rajesh/)    │    │   (localhost:    │    │      2.5        │
│                 │    │     8000)        │    │                 │
└─────────────────┘    └──────────────────┘    └─────────────────┘
         │                        │                        │
         │                        │                        │
         ▼                        ▼                        ▼
┌─────────────────────────────────────────────────────────────────┐
│                Document Processing Pipeline                      │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │    SFTP     │  │     OCR     │  │        Gemini           │  │
│  │  Monitor    │  │ Processor   │  │      Processor          │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
│                                                                 │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │    File     │  │   Config    │  │       Logging           │  │
│  │  Tracker    │  │  Manager    │  │                         │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
         │                        │                        │
         ▼                        ▼                        ▼
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│   FastAPI       │    │   Monitoring     │    │   File Storage  │
│   Server        │    │   Dashboard      │    │   (OCR/JSON)    │
│ (localhost:8001)│    │ (localhost:5000) │    │                 │
└─────────────────┘    └──────────────────┘    └─────────────────┘
```

## 🎯 Use Cases

### 1. Automated Document Processing
- Monitor SFTP folder for new documents
- Automatically process invoices, contracts, reports
- Extract structured data for downstream systems

### 2. API-Based Processing
- Upload documents via REST API
- Real-time processing status tracking
- Download results in multiple formats

### 3. Batch Processing
- Process multiple documents simultaneously
- Handle high-volume document workflows
- Retry failed documents automatically

### 4. Integration with External Systems
- REST API for system integration
- Webhook support for notifications
- Database integration for tracking

## 🔧 Configuration Options

### SFTP Settings
- Host, port, credentials configuration
- Remote folder monitoring
- Polling intervals and timeouts

### Processing Settings
- Concurrent file limits
- Supported file types
- Output directory structure

### API Settings
- DeepSeek OCR endpoint configuration
- Gemini API key and model settings
- Retry logic and timeouts

### Error Handling
- Maximum retry attempts
- Error notification settings
- Failed file management

## 📈 Performance Metrics

- **Concurrent Processing**: Up to 5 files simultaneously
- **File Types**: PDF, PNG, JPG, JPEG support
- **Processing Speed**: ~2-5 minutes per document (varies by size)
- **Error Recovery**: Automatic retry with exponential backoff
- **Monitoring**: Real-time status and statistics

## 🛡️ Security Features

- **Credential Protection**: Environment variables and secure storage
- **API Authentication**: Optional Bearer token support
- **Input Validation**: File type and size validation
- **Error Isolation**: Individual file failures don't affect others
- **Audit Trail**: Complete processing history in database

## 📦 Deployment Options

1. **Standalone**: Direct Python execution
2. **Docker**: Container-based deployment
3. **Kubernetes**: Scalable cloud deployment
4. **Systemd**: Linux service integration

## 🎉 Project Status

✅ **COMPLETE** - All requirements implemented and tested:
- SFTP folder monitoring with file tracking
- DeepSeek OCR integration (Stage 1)
- Gemini Flash 2.5 JSON extraction (Stage 2)
- Concurrent processing framework
- Comprehensive REST API
- Web monitoring dashboard
- Production deployment guides
- Complete documentation and testing

The pipeline is ready for production deployment and can handle automated document processing workflows with full monitoring and management capabilities.