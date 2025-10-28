# Document Processing Pipeline - Deployment Guide

This guide provides step-by-step instructions for deploying the automated document processing pipeline in production environments.

## 🚀 Quick Start Deployment

### 1. Prerequisites Check

Ensure you have:
- **Python 3.8+** installed
- **DeepSeek OCR Docker environment** running
- **Google Gemini API key** from Google AI Studio
- **SFTP server access** with credentials
- **NVIDIA GPU** with CUDA support (for DeepSeek OCR)

### 2. Initial Setup

```bash
# Clone or download the pipeline files
cd /path/to/pipeline

# Install dependencies
pip install -r requirements.txt

# Run setup script
python setup_pipeline.py
```

The setup script will:
- Check dependencies
- Create configuration files
- Test connections
- Initialize the database
- Run validation tests

### 3. Configuration

Edit `config.yaml` with your credentials:

```yaml
# Essential configuration
sftp:
  host: "your-sftp-server.com"
  username: "your-username"
  password: "your-password"
  remote_folder: "/rajesh/"

gemini:
  api_key: "your-gemini-api-key"

deepseek_ocr:
  api_base_url: "http://localhost:8000"
```

### 4. Start the Pipeline

```bash
# Test run (process once and exit)
python document_pipeline.py --mode process-once

# Production run (continuous monitoring)
python document_pipeline.py --mode monitor
```

## 🏗️ Production Deployment

### Option 1: Systemd Service (Linux)

Create service file `/etc/systemd/system/document-pipeline.service`:

```ini
[Unit]
Description=Document Processing Pipeline
After=network.target docker.service
Requires=docker.service

[Service]
Type=simple
User=pipeline
Group=pipeline
WorkingDirectory=/opt/document-pipeline
Environment=PYTHONPATH=/opt/document-pipeline
ExecStart=/usr/bin/python3 document_pipeline.py --mode monitor --config config.yaml
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

# Security settings
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/document-pipeline

[Install]
WantedBy=multi-user.target
```

Deploy and start:

```bash
# Create user and directories
sudo useradd -r -s /bin/false pipeline
sudo mkdir -p /opt/document-pipeline
sudo chown pipeline:pipeline /opt/document-pipeline

# Copy files
sudo cp -r * /opt/document-pipeline/
sudo chown -R pipeline:pipeline /opt/document-pipeline

# Install and start service
sudo systemctl daemon-reload
sudo systemctl enable document-pipeline
sudo systemctl start document-pipeline

# Check status
sudo systemctl status document-pipeline
sudo journalctl -u document-pipeline -f
```

### Option 2: Docker Deployment

Create `Dockerfile.pipeline`:

```dockerfile
FROM python:3.9-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create app directory
WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY *.py ./
COPY config.yaml ./

# Create directories
RUN mkdir -p temp_downloads processed_output/ocr_output processed_output/json_output

# Create non-root user
RUN useradd -r -u 1001 pipeline
RUN chown -R pipeline:pipeline /app
USER pipeline

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "from document_pipeline import DocumentProcessor; DocumentProcessor().get_processing_status()" || exit 1

# Run the pipeline
CMD ["python", "document_pipeline.py", "--mode", "monitor"]
```

Create `docker-compose.pipeline.yml`:

```yaml
version: '3.8'

services:
  document-pipeline:
    build:
      context: .
      dockerfile: Dockerfile.pipeline
    container_name: document-pipeline
    restart: unless-stopped
    volumes:
      - ./config.yaml:/app/config.yaml:ro
      - ./processed_output:/app/processed_output
      - ./temp_downloads:/app/temp_downloads
      - ./processed_files.db:/app/processed_files.db
      - ./pipeline.log:/app/pipeline.log
    environment:
      - PYTHONUNBUFFERED=1
    depends_on:
      - deepseek-ocr
    networks:
      - pipeline-network
    logging:
      driver: "json-file"
      options:
        max-size: "100m"
        max-file: "5"

  # Include your existing DeepSeek OCR service
  deepseek-ocr:
    # ... your existing DeepSeek OCR configuration

  # Optional: Monitoring dashboard
  pipeline-dashboard:
    build:
      context: .
      dockerfile: Dockerfile.pipeline
    container_name: pipeline-dashboard
    restart: unless-stopped
    ports:
      - "5000:5000"
    volumes:
      - ./config.yaml:/app/config.yaml:ro
      - ./processed_files.db:/app/processed_files.db:ro
    command: ["python", "monitor_dashboard.py", "--mode", "web", "--host", "0.0.0.0"]
    depends_on:
      - document-pipeline
    networks:
      - pipeline-network

networks:
  pipeline-network:
    driver: bridge
```

Deploy with Docker:

```bash
# Build and start
docker-compose -f docker-compose.pipeline.yml up -d

# Check logs
docker-compose -f docker-compose.pipeline.yml logs -f document-pipeline

# Access dashboard
open http://localhost:5000
```

### Option 3: Kubernetes Deployment

Create `k8s-deployment.yaml`:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: document-pipeline
  labels:
    app: document-pipeline
spec:
  replicas: 1
  selector:
    matchLabels:
      app: document-pipeline
  template:
    metadata:
      labels:
        app: document-pipeline
    spec:
      containers:
      - name: pipeline
        image: document-pipeline:latest
        resources:
          requests:
            memory: "1Gi"
            cpu: "500m"
          limits:
            memory: "2Gi"
            cpu: "1000m"
        env:
        - name: PYTHONUNBUFFERED
          value: "1"
        volumeMounts:
        - name: config
          mountPath: /app/config.yaml
          subPath: config.yaml
        - name: data
          mountPath: /app/processed_output
        - name: database
          mountPath: /app/processed_files.db
          subPath: processed_files.db
        livenessProbe:
          exec:
            command:
            - python
            - -c
            - "from document_pipeline import DocumentProcessor; DocumentProcessor().get_processing_status()"
          initialDelaySeconds: 30
          periodSeconds: 60
      volumes:
      - name: config
        configMap:
          name: pipeline-config
      - name: data
        persistentVolumeClaim:
          claimName: pipeline-data
      - name: database
        persistentVolumeClaim:
          claimName: pipeline-database

---
apiVersion: v1
kind: ConfigMap
metadata:
  name: pipeline-config
data:
  config.yaml: |
    # Your configuration here
    
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: pipeline-data
spec:
  accessModes:
    - ReadWriteOnce
  resources:
    requests:
      storage: 10Gi

---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: pipeline-database
spec:
  accessModes:
    - ReadWriteOnce
  resources:
    requests:
      storage: 1Gi
```

Deploy to Kubernetes:

```bash
# Apply configuration
kubectl apply -f k8s-deployment.yaml

# Check status
kubectl get pods -l app=document-pipeline
kubectl logs -l app=document-pipeline -f
```

## 🔧 Configuration Management

### Environment Variables

For sensitive configuration, use environment variables:

```bash
# Set environment variables
export SFTP_PASSWORD="your-password"
export GEMINI_API_KEY="your-api-key"

# Update config.yaml to use environment variables
sftp:
  password: "${SFTP_PASSWORD}"
gemini:
  api_key: "${GEMINI_API_KEY}"
```

### Configuration Validation

```bash
# Validate configuration
python -c "
from document_pipeline import ConfigManager
config = ConfigManager('config.yaml')
print('Configuration is valid')
"

# Test connections
python document_pipeline.py --mode status
```

## 📊 Monitoring and Logging

### Log Management

Configure log rotation in `/etc/logrotate.d/document-pipeline`:

```
/opt/document-pipeline/pipeline.log {
    daily
    rotate 30
    compress
    delaycompress
    missingok
    notifempty
    create 644 pipeline pipeline
    postrotate
        systemctl reload document-pipeline
    endscript
}
```

### Monitoring Dashboard

Start the web dashboard:

```bash
# Standalone
python monitor_dashboard.py --mode web --host 0.0.0.0 --port 5000

# With systemd
sudo systemctl enable pipeline-dashboard
sudo systemctl start pipeline-dashboard
```

Access at `http://your-server:5000`

### Alerting

Set up log monitoring with tools like:

- **Prometheus + Grafana**: For metrics and dashboards
- **ELK Stack**: For log analysis
- **Nagios/Zabbix**: For system monitoring

Example Prometheus metrics endpoint:

```python
# Add to monitor_dashboard.py
@app.route('/metrics')
def metrics():
    stats = monitor.get_statistics()
    metrics_text = f"""
# HELP pipeline_total_files Total number of files processed
# TYPE pipeline_total_files counter
pipeline_total_files {stats['total_files']}

# HELP pipeline_completed_files Number of successfully processed files
# TYPE pipeline_completed_files counter
pipeline_completed_files {stats['status_counts'].get('completed', 0)}

# HELP pipeline_failed_files Number of failed files
# TYPE pipeline_failed_files counter
pipeline_failed_files {stats['status_counts'].get('failed', 0)}
"""
    return metrics_text, 200, {'Content-Type': 'text/plain'}
```

## 🔒 Security Hardening

### File Permissions

```bash
# Set secure permissions
chmod 600 config.yaml
chmod 700 temp_downloads/
chmod 755 processed_output/
chown -R pipeline:pipeline /opt/document-pipeline
```

### Network Security

```bash
# Firewall rules (UFW example)
sudo ufw allow from 10.0.0.0/8 to any port 5000  # Dashboard access
sudo ufw allow out 22                              # SFTP access
sudo ufw allow out 443                             # HTTPS API calls
```

### SSL/TLS Configuration

For the dashboard, use a reverse proxy with SSL:

```nginx
# /etc/nginx/sites-available/pipeline-dashboard
server {
    listen 443 ssl;
    server_name pipeline.yourdomain.com;
    
    ssl_certificate /path/to/certificate.crt;
    ssl_certificate_key /path/to/private.key;
    
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### Secrets Management

Use tools like:
- **HashiCorp Vault**: For secret management
- **AWS Secrets Manager**: For AWS deployments
- **Kubernetes Secrets**: For K8s deployments

## 🚨 Troubleshooting

### Common Issues

#### 1. Pipeline Not Starting

```bash
# Check logs
sudo journalctl -u document-pipeline -n 50

# Check configuration
python -c "from document_pipeline import ConfigManager; ConfigManager('config.yaml')"

# Check dependencies
python test_pipeline.py --test all
```

#### 2. SFTP Connection Issues

```bash
# Test SFTP manually
sftp user@your-sftp-server.com

# Check network connectivity
telnet your-sftp-server.com 22

# Verify credentials
python -c "
import paramiko
ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('host', username='user', password='pass')
print('Connection successful')
"
```

#### 3. OCR API Issues

```bash
# Check DeepSeek OCR container
docker-compose logs deepseek-ocr

# Test API directly
curl http://localhost:8000/health

# Restart if needed
docker-compose restart deepseek-ocr
```

#### 4. High Memory Usage

```bash
# Monitor memory usage
htop

# Reduce concurrent processing
# Edit config.yaml:
processing:
  max_concurrent_files: 2

# Restart pipeline
sudo systemctl restart document-pipeline
```

### Performance Tuning

#### For High-Volume Processing

```yaml
processing:
  max_concurrent_files: 10

deepseek_ocr:
  timeout_seconds: 600

gemini:
  timeout_seconds: 120
  max_retries: 5

performance:
  connection_pool_size: 20
  enable_compression: true
```

#### For Resource-Constrained Systems

```yaml
processing:
  max_concurrent_files: 2

file_tracking:
  cleanup_temp_files: true

logging:
  level: "WARNING"
  max_log_size_mb: 50
```

## 📈 Scaling

### Horizontal Scaling

Deploy multiple pipeline instances:

```yaml
# docker-compose.scale.yml
version: '3.8'

services:
  document-pipeline-1:
    extends:
      file: docker-compose.pipeline.yml
      service: document-pipeline
    environment:
      - INSTANCE_ID=1

  document-pipeline-2:
    extends:
      file: docker-compose.pipeline.yml
      service: document-pipeline
    environment:
      - INSTANCE_ID=2
```

### Load Balancing

Use a shared database and coordinate processing:

```python
# Add to document_pipeline.py
def get_instance_id():
    return os.environ.get('INSTANCE_ID', '1')

def claim_file_for_processing(filename):
    # Implement file locking mechanism
    pass
```

## 🔄 Backup and Recovery

### Database Backup

```bash
# Backup SQLite database
cp processed_files.db processed_files_backup_$(date +%Y%m%d).db

# Automated backup script
#!/bin/bash
BACKUP_DIR="/opt/backups/pipeline"
mkdir -p $BACKUP_DIR
cp /opt/document-pipeline/processed_files.db $BACKUP_DIR/processed_files_$(date +%Y%m%d_%H%M%S).db
find $BACKUP_DIR -name "processed_files_*.db" -mtime +30 -delete
```

### Configuration Backup

```bash
# Backup configuration
tar -czf pipeline_config_$(date +%Y%m%d).tar.gz config.yaml *.py
```

### Disaster Recovery

1. **Backup Strategy**: Daily database backups, weekly full backups
2. **Recovery Plan**: Document recovery procedures
3. **Testing**: Regular recovery testing

## 📋 Maintenance

### Regular Tasks

```bash
# Weekly maintenance script
#!/bin/bash

# Clean up old temporary files
find /opt/document-pipeline/temp_downloads -type f -mtime +7 -delete

# Rotate logs
logrotate -f /etc/logrotate.d/document-pipeline

# Update statistics
python -c "
from document_pipeline import PipelineMonitor
monitor = PipelineMonitor()
stats = monitor.get_statistics()
print(f'Total files: {stats[\"total_files\"]}')
print(f'Success rate: {stats[\"status_counts\"].get(\"completed\", 0) / max(stats[\"total_files\"], 1) * 100:.1f}%')
"

# Health check
python document_pipeline.py --mode status
```

### Updates and Upgrades

```bash
# Update pipeline code
git pull origin main

# Install new dependencies
pip install -r requirements.txt

# Run tests
python test_pipeline.py --test all

# Restart service
sudo systemctl restart document-pipeline
```

## 📞 Support and Maintenance

### Health Checks

Implement comprehensive health checks:

```python
def health_check():
    checks = {
        'database': check_database_connection(),
        'ocr_api': check_ocr_api(),
        'gemini_api': check_gemini_api(),
        'sftp': check_sftp_connection(),
        'disk_space': check_disk_space(),
        'memory': check_memory_usage()
    }
    return all(checks.values()), checks
```

### Monitoring Alerts

Set up alerts for:
- Pipeline failures
- API downtime
- High error rates
- Disk space issues
- Memory usage spikes

### Documentation

Maintain documentation for:
- Configuration changes
- Troubleshooting procedures
- Performance tuning
- Backup/recovery procedures

This deployment guide provides a comprehensive foundation for running the document processing pipeline in production environments. Adjust the configurations based on your specific requirements and infrastructure.