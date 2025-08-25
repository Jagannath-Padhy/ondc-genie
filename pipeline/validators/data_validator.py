"""Production-ready data validation system"""

import re
import logging
from typing import Dict, Any, List, Optional, Set, Union, Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

logger = logging.getLogger(__name__)

class ValidationSeverity(Enum):
    """Validation severity levels"""
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

@dataclass
class ValidationResult:
    """Validation result for a single check"""
    field_name: str
    rule_name: str
    severity: ValidationSeverity
    message: str
    current_value: Any = None
    expected_value: Any = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "field": self.field_name,
            "rule": self.rule_name,
            "severity": self.severity.value,
            "message": self.message,
            "current_value": self.current_value,
            "expected_value": self.expected_value
        }

@dataclass
class DocumentValidationResult:
    """Complete validation result for a document"""
    document_id: str
    is_valid: bool
    errors: List[ValidationResult] = field(default_factory=list)
    warnings: List[ValidationResult] = field(default_factory=list)
    info: List[ValidationResult] = field(default_factory=list)
    
    def add_result(self, result: ValidationResult):
        """Add validation result"""
        if result.severity == ValidationSeverity.ERROR:
            self.errors.append(result)
            self.is_valid = False
        elif result.severity == ValidationSeverity.WARNING:
            self.warnings.append(result)
        else:
            self.info.append(result)
    
    def get_summary(self) -> Dict[str, Any]:
        """Get validation summary"""
        return {
            "document_id": self.document_id,
            "is_valid": self.is_valid,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "info_count": len(self.info),
            "total_issues": len(self.errors) + len(self.warnings) + len(self.info)
        }
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            "document_id": self.document_id,
            "is_valid": self.is_valid,
            "errors": [e.to_dict() for e in self.errors],
            "warnings": [w.to_dict() for w in self.warnings],
            "info": [i.to_dict() for i in self.info],
            "summary": self.get_summary()
        }

class ValidationRule:
    """Base class for validation rules"""
    
    def __init__(self, name: str, severity: ValidationSeverity = ValidationSeverity.ERROR):
        self.name = name
        self.severity = severity
    
    def validate(self, field_name: str, value: Any, document: Dict[str, Any]) -> Optional[ValidationResult]:
        """Validate field value"""
        raise NotImplementedError

class RequiredFieldRule(ValidationRule):
    """Validate that required fields are present"""
    
    def validate(self, field_name: str, value: Any, document: Dict[str, Any]) -> Optional[ValidationResult]:
        if value is None or (isinstance(value, str) and not value.strip()):
            return ValidationResult(
                field_name=field_name,
                rule_name=self.name,
                severity=self.severity,
                message=f"Required field '{field_name}' is missing or empty",
                current_value=value
            )
        return None

class TypeValidationRule(ValidationRule):
    """Validate field type"""
    
    def __init__(self, name: str, expected_type: Union[type, tuple], severity: ValidationSeverity = ValidationSeverity.ERROR):
        super().__init__(name, severity)
        self.expected_type = expected_type
    
    def validate(self, field_name: str, value: Any, document: Dict[str, Any]) -> Optional[ValidationResult]:
        if value is not None and not isinstance(value, self.expected_type):
            return ValidationResult(
                field_name=field_name,
                rule_name=self.name,
                severity=self.severity,
                message=f"Field '{field_name}' has invalid type. Expected {self.expected_type}, got {type(value)}",
                current_value=type(value).__name__,
                expected_value=self.expected_type.__name__ if isinstance(self.expected_type, type) else str(self.expected_type)
            )
        return None

class RangeValidationRule(ValidationRule):
    """Validate numeric field ranges"""
    
    def __init__(self, name: str, min_value: Optional[float] = None, max_value: Optional[float] = None, severity: ValidationSeverity = ValidationSeverity.ERROR):
        super().__init__(name, severity)
        self.min_value = min_value
        self.max_value = max_value
    
    def validate(self, field_name: str, value: Any, document: Dict[str, Any]) -> Optional[ValidationResult]:
        if value is None:
            return None
        
        try:
            numeric_value = float(value)
            
            if self.min_value is not None and numeric_value < self.min_value:
                return ValidationResult(
                    field_name=field_name,
                    rule_name=self.name,
                    severity=self.severity,
                    message=f"Field '{field_name}' value {numeric_value} is below minimum {self.min_value}",
                    current_value=numeric_value,
                    expected_value=f"≥{self.min_value}"
                )
            
            if self.max_value is not None and numeric_value > self.max_value:
                return ValidationResult(
                    field_name=field_name,
                    rule_name=self.name,
                    severity=self.severity,
                    message=f"Field '{field_name}' value {numeric_value} is above maximum {self.max_value}",
                    current_value=numeric_value,
                    expected_value=f"≤{self.max_value}"
                )
        
        except (ValueError, TypeError):
            return ValidationResult(
                field_name=field_name,
                rule_name=self.name,
                severity=self.severity,
                message=f"Field '{field_name}' is not a valid number",
                current_value=value
            )
        
        return None

class RegexValidationRule(ValidationRule):
    """Validate field against regex pattern"""
    
    def __init__(self, name: str, pattern: str, severity: ValidationSeverity = ValidationSeverity.ERROR):
        super().__init__(name, severity)
        self.pattern = re.compile(pattern)
        self.pattern_str = pattern
    
    def validate(self, field_name: str, value: Any, document: Dict[str, Any]) -> Optional[ValidationResult]:
        if value is None:
            return None
        
        if not isinstance(value, str):
            return ValidationResult(
                field_name=field_name,
                rule_name=self.name,
                severity=self.severity,
                message=f"Field '{field_name}' must be a string for regex validation",
                current_value=type(value).__name__
            )
        
        if not self.pattern.match(value):
            return ValidationResult(
                field_name=field_name,
                rule_name=self.name,
                severity=self.severity,
                message=f"Field '{field_name}' does not match pattern '{self.pattern_str}'",
                current_value=value,
                expected_value=self.pattern_str
            )
        
        return None

class EnumValidationRule(ValidationRule):
    """Validate field against allowed values"""
    
    def __init__(self, name: str, allowed_values: Set[Any], severity: ValidationSeverity = ValidationSeverity.ERROR):
        super().__init__(name, severity)
        self.allowed_values = set(allowed_values)
    
    def validate(self, field_name: str, value: Any, document: Dict[str, Any]) -> Optional[ValidationResult]:
        if value is not None and value not in self.allowed_values:
            return ValidationResult(
                field_name=field_name,
                rule_name=self.name,
                severity=self.severity,
                message=f"Field '{field_name}' has invalid value '{value}'. Allowed values: {sorted(self.allowed_values)}",
                current_value=value,
                expected_value=list(self.allowed_values)
            )
        return None

class CustomValidationRule(ValidationRule):
    """Custom validation rule with user-defined function"""
    
    def __init__(self, name: str, validation_func: Callable[[str, Any, Dict[str, Any]], Optional[str]], severity: ValidationSeverity = ValidationSeverity.ERROR):
        super().__init__(name, severity)
        self.validation_func = validation_func
    
    def validate(self, field_name: str, value: Any, document: Dict[str, Any]) -> Optional[ValidationResult]:
        try:
            error_message = self.validation_func(field_name, value, document)
            if error_message:
                return ValidationResult(
                    field_name=field_name,
                    rule_name=self.name,
                    severity=self.severity,
                    message=error_message,
                    current_value=value
                )
        except Exception as e:
            return ValidationResult(
                field_name=field_name,
                rule_name=self.name,
                severity=ValidationSeverity.ERROR,
                message=f"Custom validation failed: {e}",
                current_value=value
            )
        
        return None

class ONDCFieldValidator:
    """ONDC-specific field validations"""
    
    @staticmethod
    def validate_price_structure(field_name: str, value: Any, document: Dict[str, Any]) -> Optional[str]:
        """Validate ONDC price structure"""
        if not isinstance(value, dict):
            return "Price must be an object"
        
        if "value" not in value:
            return "Price must have 'value' field"
        
        try:
            price_value = float(value["value"])
            if price_value < 0:
                return "Price value cannot be negative"
        except (ValueError, TypeError):
            return "Price value must be a valid number"
        
        currency = value.get("currency", "INR")
        valid_currencies = {"INR", "USD", "EUR"}
        if currency not in valid_currencies:
            return f"Invalid currency '{currency}'. Allowed: {valid_currencies}"
        
        return None
    
    @staticmethod
    def validate_descriptor_structure(field_name: str, value: Any, document: Dict[str, Any]) -> Optional[str]:
        """Validate ONDC descriptor structure"""
        if not isinstance(value, dict):
            return "Descriptor must be an object"
        
        if not value.get("name"):
            return "Descriptor must have a non-empty 'name' field"
        
        # Validate images array
        images = value.get("images", [])
        if not isinstance(images, list):
            return "Descriptor images must be an array"
        
        for i, image in enumerate(images):
            if not isinstance(image, str) or not image.strip():
                return f"Image at index {i} must be a non-empty string"
        
        return None
    
    @staticmethod
    def validate_quantity_structure(field_name: str, value: Any, document: Dict[str, Any]) -> Optional[str]:
        """Validate ONDC quantity structure"""
        if not isinstance(value, dict):
            return "Quantity must be an object"
        
        available = value.get("available")
        if available and isinstance(available, dict):
            count = available.get("count")
            if count is not None:
                try:
                    count_value = int(count)
                    if count_value < 0:
                        return "Available quantity count cannot be negative"
                except (ValueError, TypeError):
                    return "Available quantity count must be a valid integer"
        
        return None

class ProductionDataValidator:
    """Production-ready data validator for ONDC documents"""
    
    def __init__(self):
        self.rules: Dict[str, List[ValidationRule]] = {}
        self._setup_ondc_rules()
    
    def _setup_ondc_rules(self):
        """Setup ONDC-specific validation rules"""
        
        # Items collection rules
        self.add_rule("items", "id", RequiredFieldRule("required_id"))
        self.add_rule("items", "id", TypeValidationRule("id_type", str))
        
        self.add_rule("items", "descriptor", RequiredFieldRule("required_descriptor"))
        self.add_rule("items", "descriptor", CustomValidationRule("descriptor_structure", ONDCFieldValidator.validate_descriptor_structure))
        
        self.add_rule("items", "price", CustomValidationRule("price_structure", ONDCFieldValidator.validate_price_structure))
        
        self.add_rule("items", "quantity", CustomValidationRule("quantity_structure", ONDCFieldValidator.validate_quantity_structure, ValidationSeverity.WARNING))
        
        self.add_rule("items", "category_id", TypeValidationRule("category_type", str, ValidationSeverity.WARNING))
        
        self.add_rule("items", "provider", RequiredFieldRule("required_provider"))
        
        # Providers collection rules
        self.add_rule("providers", "id", RequiredFieldRule("required_id"))
        self.add_rule("providers", "id", TypeValidationRule("id_type", str))
        
        self.add_rule("providers", "descriptor", RequiredFieldRule("required_descriptor"))
        self.add_rule("providers", "descriptor", CustomValidationRule("descriptor_structure", ONDCFieldValidator.validate_descriptor_structure))
        
        self.add_rule("providers", "domain", EnumValidationRule("valid_domain", {
            "ONDC:RET10", "ONDC:RET11", "ONDC:RET12", "ONDC:RET13", "ONDC:RET14", "ONDC:RET15"
        }, ValidationSeverity.WARNING))
        
        # General rules for all collections
        for collection in ["items", "providers", "customgroups", "customizations", "offers"]:
            self.add_rule(collection, "isDeleted", TypeValidationRule("isDeleted_type", bool, ValidationSeverity.INFO))
            self.add_rule(collection, "createdAt", TypeValidationRule("createdAt_type", (str, datetime), ValidationSeverity.INFO))
            self.add_rule(collection, "updatedAt", TypeValidationRule("updatedAt_type", (str, datetime), ValidationSeverity.INFO))
    
    def add_rule(self, collection: str, field: str, rule: ValidationRule):
        """Add validation rule for specific collection and field"""
        key = f"{collection}.{field}"
        if key not in self.rules:
            self.rules[key] = []
        self.rules[key].append(rule)
    
    def validate_document(self, collection: str, document: Dict[str, Any]) -> DocumentValidationResult:
        """Validate a single document"""
        doc_id = str(document.get("_id", document.get("id", "unknown")))
        result = DocumentValidationResult(document_id=doc_id, is_valid=True)
        
        # Get all applicable rules for this collection
        collection_rules = {}
        for rule_key, rules_list in self.rules.items():
            if rule_key.startswith(f"{collection}."):
                field_name = rule_key[len(f"{collection}."):]
                collection_rules[field_name] = rules_list
        
        # Validate each field
        for field_name, rules_list in collection_rules.items():
            field_value = self._get_nested_field(document, field_name)
            
            for rule in rules_list:
                validation_result = rule.validate(field_name, field_value, document)
                if validation_result:
                    result.add_result(validation_result)
        
        return result
    
    def validate_batch(self, collection: str, documents: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Validate a batch of documents"""
        batch_results = []
        validation_summary = {
            "total_documents": len(documents),
            "valid_documents": 0,
            "invalid_documents": 0,
            "total_errors": 0,
            "total_warnings": 0,
            "error_types": {},
            "processing_time": 0
        }
        
        start_time = datetime.now()
        
        for document in documents:
            doc_result = self.validate_document(collection, document)
            batch_results.append(doc_result)
            
            if doc_result.is_valid:
                validation_summary["valid_documents"] += 1
            else:
                validation_summary["invalid_documents"] += 1
            
            validation_summary["total_errors"] += len(doc_result.errors)
            validation_summary["total_warnings"] += len(doc_result.warnings)
            
            # Count error types
            for error in doc_result.errors:
                error_type = error.rule_name
                validation_summary["error_types"][error_type] = validation_summary["error_types"].get(error_type, 0) + 1
        
        validation_summary["processing_time"] = (datetime.now() - start_time).total_seconds()
        validation_summary["validation_rate"] = validation_summary["valid_documents"] / validation_summary["total_documents"] if validation_summary["total_documents"] > 0 else 0
        
        return {
            "summary": validation_summary,
            "results": [result.to_dict() for result in batch_results]
        }
    
    def _get_nested_field(self, document: Dict[str, Any], field_path: str) -> Any:
        """Get nested field value using dot notation"""
        keys = field_path.split('.')
        value = document
        
        for key in keys:
            if isinstance(value, dict):
                value = value.get(key)
            else:
                return None
        
        return value
    
    def get_validation_stats(self) -> Dict[str, Any]:
        """Get validation statistics"""
        total_rules = sum(len(rules) for rules in self.rules.values())
        collections = set(key.split('.')[0] for key in self.rules.keys())
        
        rules_by_collection = {}
        for collection in collections:
            rules_by_collection[collection] = len([key for key in self.rules.keys() if key.startswith(f"{collection}.")])
        
        return {
            "total_rules": total_rules,
            "total_collections": len(collections),
            "collections": list(collections),
            "rules_by_collection": rules_by_collection
        }