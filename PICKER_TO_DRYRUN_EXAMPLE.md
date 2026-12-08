# Picker Session to Dry-Run Payload Conversion

## Overview

The `POST /api/v1/picker/sessions/{session_id}/to-dry-run-payload` endpoint now supports generating dry-run preview payloads based on partially selected fields.

## Changes Summary

### 1. Request Schema Extension

Added a new request body schema `DryRunPayloadRequest` with an optional `allow_partial` field:

```python
class DryRunPayloadRequest(BaseModel):
    """转换为Dry-Run负载的请求参数"""
    allow_partial: bool = False  # 默认值为False，保持向后兼容
```

### 2. Validation Logic

The endpoint now implements two validation modes:

#### Mode 1: Default Behavior (`allow_partial=False`)
- **Request**: Empty body `{}` or explicit `{"allow_partial": false}`
- **Validation**: Session must have status `"completed"` (all fields selected)
- **Response on failure**: HTTP 400 with message `"Session not completed yet..."`

#### Mode 2: Partial Conversion (`allow_partial=True`)
- **Request**: `{"allow_partial": true}`
- **Validation**: Session must have at least one selector picked
- **Response on failure**: HTTP 400 with message `"No selectors picked yet"`
- **Response on success**: Dry-run payload containing only the currently selected fields

### 3. Backward Compatibility

The implementation maintains full backward compatibility:
- Default value of `allow_partial=False` ensures existing calls work unchanged
- Empty request bodies `{}` are treated as `allow_partial=False`
- All existing functionality remains intact

## Usage Examples

### Example 1: Default Behavior (Backward Compatible)

```bash
POST /api/v1/picker/sessions/abc123/to-dry-run-payload
# Empty body or no body at all
```

**Response**: HTTP 400 if session not completed, HTTP 200 with full payload if completed

### Example 2: Partial Preview

```bash
POST /api/v1/picker/sessions/abc123/to-dry-run-payload
Content-Type: application/json

{
  "allow_partial": true
}
```

**Response**: HTTP 400 if no selectors picked, HTTP 200 with partial payload (only selected fields) if at least one selector exists

### Example 3: Explicit False

```bash
POST /api/v1/picker/sessions/abc123/to-dry-run-payload
Content-Type: application/json

{
  "allow_partial": false
}
```

**Response**: Same as default behavior (requires completed session)

## Implementation Details

### Code Changes in `src/api/v1/endpoints/picker_routes.py`

1. **Added new request schema** (line 57-59):
   ```python
   class DryRunPayloadRequest(BaseModel):
       """转换为Dry-Run负载的请求参数"""
       allow_partial: bool = False
   ```

2. **Updated endpoint signature** (line 166):
   ```python
   def convert_session_to_dry_run_payload(session_id: str, request: DryRunPayloadRequest = DryRunPayloadRequest()):
   ```

3. **Added validation logic** (lines 195-209):
   ```python
   # 检查会话状态
   if request.allow_partial:
       # 允许部分字段：至少需要一个已选字段
       if len(session["selectors"]) == 0:
           raise HTTPException(
               status_code=400,
               detail="No selectors picked yet"
           )
   else:
       # 默认行为：要求会话完成
       if session["status"] != "completed":
           raise HTTPException(
               status_code=400,
               detail=f"Session not completed yet (current status: {session['status']})"
           )
   ```

## Testing

Comprehensive test cases have been added in `test/test_picker_routes.py`:

1. ✅ Default behavior with incomplete session returns 400
2. ✅ Partial mode with no selectors returns 400
3. ✅ Partial mode with selectors returns 200 with partial payload
4. ✅ Explicit allow_partial=False behaves like default
5. ✅ Completed sessions work in both modes

## Benefits

1. **Early Feedback**: Users can preview dry-run results as they select fields
2. **Iterative Development**: No need to complete all selections before testing
3. **Backward Compatible**: Existing integrations continue to work without changes
4. **Clear Error Messages**: Specific feedback for different failure scenarios
