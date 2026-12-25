"""
Data Deduplication Module
==========================

Provides deduplication functionality for scraper pipelines with support for:
1. Single-field, composite keys, and field hashing
2. Key normalization (trim, case, URL query sorting/removal)
3. Run-scoped (memory-only) vs persistent-scoped (repository-backed) modes
4. Dry-run mode that doesn't persist state
5. Structured results with unique/duplicate items and counts
"""
from typing import Dict, List, Any, Optional, Union, Set
import hashlib
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

# =============================================================================
# CONSTANTS AND TYPE DEFINITIONS
# =============================================================================

class DedupScope:
    """Deduplication scope types"""
    RUN_SCOPED = "run_scoped"  # Memory-only, doesn't persist
    PERSISTENT_SCOPED = "persistent_scoped"  # Repository-backed, can query existing keys

class DedupKeyType:
    """Types of deduplication keys"""
    SINGLE_FIELD = "single_field"
    COMPOSITE_KEY = "composite_key"
    FIELD_HASH = "field_hash"

# Result types
DedupResult = Dict[str, Any]

# =============================================================================
# KEY NORMALIZATION FUNCTIONS
# =============================================================================

def normalize_field_value(
    value: Any,
    trim: bool = True,
    lower_case: bool = False,
    sort_url_query: bool = False,
    remove_tracking_params: bool = False
) -> str:
    """
    Normalize a field value for consistent deduplication.
    
    Args:
        value: The raw field value to normalize
        trim: Whether to strip whitespace (default: True)
        lower_case: Whether to convert strings to lowercase (default: False)
        sort_url_query: Whether to sort URL query parameters (for URLs) (default: False)
        remove_tracking_params: Whether to remove tracking parameters from URLs (default: False)
        
    Returns:
        Normalized string representation of the value
    """
    if value is None or value == "":
        return ""
    
    # Convert to string first
    str_value = str(value)
    
    # Trim whitespace
    if trim:
        str_value = str_value.strip()
    
    # Handle URL normalization
    if str_value.startswith(('http://', 'https://')):
        try:
            parsed = urlparse(str_value)
            
            # Remove tracking parameters if requested
            if remove_tracking_params:
                common_tracking_params = {
                    'utm_source', 'utm_medium', 'utm_campaign',
                    'utm_term', 'utm_content', 'gclid', 'fbclid',
                    'mc_cid', 'mc_eid', '_hsenc', '_hsmi'
                }
                query_dict = parse_qs(parsed.query, keep_blank_values=True)
                
                # Track if URL originally had query parameters
                had_query_params = bool(parsed.query)
                
                # Remove tracking params
                for param in list(query_dict.keys()):
                    if param.lower() in common_tracking_params:
                        del query_dict[param]
                
                # Rebuild query string with sorting
                sorted_query = []
                for key in sorted(query_dict.keys()):
                    vals = query_dict[key]
                    if isinstance(vals, list):
                        sorted_vals = sorted(set(vals)) if all(isinstance(v, str) for v in vals) else vals
                        sorted_query.extend([(key, val) for val in sorted_vals])
                    else:
                        sorted_query.append((key, vals))
                
                query_string = urlencode(sorted_query)
                
                # Only add '?' marker if there are non-tracking query parameters remaining
                # When remove_tracking_params is True, we don't add '?' even if all were tracking
                # Add '?' marker to indicate this URL had query params (even if removed)
                # This preserves the distinction between URLs that originally had query params
                # vs those that never had any
                if query_string:
                    query_string = "?" + query_string
                elif sort_url_query and had_query_params:
                    # If all query parameters were tracking, but sort_url_query is also True,
                    # add a marker to preserve the fact that this URL originally had query params
                    # Use empty string so urlunparse doesn't create double '?'
                    query_string = ""
            elif sort_url_query:
                # Just sort query parameters
                if parsed.query:
                    query_dict = parse_qs(parsed.query, keep_blank_values=True)
                    sorted_query = []
                    for key in sorted(query_dict.keys()):
                        vals = query_dict[key]
                        if isinstance(vals, list):
                            sorted_vals = sorted(set(vals)) if all(isinstance(v, str) for v in vals) else vals
                            sorted_query.extend([(key, val) for val in sorted_vals])
                        else:
                            sorted_query.append((key, vals))
                    query_string = urlencode(sorted_query)
                else:
                    query_string = parsed.query
            else:
                query_string = parsed.query
            
            # Rebuild URL with normalized components
            normalized = urlunparse((
                parsed.scheme,
                parsed.netloc if not lower_case else parsed.netloc.lower(),  # Only normalize host to lowercase when requested
                parsed.path,
                parsed.params,
                query_string,
                parsed.fragment
            ))
            
            str_value = normalized
        except Exception:
            # If URL parsing fails, continue with original string
            pass
    
    # Lower case conversion
    if lower_case:
        str_value = str_value.lower()
    
    return str_value

# =============================================================================
# DEDUPLICATION KEY GENERATION
# =============================================================================

def generate_dedup_key(
    item: Dict[str, Any],
    key_type: str,
    dedup_keys: Union[str, List[str]],
    normalize_config: Optional[Dict[str, Any]] = None
) -> str:
    """
    Generate a deduplication key from an item.
    
    Args:
        item: The item to generate a key for
        key_type: Type of key (single_field, composite_key, field_hash)
        dedup_keys: Field name(s) to use as the key
        normalize_config: Configuration for key normalization
        
    Returns:
        Generated deduplication key
    """
    normalize_config = normalize_config or {}
    
    if key_type == DedupKeyType.SINGLE_FIELD:
        # Single field deduplication
        if not isinstance(dedup_keys, str):
            raise ValueError("Single field dedup requires a string key name")
        
        if dedup_keys not in item:
            return ""
        
        value = item[dedup_keys]
        normalized = normalize_field_value(value, **normalize_config)
        return normalized
    
    elif key_type == DedupKeyType.COMPOSITE_KEY:
        # Composite key from multiple fields
        if not isinstance(dedup_keys, list):
            raise ValueError("Composite key dedup requires a list of field names")
        
        parts = []
        for field_name in dedup_keys:
            if field_name in item:
                value = item[field_name]
                normalized = normalize_field_value(value, **normalize_config)
                parts.append(normalized)
            else:
                parts.append("")
        
        # Join with a separator that's unlikely to appear in data
        return "|||" + "|||".join(parts) + "|||"
    
    elif key_type == DedupKeyType.FIELD_HASH:
        # Hash-based deduplication for privacy or large keys
        if not isinstance(dedup_keys, list):
            raise ValueError("Field hash dedup requires a list of field names")
        
        parts = []
        for field_name in dedup_keys:
            if field_name in item:
                value = item[field_name]
                normalized = normalize_field_value(value, **normalize_config)
                parts.append(normalized)
            else:
                parts.append("")
        
        # Create a hash of the concatenated values
        key_str = "|||".join(parts)
        return hashlib.sha256(key_str.encode('utf-8')).hexdigest()
    
    else:
        raise ValueError(f"Unknown dedup key type: {key_type}")

# =============================================================================
# DEDUPLICATION ENGINE
# =============================================================================

class DedupEngine:
    """
    Main deduplication engine that handles both run-scoped and persistent-scoped
    deduplication with dry-run support.
    
    Attributes:
        scope: Whether this engine is run-scoped or persistent-scoped
        dedup_keys: Field name(s) to use for deduplication
        key_type: Type of deduplication key (single_field, composite_key, field_hash)
        normalize_config: Configuration for key normalization
        repository: Optional repository for persistent-scoped mode
    """
    
    def __init__(
        self,
        dedup_keys: Union[str, List[str]],
        key_type: str = DedupKeyType.SINGLE_FIELD,
        normalize_config: Optional[Dict[str, Any]] = None,
        scope: str = DedupScope.RUN_SCOPED,
        repository: Optional[Any] = None
    ):
        """
        Initialize the deduplication engine.
        
        Args:
            dedup_keys: Field name(s) to use for deduplication
            key_type: Type of deduplication key
            normalize_config: Configuration for key normalization
            scope: Dedupulation scope (run_scoped or persistent_scoped)
            repository: Optional repository for querying existing keys in persistent mode
        """
        # Validate key_type first
        if key_type not in (DedupKeyType.SINGLE_FIELD, DedupKeyType.COMPOSITE_KEY, DedupKeyType.FIELD_HASH):
            raise ValueError(f"Invalid key_type: {key_type}. Must be one of {DedupKeyType.SINGLE_FIELD}, {DedupKeyType.COMPOSITE_KEY}, or {DedupKeyType.FIELD_HASH}")
        
        # Validate dedup_keys based on key_type (before auto-inference)
        if key_type == DedupKeyType.SINGLE_FIELD:
            if isinstance(dedup_keys, (list, tuple)):
                raise ValueError(f"For SINGLE_FIELD key_type, dedup_keys must be a string, not {type(dedup_keys).__name__}")
        elif key_type == DedupKeyType.COMPOSITE_KEY:
            if isinstance(dedup_keys, str):
                raise ValueError(f"For COMPOSITE_KEY key_type, dedup_keys must be a list/tuple of field names, not {type(dedup_keys).__name__}")
        
        # Auto-infer key_type based on dedup_keys if not explicitly provided
        # This allows convenience usage where the type is inferred from the data structure
        if key_type == DedupKeyType.SINGLE_FIELD:
            if isinstance(dedup_keys, (list, tuple)):
                key_type = DedupKeyType.COMPOSITE_KEY
        elif key_type == DedupKeyType.COMPOSITE_KEY:
            if isinstance(dedup_keys, str):
                key_type = DedupKeyType.SINGLE_FIELD
        
        self.dedup_keys = dedup_keys
        self.key_type = key_type
        self.normalize_config = normalize_config or {}
        self.scope = scope
        self.repository = repository
        
        # Track seen keys for run-scoped mode
        self._seen_keys: Set[str] = set()
    
    def _get_existing_keys(self) -> Set[str]:
        """
        Get existing keys from the repository (for persistent-scoped mode).
        
        Returns:
            Set of existing deduplication keys
        """
        if self.scope == DedupScope.PERSISTENT_SCOPED and self.repository:
            try:
                # Assume repository has a method to get all dedup keys
                return self.repository.get_all_dedup_keys()
            except AttributeError:
                raise ValueError(
                    "Repository must implement get_all_dedup_keys() for persistent-scoped mode"
                )
        return set()
    
    def _add_key_to_repository(self, key: str) -> None:
        """
        Add a key to the repository (for persistent-scoped mode).
        
        Args:
            key: The deduplication key to add
        """
        if self.scope == DedupScope.PERSISTENT_SCOPED and self.repository:
            try:
                # Assume repository has a method to add dedup keys
                self.repository.add_dedup_key(key)
            except AttributeError:
                raise ValueError(
                    "Repository must implement add_dedup_key() for persistent-scoped mode"
                )
    
    def deduplicate(
        self,
        items: List[Dict[str, Any]],
        dry_run: bool = False
    ) -> DedupResult:
        """
        Deduplicate a list of items.
        
        Args:
            items: List of items to deduplicate
            dry_run: If True, don't persist any state (even in persistent-scoped mode)
            
        Returns:
            Dict with keys:
            - unique_items: List of unique items
            - duplicate_items: List of duplicate items
            - duplicate_count: Number of duplicates found
            - warnings: List of warnings/errors
        """
        result = {
            'unique_items': [],
            'duplicate_items': [],
            'duplicate_count': 0,
            'warnings': []
        }
        
        if not items:
            return result
        
        # Get existing keys for persistent-scoped mode
        existing_keys = set()
        if self.scope == DedupScope.PERSISTENT_SCOPED and not dry_run:
            try:
                existing_keys = self._get_existing_keys()
            except Exception as e:
                result['warnings'].append(f"Failed to get existing keys: {str(e)}")
        
        # Process each item
        for idx, item in enumerate(items):
            try:
                # Generate the deduplication key
                dedup_key = generate_dedup_key(
                    item,
                    self.key_type,
                    self.dedup_keys,
                    self.normalize_config
                )
                
                # Check if this key has been seen before
                is_duplicate = (
                    dedup_key in self._seen_keys or
                    dedup_key in existing_keys
                )
                
                if is_duplicate:
                    result['duplicate_items'].append(item)
                    result['duplicate_count'] += 1
                else:
                    result['unique_items'].append(item)
                    

                # In dry-run mode, don't track or persist anything
                if not dry_run:
                    # Add to seen keys for future checks
                    self._seen_keys.add(dedup_key)
                    
                    # Persist to repository if in persistent mode
                    if self.scope == DedupScope.PERSISTENT_SCOPED:
                        try:
                            self._add_key_to_repository(dedup_key)
                        except Exception as e:
                            result['warnings'].append(
                                f"Failed to add key to repository: {str(e)}"
                            )
            
            except Exception as e:
                # If we can't generate a key, treat it as unique with a warning
                result['unique_items'].append(item)
                result['warnings'].append(
                    f"Failed to deduplicate item {idx}: {str(e)}"
                )
        
        return result
    
    def clear_run_state(self) -> None:
        """
        Clear the run-scoped state (seen keys).
        Useful for testing or resetting between operations.
        """
        self._seen_keys.clear()

# =============================================================================
# FACTORY FUNCTIONS FOR CONVENIENCE
# =============================================================================

def create_run_scoped_dedup(
    dedup_keys: Union[str, List[str]],
    key_type: str = DedupKeyType.SINGLE_FIELD,
    normalize_config: Optional[Dict[str, Any]] = None
) -> DedupEngine:
    """
    Create a run-scoped deduplication engine.
    
    Args:
        dedup_keys: Field name(s) to use for deduplication
        key_type: Type of deduplication key
        normalize_config: Configuration for key normalization
        
    Returns:
        Configured DedupEngine instance
    """
    return DedupEngine(
        dedup_keys=dedup_keys,
        key_type=key_type,
        normalize_config=normalize_config,
        scope=DedupScope.RUN_SCOPED
    )

def create_persistent_scoped_dedup(
    dedup_keys: Union[str, List[str]],
    repository: Any,
    key_type: str = DedupKeyType.SINGLE_FIELD,
    normalize_config: Optional[Dict[str, Any]] = None
) -> DedupEngine:
    """
    Create a persistent-scoped deduplication engine.
    
    Args:
        dedup_keys: Field name(s) to use for deduplication
        repository: Repository for querying/persisting keys
        key_type: Type of deduplication key
        normalize_config: Configuration for key normalization
        
    Returns:
        Configured DedupEngine instance
    """
    return DedupEngine(
        dedup_keys=dedup_keys,
        key_type=key_type,
        normalize_config=normalize_config,
        scope=DedupScope.PERSISTENT_SCOPED,
        repository=repository
    )

# =============================================================================
# UTILITY FUNCTIONS FOR INTEGRATION
# =============================================================================

def create_normalize_config(
    trim: bool = True,
    lower_case: bool = False,
    sort_url_query: bool = False,
    remove_tracking_params: bool = False
) -> Dict[str, Any]:
    """
    Create a normalization configuration dictionary.
    
    Args:
        trim: Whether to strip whitespace (default: True)
        lower_case: Whether to convert strings to lowercase (default: False)
        sort_url_query: Whether to sort URL query parameters (default: False)
        remove_tracking_params: Whether to remove tracking parameters from URLs (default: False)
        
    Returns:
        Dictionary suitable for use in normalize_config parameter
    """
    return {
        'trim': trim,
        'lower_case': lower_case,
        'sort_url_query': sort_url_query,
        'remove_tracking_params': remove_tracking_params
    }
