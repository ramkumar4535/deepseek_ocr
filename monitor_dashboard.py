#!/usr/bin/env python3
"""
Simple Monitoring Dashboard for Document Processing Pipeline

This script provides a simple web-based dashboard to monitor the pipeline status,
view processing statistics, and manage the pipeline.
"""

import json
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Any, List

try:
    from flask import Flask, render_template_string, jsonify, request
    FLASK_AVAILABLE = True
except ImportError:
    FLASK_AVAILABLE = False
    print("Flask not available. Install with: pip install flask")

from document_pipeline import ConfigManager, FileTracker, ProcessingStatus


class PipelineMonitor:
    """Pipeline monitoring and statistics"""
    
    def __init__(self, config_path: str = "config.yaml"):
        self.config = ConfigManager(config_path)
        self.file_tracker = FileTracker(self.config.get('file_tracking.database_path', './processed_files.db'))
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get comprehensive pipeline statistics"""
        try:
            with sqlite3.connect(self.file_tracker.db_path) as conn:
                # Overall statistics
                cursor = conn.execute('SELECT COUNT(*) FROM processed_files')
                total_files = cursor.fetchone()[0]
                
                # Status breakdown
                cursor = conn.execute('''
                    SELECT status, COUNT(*) as count 
                    FROM processed_files 
                    GROUP BY status
                ''')
                status_counts = dict(cursor.fetchall())
                
                # Recent activity (last 24 hours)
                yesterday = datetime.now() - timedelta(days=1)
                cursor = conn.execute('''
                    SELECT COUNT(*) FROM processed_files 
                    WHERE created_at > ?
                ''', (yesterday,))
                recent_files = cursor.fetchone()[0]
                
                # Failed files
                cursor = conn.execute('''
                    SELECT filename, error_message, attempts, updated_at
                    FROM processed_files 
                    WHERE status = 'failed'
                    ORDER BY updated_at DESC
                    LIMIT 10
                ''')
                failed_files = [
                    {
                        'filename': row[0],
                        'error_message': row[1],
                        'attempts': row[2],
                        'updated_at': row[3]
                    }
                    for row in cursor.fetchall()
                ]
                
                # Recent successful files
                cursor = conn.execute('''
                    SELECT filename, created_at, updated_at
                    FROM processed_files 
                    WHERE status = 'completed'
                    ORDER BY updated_at DESC
                    LIMIT 10
                ''')
                recent_successful = [
                    {
                        'filename': row[0],
                        'created_at': row[1],
                        'updated_at': row[2]
                    }
                    for row in cursor.fetchall()
                ]
                
                # Processing time statistics
                cursor = conn.execute('''
                    SELECT 
                        AVG(JULIANDAY(updated_at) - JULIANDAY(created_at)) * 24 * 60 as avg_minutes,
                        MIN(JULIANDAY(updated_at) - JULIANDAY(created_at)) * 24 * 60 as min_minutes,
                        MAX(JULIANDAY(updated_at) - JULIANDAY(created_at)) * 24 * 60 as max_minutes
                    FROM processed_files 
                    WHERE status = 'completed'
                ''')
                timing_stats = cursor.fetchone()
                
                return {
                    'total_files': total_files,
                    'status_counts': status_counts,
                    'recent_files_24h': recent_files,
                    'failed_files': failed_files,
                    'recent_successful': recent_successful,
                    'processing_time': {
                        'average_minutes': round(timing_stats[0] or 0, 2),
                        'min_minutes': round(timing_stats[1] or 0, 2),
                        'max_minutes': round(timing_stats[2] or 0, 2)
                    },
                    'last_updated': datetime.now().isoformat()
                }
                
        except Exception as e:
            return {'error': str(e)}
    
    def get_system_status(self) -> Dict[str, Any]:
        """Get system and API status"""
        try:
            # Test OCR API
            import requests
            ocr_url = self.config.get('deepseek_ocr.api_base_url', 'http://localhost:8000')
            
            try:
                response = requests.get(f"{ocr_url}/health", timeout=5)
                ocr_status = {
                    'status': 'healthy' if response.status_code == 200 else 'unhealthy',
                    'response_time_ms': response.elapsed.total_seconds() * 1000,
                    'details': response.json() if response.status_code == 200 else None
                }
            except Exception as e:
                ocr_status = {'status': 'error', 'error': str(e)}
            
            # Test Gemini API
            gemini_key = self.config.get('gemini.api_key')
            if gemini_key and gemini_key != "YOUR_GEMINI_API_KEY":
                try:
                    import google.generativeai as genai
                    genai.configure(api_key=gemini_key)
                    model = genai.GenerativeModel('gemini-2.0-flash-exp')
                    start_time = time.time()
                    response = model.generate_content("Test")
                    response_time = (time.time() - start_time) * 1000
                    
                    gemini_status = {
                        'status': 'healthy' if response.text else 'unhealthy',
                        'response_time_ms': response_time
                    }
                except Exception as e:
                    gemini_status = {'status': 'error', 'error': str(e)}
            else:
                gemini_status = {'status': 'not_configured'}
            
            # Check disk space
            output_dir = Path(self.config.get('processing.output_folder', './processed_output/'))
            if output_dir.exists():
                import shutil
                disk_usage = shutil.disk_usage(output_dir)
                disk_status = {
                    'total_gb': round(disk_usage.total / (1024**3), 2),
                    'used_gb': round(disk_usage.used / (1024**3), 2),
                    'free_gb': round(disk_usage.free / (1024**3), 2),
                    'usage_percent': round((disk_usage.used / disk_usage.total) * 100, 1)
                }
            else:
                disk_status = {'error': 'Output directory not found'}
            
            return {
                'ocr_api': ocr_status,
                'gemini_api': gemini_status,
                'disk_usage': disk_status,
                'configuration': {
                    'max_concurrent_files': self.config.get('processing.max_concurrent_files', 5),
                    'polling_interval_minutes': self.config.get('sftp.polling_interval_minutes', 5),
                    'output_directory': str(output_dir)
                }
            }
            
        except Exception as e:
            return {'error': str(e)}


# Flask Web Dashboard
if FLASK_AVAILABLE:
    app = Flask(__name__)
    monitor = None
    
    DASHBOARD_HTML = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Document Processing Pipeline - Dashboard</title>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            body { font-family: Arial, sans-serif; margin: 0; padding: 20px; background-color: #f5f5f5; }
            .container { max-width: 1200px; margin: 0 auto; }
            .header { background: #2c3e50; color: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; }
            .card { background: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
            .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 20px; }
            .stat { text-align: center; padding: 15px; }
            .stat-number { font-size: 2em; font-weight: bold; color: #3498db; }
            .stat-label { color: #7f8c8d; margin-top: 5px; }
            .status-healthy { color: #27ae60; }
            .status-unhealthy { color: #e74c3c; }
            .status-warning { color: #f39c12; }
            .table { width: 100%; border-collapse: collapse; }
            .table th, .table td { padding: 10px; text-align: left; border-bottom: 1px solid #ecf0f1; }
            .table th { background-color: #34495e; color: white; }
            .refresh-btn { background: #3498db; color: white; border: none; padding: 10px 20px; border-radius: 4px; cursor: pointer; }
            .refresh-btn:hover { background: #2980b9; }
            .error { color: #e74c3c; background: #fdf2f2; padding: 10px; border-radius: 4px; }
            .timestamp { color: #7f8c8d; font-size: 0.9em; }
        </style>
        <script>
            function refreshData() {
                location.reload();
            }
            
            function autoRefresh() {
                setTimeout(function() {
                    location.reload();
                }, 30000); // Refresh every 30 seconds
            }
            
            window.onload = autoRefresh;
        </script>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>📄 Document Processing Pipeline Dashboard</h1>
                <p>Real-time monitoring and statistics</p>
                <button class="refresh-btn" onclick="refreshData()">🔄 Refresh</button>
            </div>
            
            <!-- System Status -->
            <div class="card">
                <h2>🔌 System Status</h2>
                <div class="grid">
                    <div class="stat">
                        <div class="stat-label">DeepSeek OCR API</div>
                        <div class="stat-number status-{{ system_status.ocr_api.status }}">
                            {{ system_status.ocr_api.status|title }}
                        </div>
                        {% if system_status.ocr_api.response_time_ms %}
                        <div class="stat-label">{{ "%.0f"|format(system_status.ocr_api.response_time_ms) }}ms</div>
                        {% endif %}
                    </div>
                    <div class="stat">
                        <div class="stat-label">Gemini API</div>
                        <div class="stat-number status-{{ system_status.gemini_api.status }}">
                            {{ system_status.gemini_api.status|title }}
                        </div>
                        {% if system_status.gemini_api.response_time_ms %}
                        <div class="stat-label">{{ "%.0f"|format(system_status.gemini_api.response_time_ms) }}ms</div>
                        {% endif %}
                    </div>
                    <div class="stat">
                        <div class="stat-label">Disk Usage</div>
                        <div class="stat-number">{{ system_status.disk_usage.usage_percent }}%</div>
                        <div class="stat-label">{{ system_status.disk_usage.free_gb }}GB free</div>
                    </div>
                </div>
            </div>
            
            <!-- Processing Statistics -->
            <div class="card">
                <h2>📊 Processing Statistics</h2>
                <div class="grid">
                    <div class="stat">
                        <div class="stat-number">{{ stats.total_files }}</div>
                        <div class="stat-label">Total Files</div>
                    </div>
                    <div class="stat">
                        <div class="stat-number status-healthy">{{ stats.status_counts.completed or 0 }}</div>
                        <div class="stat-label">Completed</div>
                    </div>
                    <div class="stat">
                        <div class="stat-number status-unhealthy">{{ stats.status_counts.failed or 0 }}</div>
                        <div class="stat-label">Failed</div>
                    </div>
                    <div class="stat">
                        <div class="stat-number status-warning">{{ stats.status_counts.pending or 0 }}</div>
                        <div class="stat-label">Pending</div>
                    </div>
                    <div class="stat">
                        <div class="stat-number">{{ stats.recent_files_24h }}</div>
                        <div class="stat-label">Last 24h</div>
                    </div>
                    <div class="stat">
                        <div class="stat-number">{{ "%.1f"|format(stats.processing_time.average_minutes) }}</div>
                        <div class="stat-label">Avg Time (min)</div>
                    </div>
                </div>
            </div>
            
            <!-- Recent Successful Files -->
            {% if stats.recent_successful %}
            <div class="card">
                <h2>✅ Recent Successful Files</h2>
                <table class="table">
                    <thead>
                        <tr>
                            <th>Filename</th>
                            <th>Started</th>
                            <th>Completed</th>
                        </tr>
                    </thead>
                    <tbody>
                        {% for file in stats.recent_successful %}
                        <tr>
                            <td>{{ file.filename }}</td>
                            <td>{{ file.created_at }}</td>
                            <td>{{ file.updated_at }}</td>
                        </tr>
                        {% endfor %}
                    </tbody>
                </table>
            </div>
            {% endif %}
            
            <!-- Failed Files -->
            {% if stats.failed_files %}
            <div class="card">
                <h2>❌ Failed Files</h2>
                <table class="table">
                    <thead>
                        <tr>
                            <th>Filename</th>
                            <th>Error</th>
                            <th>Attempts</th>
                            <th>Last Attempt</th>
                        </tr>
                    </thead>
                    <tbody>
                        {% for file in stats.failed_files %}
                        <tr>
                            <td>{{ file.filename }}</td>
                            <td>{{ file.error_message[:100] }}{% if file.error_message|length > 100 %}...{% endif %}</td>
                            <td>{{ file.attempts }}</td>
                            <td>{{ file.updated_at }}</td>
                        </tr>
                        {% endfor %}
                    </tbody>
                </table>
            </div>
            {% endif %}
            
            <div class="card">
                <div class="timestamp">
                    Last updated: {{ stats.last_updated }}
                    <br>Auto-refresh in 30 seconds
                </div>
            </div>
        </div>
    </body>
    </html>
    """
    
    @app.route('/')
    def dashboard():
        """Main dashboard page"""
        global monitor
        if not monitor:
            monitor = PipelineMonitor()
        
        stats = monitor.get_statistics()
        system_status = monitor.get_system_status()
        
        return render_template_string(DASHBOARD_HTML, stats=stats, system_status=system_status)
    
    @app.route('/api/stats')
    def api_stats():
        """API endpoint for statistics"""
        global monitor
        if not monitor:
            monitor = PipelineMonitor()
        
        return jsonify(monitor.get_statistics())
    
    @app.route('/api/status')
    def api_status():
        """API endpoint for system status"""
        global monitor
        if not monitor:
            monitor = PipelineMonitor()
        
        return jsonify(monitor.get_system_status())


def run_console_monitor():
    """Run console-based monitoring"""
    monitor = PipelineMonitor()
    
    print("📄 Document Processing Pipeline - Console Monitor")
    print("=" * 60)
    
    try:
        while True:
            # Clear screen (works on most terminals)
            import os
            os.system('cls' if os.name == 'nt' else 'clear')
            
            print("📄 Document Processing Pipeline - Console Monitor")
            print("=" * 60)
            print(f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            print()
            
            # Get statistics
            stats = monitor.get_statistics()
            system_status = monitor.get_system_status()
            
            # System Status
            print("🔌 System Status:")
            print(f"   OCR API: {system_status['ocr_api']['status']}")
            print(f"   Gemini API: {system_status['gemini_api']['status']}")
            print(f"   Disk Usage: {system_status['disk_usage'].get('usage_percent', 'N/A')}%")
            print()
            
            # Processing Statistics
            print("📊 Processing Statistics:")
            print(f"   Total Files: {stats['total_files']}")
            print(f"   Completed: {stats['status_counts'].get('completed', 0)}")
            print(f"   Failed: {stats['status_counts'].get('failed', 0)}")
            print(f"   Pending: {stats['status_counts'].get('pending', 0)}")
            print(f"   Recent (24h): {stats['recent_files_24h']}")
            print(f"   Avg Processing Time: {stats['processing_time']['average_minutes']:.1f} min")
            print()
            
            # Recent Activity
            if stats['recent_successful']:
                print("✅ Recent Successful Files:")
                for file in stats['recent_successful'][:5]:
                    print(f"   {file['filename']} - {file['updated_at']}")
                print()
            
            if stats['failed_files']:
                print("❌ Failed Files:")
                for file in stats['failed_files'][:3]:
                    error = file['error_message'][:50] + "..." if len(file['error_message']) > 50 else file['error_message']
                    print(f"   {file['filename']} - {error}")
                print()
            
            print("Press Ctrl+C to exit")
            print("Refreshing in 30 seconds...")
            
            time.sleep(30)
            
    except KeyboardInterrupt:
        print("\nMonitoring stopped.")


def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Pipeline Monitoring Dashboard')
    parser.add_argument('--mode', choices=['web', 'console'], default='web',
                       help='Dashboard mode (web or console)')
    parser.add_argument('--host', default='127.0.0.1', help='Web dashboard host')
    parser.add_argument('--port', type=int, default=5000, help='Web dashboard port')
    parser.add_argument('--config', default='config.yaml', help='Configuration file')
    
    args = parser.parse_args()
    
    if args.mode == 'web':
        if not FLASK_AVAILABLE:
            print("Flask is required for web dashboard. Install with: pip install flask")
            print("Falling back to console mode...")
            run_console_monitor()
        else:
            global monitor
            monitor = PipelineMonitor(args.config)
            print(f"🌐 Starting web dashboard at http://{args.host}:{args.port}")
            app.run(host=args.host, port=args.port, debug=False)
    else:
        run_console_monitor()


if __name__ == "__main__":
    main()