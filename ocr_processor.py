#!/usr/bin/env python3
"""
DeepSeek OCR Processor Integration

This module integrates with the existing DeepSeek OCR infrastructure to process
documents and convert them to Markdown format using the Gundaram model configuration.
"""

import io
import json
import logging
import requests
import tempfile
import time
from pathlib import Path
from typing import Optional, Dict, Any
from PIL import Image
import fitz  # PyMuPDF

logger = logging.getLogger(__name__)


class DeepSeekOCRProcessor:
    """DeepSeek OCR processor with enhanced error handling and retry logic"""
    
    def __init__(self, config_manager):
        self.config = config_manager
        self.api_base_url = config_manager.get('deepseek_ocr.api_base_url', 'http://localhost:8000')
        self.timeout = config_manager.get('deepseek_ocr.timeout_seconds', 300)
        self.max_retries = config_manager.get('deepseek_ocr.max_retries', 3)
        self.retry_delay = config_manager.get('deepseek_ocr.retry_delay_seconds', 5)
        
        # Gundaram model configuration
        self.prompt = config_manager.get('deepseek_ocr.model_config.prompt', 
                                       '<image>\n<|grounding|>Convert the document to markdown.')
        
        # Test API connection on initialization
        if not self._test_api_connection():
            logger.warning("DeepSeek OCR API is not accessible during initialization")
    
    def _test_api_connection(self) -> bool:
        """Test if the DeepSeek OCR API is accessible"""
        try:
            response = requests.get(f"{self.api_base_url}/health", timeout=10)
            if response.status_code == 200:
                health_data = response.json()
                logger.info(f"DeepSeek OCR API is healthy: {health_data}")
                return True
            else:
                logger.warning(f"DeepSeek OCR API health check failed: {response.status_code}")
                return False
        except requests.exceptions.RequestException as e:
            logger.warning(f"DeepSeek OCR API connection test failed: {e}")
            return False
    
    def _pdf_to_images(self, pdf_path: Path, dpi: int = 144) -> list[Image.Image]:
        """Convert PDF pages to PIL Images using PyMuPDF"""
        images = []
        
        try:
            pdf_document = fitz.open(str(pdf_path))
            zoom = dpi / 72.0
            matrix = fitz.Matrix(zoom, zoom)
            
            for page_num in range(pdf_document.page_count):
                page = pdf_document[page_num]
                pixmap = page.get_pixmap(matrix=matrix, alpha=False)
                
                # Convert to PIL Image
                img_data = pixmap.tobytes("png")
                img = Image.open(io.BytesIO(img_data))
                images.append(img)
                logger.debug(f"Converted PDF page {page_num + 1} to image")
            
            pdf_document.close()
            logger.info(f"Successfully converted PDF to {len(images)} images")
            
        except Exception as e:
            logger.error(f"Error converting PDF to images: {e}")
        
        return images
    
    def _call_ocr_api(self, file_path: Path, custom_prompt: Optional[str] = None) -> Optional[str]:
        """Call the DeepSeek OCR API to process a file"""
        use_prompt = custom_prompt or self.prompt
        
        for attempt in range(self.max_retries):
            try:
                # Determine the appropriate endpoint based on file type
                file_extension = file_path.suffix.lower()
                
                if file_extension == '.pdf':
                    endpoint = "/ocr/pdf"
                    logger.info(f"Processing PDF file: {file_path.name}")
                else:
                    endpoint = "/ocr/image"
                    logger.info(f"Processing image file: {file_path.name}")
                
                url = f"{self.api_base_url}{endpoint}"
                
                # Prepare the file for multipart/form-data upload
                with open(file_path, 'rb') as file:
                    files = {'file': (file_path.name, file, self._get_content_type(file_extension))}
                    data = {'prompt': use_prompt}
                    
                    logger.info(f"Sending request to DeepSeek OCR API: {url}")
                    logger.debug(f"Using prompt: {use_prompt}")
                    
                    response = requests.post(
                        url, 
                        files=files, 
                        data=data, 
                        timeout=self.timeout
                    )
                    
                    if response.status_code == 200:
                        result = response.json()
                        logger.info(f"Successfully processed {file_path.name}")
                        
                        # Extract content based on response structure
                        return self._extract_content_from_response(result, file_extension)
                    else:
                        logger.error(f"API request failed with status {response.status_code}: {response.text}")
                        
            except requests.exceptions.Timeout:
                logger.warning(f"OCR API timeout on attempt {attempt + 1} for {file_path.name}")
            except requests.exceptions.RequestException as e:
                logger.error(f"OCR API request error on attempt {attempt + 1}: {e}")
            except Exception as e:
                logger.error(f"Unexpected error during OCR processing: {e}")
            
            # Wait before retry (except on last attempt)
            if attempt < self.max_retries - 1:
                logger.info(f"Retrying in {self.retry_delay} seconds...")
                time.sleep(self.retry_delay)
        
        logger.error(f"Failed to process {file_path.name} after {self.max_retries} attempts")
        return None
    
    def _get_content_type(self, file_extension: str) -> str:
        """Get appropriate content type for file extension"""
        content_types = {
            '.pdf': 'application/pdf',
            '.png': 'image/png',
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg'
        }
        return content_types.get(file_extension.lower(), 'application/octet-stream')
    
    def _extract_content_from_response(self, result: Dict[Any, Any], file_extension: str) -> str:
        """Extract markdown content from API response"""
        try:
            if file_extension == '.pdf':
                # Handle PDF batch response
                if isinstance(result, dict) and "results" in result:
                    markdown_content = ""
                    for page_result in result["results"]:
                        if isinstance(page_result, dict) and "result" in page_result:
                            page_content = page_result["result"]
                            if page_content:
                                markdown_content += page_content + "\n\n<--- Page Split --->\n\n"
                    return markdown_content.strip()
                
                # Handle single result
                elif isinstance(result, dict) and "result" in result:
                    return result["result"]
            
            else:
                # Handle image response
                if isinstance(result, dict) and "result" in result:
                    return result["result"]
            
            # Try common response field names
            for field in ["markdown", "content", "text", "result", "output"]:
                if isinstance(result, dict) and field in result:
                    return result[field]
            
            # If no standard field found, return JSON string
            logger.warning("Could not extract standard content field, returning JSON")
            return json.dumps(result, indent=2)
            
        except Exception as e:
            logger.error(f"Error extracting content from response: {e}")
            return json.dumps(result, indent=2)
    
    def process_document(self, file_path: Path, output_dir: Path, 
                        custom_prompt: Optional[str] = None) -> Optional[Path]:
        """
        Process a document file and save the markdown output
        
        Args:
            file_path: Path to the input file (PDF or image)
            output_dir: Directory to save the output markdown file
            custom_prompt: Optional custom prompt to override default
            
        Returns:
            Path to the generated markdown file, or None if processing failed
        """
        try:
            logger.info(f"Starting OCR processing for: {file_path.name}")
            
            # Ensure output directory exists
            output_dir.mkdir(parents=True, exist_ok=True)
            
            # Call OCR API
            markdown_content = self._call_ocr_api(file_path, custom_prompt)
            
            if not markdown_content:
                logger.error(f"Failed to get markdown content for {file_path.name}")
                return None
            
            # Generate output filename
            output_filename = f"{file_path.stem}_ocr.md"
            output_path = output_dir / output_filename
            
            # Save markdown content
            with open(output_path, 'w', encoding='utf-8') as f:
                # Add metadata header
                f.write(f"# OCR Processing Results\n\n")
                f.write(f"**Source File:** {file_path.name}\n")
                f.write(f"**Processed:** {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"**Prompt Used:** {custom_prompt or self.prompt}\n\n")
                f.write("---\n\n")
                f.write(markdown_content)
            
            logger.info(f"Successfully saved OCR output to: {output_path}")
            return output_path
            
        except Exception as e:
            logger.error(f"Error processing document {file_path.name}: {e}")
            return None
    
    def process_image_direct(self, image: Image.Image, custom_prompt: Optional[str] = None) -> Optional[str]:
        """
        Process a PIL Image directly without saving to disk
        
        Args:
            image: PIL Image object
            custom_prompt: Optional custom prompt to override default
            
        Returns:
            Markdown content string, or None if processing failed
        """
        try:
            use_prompt = custom_prompt or self.prompt
            
            # Save image to temporary file
            with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as temp_file:
                image.save(temp_file.name, 'PNG')
                temp_path = Path(temp_file.name)
            
            try:
                # Process the temporary file
                markdown_content = self._call_ocr_api(temp_path, use_prompt)
                return markdown_content
            finally:
                # Clean up temporary file
                if temp_path.exists():
                    temp_path.unlink()
                    
        except Exception as e:
            logger.error(f"Error processing image directly: {e}")
            return None
    
    def get_api_status(self) -> Dict[str, Any]:
        """Get current API status and health information"""
        try:
            response = requests.get(f"{self.api_base_url}/health", timeout=10)
            if response.status_code == 200:
                return response.json()
            else:
                return {"status": "unhealthy", "status_code": response.status_code}
        except Exception as e:
            return {"status": "error", "error": str(e)}