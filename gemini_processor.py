#!/usr/bin/env python3
"""
Google Gemini Flash 2.5 JSON Extraction Processor

This module handles the conversion of Markdown content from OCR to structured JSON
using Google's Gemini Flash 2.5 API with intelligent schema detection and validation.
"""

import json
import logging
import time
from pathlib import Path
from typing import Dict, Any, Optional, List
import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold

logger = logging.getLogger(__name__)


class GeminiJSONProcessor:
    """Google Gemini Flash 2.5 processor for converting Markdown to structured JSON"""
    
    def __init__(self, config_manager):
        self.config = config_manager
        self.api_key = config_manager.get('gemini.api_key')
        self.model_name = config_manager.get('gemini.model', 'gemini-2.0-flash-exp')
        self.timeout = config_manager.get('gemini.timeout_seconds', 60)
        self.max_retries = config_manager.get('gemini.max_retries', 3)
        self.retry_delay = config_manager.get('gemini.retry_delay_seconds', 2)
        self.max_tokens = config_manager.get('gemini.max_tokens', 8192)
        self.temperature = config_manager.get('gemini.temperature', 0.1)
        
        # Initialize Gemini
        if self.api_key:
            genai.configure(api_key=self.api_key)
            self.model = genai.GenerativeModel(self.model_name)
            logger.info(f"Initialized Gemini model: {self.model_name}")
        else:
            logger.error("Gemini API key not configured")
            self.model = None
    
    def _create_extraction_prompt(self, markdown_content: str, document_type: str = "auto") -> str:
        """Create a comprehensive prompt for JSON extraction"""
        
        base_prompt = """You are an expert document analysis AI. Your task is to convert the provided Markdown document content into a well-structured JSON format.

INSTRUCTIONS:
1. Analyze the document content and identify its type (invoice, contract, report, form, etc.)
2. Extract all relevant information and organize it into a logical JSON structure
3. Preserve important details like dates, numbers, names, addresses, and structured data
4. For tables, convert them to structured arrays of objects
5. Maintain hierarchical relationships in the data
6. Use consistent field naming (snake_case)
7. Include metadata about the document

REQUIRED JSON STRUCTURE:
```json
{
  "document_metadata": {
    "document_type": "detected_type",
    "extraction_timestamp": "ISO_timestamp",
    "confidence_score": 0.0-1.0,
    "page_count": number,
    "language": "detected_language"
  },
  "content": {
    // Main document content organized by detected structure
    // Use appropriate nested objects and arrays
  },
  "extracted_entities": {
    "dates": [],
    "numbers": [],
    "names": [],
    "addresses": [],
    "emails": [],
    "phone_numbers": [],
    "organizations": []
  },
  "tables": [
    // Array of table objects if tables are present
  ],
  "summary": "Brief summary of the document content"
}
```

DOCUMENT CONTENT TO ANALYZE:
---
"""
        
        document_specific_instructions = {
            "invoice": """
For invoices, focus on:
- Invoice number, date, due date
- Vendor and customer information
- Line items with descriptions, quantities, prices
- Tax information and totals
- Payment terms
""",
            "contract": """
For contracts, focus on:
- Contract parties and their details
- Contract terms and conditions
- Important dates (start, end, renewal)
- Financial terms and obligations
- Key clauses and provisions
""",
            "report": """
For reports, focus on:
- Report title and type
- Executive summary
- Key findings and recommendations
- Data and statistics
- Conclusions
""",
            "form": """
For forms, focus on:
- Form fields and their values
- Applicant/respondent information
- Checkbox selections
- Signatures and dates
- Form completion status
"""
        }
        
        # Add document-specific instructions if type is specified
        if document_type != "auto" and document_type in document_specific_instructions:
            base_prompt += f"\nSPECIFIC INSTRUCTIONS FOR {document_type.upper()}:\n"
            base_prompt += document_specific_instructions[document_type]
        
        base_prompt += f"\n{markdown_content}\n---\n\n"
        base_prompt += """
IMPORTANT REQUIREMENTS:
- Return ONLY valid JSON, no additional text or explanations
- Ensure all JSON is properly formatted and escaped
- Use null for missing values, not empty strings
- Include confidence scores for uncertain extractions
- Preserve original formatting for important fields (like IDs, codes)
- If content is unclear, mark with "extraction_uncertain": true

Generate the JSON now:"""
        
        return base_prompt
    
    def _detect_document_type(self, markdown_content: str) -> str:
        """Detect document type from content for better extraction"""
        content_lower = markdown_content.lower()
        
        # Simple keyword-based detection
        if any(word in content_lower for word in ['invoice', 'bill', 'payment', 'due date', 'total amount']):
            return "invoice"
        elif any(word in content_lower for word in ['contract', 'agreement', 'terms', 'party', 'whereas']):
            return "contract"
        elif any(word in content_lower for word in ['report', 'analysis', 'findings', 'conclusion', 'summary']):
            return "report"
        elif any(word in content_lower for word in ['application', 'form', 'applicant', 'signature', 'date:']):
            return "form"
        elif any(word in content_lower for word in ['table', 'data', 'statistics', 'chart']):
            return "data_sheet"
        else:
            return "document"
    
    def _validate_json_response(self, response_text: str) -> Optional[Dict[Any, Any]]:
        """Validate and parse JSON response from Gemini"""
        try:
            # Clean up the response - remove any markdown formatting
            cleaned_response = response_text.strip()
            
            # Remove markdown code blocks if present
            if cleaned_response.startswith('```json'):
                cleaned_response = cleaned_response[7:]
            if cleaned_response.startswith('```'):
                cleaned_response = cleaned_response[3:]
            if cleaned_response.endswith('```'):
                cleaned_response = cleaned_response[:-3]
            
            cleaned_response = cleaned_response.strip()
            
            # Parse JSON
            parsed_json = json.loads(cleaned_response)
            
            # Basic validation - ensure required structure
            if not isinstance(parsed_json, dict):
                logger.error("Response is not a JSON object")
                return None
            
            # Add extraction metadata if missing
            if 'document_metadata' not in parsed_json:
                parsed_json['document_metadata'] = {}
            
            parsed_json['document_metadata']['extraction_timestamp'] = time.strftime('%Y-%m-%dT%H:%M:%SZ')
            
            logger.info("Successfully validated JSON response")
            return parsed_json
            
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in response: {e}")
            logger.debug(f"Response text: {response_text[:500]}...")
            return None
        except Exception as e:
            logger.error(f"Error validating JSON response: {e}")
            return None
    
    def _call_gemini_api(self, prompt: str) -> Optional[str]:
        """Call Gemini API with retry logic and error handling"""
        if not self.model:
            logger.error("Gemini model not initialized")
            return None
        
        for attempt in range(self.max_retries):
            try:
                logger.info(f"Calling Gemini API (attempt {attempt + 1})")
                
                # Configure generation parameters
                generation_config = genai.types.GenerationConfig(
                    max_output_tokens=self.max_tokens,
                    temperature=self.temperature,
                    top_p=0.8,
                    top_k=40
                )
                
                # Configure safety settings to be less restrictive for business documents
                safety_settings = {
                    HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_ONLY_HIGH,
                    HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_ONLY_HIGH,
                    HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_ONLY_HIGH,
                    HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_ONLY_HIGH,
                }
                
                # Generate content
                response = self.model.generate_content(
                    prompt,
                    generation_config=generation_config,
                    safety_settings=safety_settings
                )
                
                if response.text:
                    logger.info("Successfully received response from Gemini")
                    return response.text
                else:
                    logger.warning("Empty response from Gemini API")
                    if hasattr(response, 'prompt_feedback'):
                        logger.warning(f"Prompt feedback: {response.prompt_feedback}")
                
            except Exception as e:
                logger.error(f"Gemini API call failed on attempt {attempt + 1}: {e}")
                
                # Check for specific error types
                if "quota" in str(e).lower() or "rate limit" in str(e).lower():
                    logger.warning("Rate limit or quota exceeded, waiting longer...")
                    time.sleep(self.retry_delay * 3)
                elif attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay)
        
        logger.error(f"Failed to get response from Gemini after {self.max_retries} attempts")
        return None
    
    def extract_json_from_markdown(self, markdown_content: str, 
                                 document_type: str = "auto") -> Optional[Dict[Any, Any]]:
        """
        Extract structured JSON from markdown content
        
        Args:
            markdown_content: The markdown content from OCR
            document_type: Type of document for specialized extraction
            
        Returns:
            Structured JSON dictionary, or None if extraction failed
        """
        try:
            logger.info("Starting JSON extraction from markdown content")
            
            # Detect document type if auto
            if document_type == "auto":
                document_type = self._detect_document_type(markdown_content)
                logger.info(f"Detected document type: {document_type}")
            
            # Create extraction prompt
            prompt = self._create_extraction_prompt(markdown_content, document_type)
            
            # Call Gemini API
            response_text = self._call_gemini_api(prompt)
            if not response_text:
                return None
            
            # Validate and parse JSON
            json_result = self._validate_json_response(response_text)
            if json_result:
                # Add processing metadata
                json_result['document_metadata']['detected_type'] = document_type
                json_result['document_metadata']['processing_model'] = self.model_name
                
                logger.info("Successfully extracted JSON from markdown")
                return json_result
            else:
                logger.error("Failed to validate JSON response")
                return None
                
        except Exception as e:
            logger.error(f"Error during JSON extraction: {e}")
            return None
    
    def process_markdown_file(self, markdown_path: Path, output_dir: Path,
                            document_type: str = "auto") -> Optional[Path]:
        """
        Process a markdown file and save the extracted JSON
        
        Args:
            markdown_path: Path to the input markdown file
            output_dir: Directory to save the output JSON file
            document_type: Type of document for specialized extraction
            
        Returns:
            Path to the generated JSON file, or None if processing failed
        """
        try:
            logger.info(f"Processing markdown file: {markdown_path.name}")
            
            # Read markdown content
            with open(markdown_path, 'r', encoding='utf-8') as f:
                markdown_content = f.read()
            
            # Extract JSON
            json_result = self.extract_json_from_markdown(markdown_content, document_type)
            if not json_result:
                return None
            
            # Ensure output directory exists
            output_dir.mkdir(parents=True, exist_ok=True)
            
            # Generate output filename
            output_filename = f"{markdown_path.stem}_extracted.json"
            output_path = output_dir / output_filename
            
            # Save JSON content
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(json_result, f, indent=2, ensure_ascii=False)
            
            logger.info(f"Successfully saved JSON output to: {output_path}")
            return output_path
            
        except Exception as e:
            logger.error(f"Error processing markdown file {markdown_path.name}: {e}")
            return None
    
    def get_supported_document_types(self) -> List[str]:
        """Get list of supported document types for specialized extraction"""
        return ["auto", "invoice", "contract", "report", "form", "data_sheet", "document"]
    
    def test_api_connection(self) -> bool:
        """Test Gemini API connection with a simple request"""
        try:
            if not self.model:
                return False
            
            test_prompt = "Please respond with just the word 'SUCCESS' to confirm the API is working."
            response = self._call_gemini_api(test_prompt)
            
            if response and "SUCCESS" in response.upper():
                logger.info("Gemini API connection test successful")
                return True
            else:
                logger.warning("Gemini API connection test failed")
                return False
                
        except Exception as e:
            logger.error(f"Gemini API connection test error: {e}")
            return False