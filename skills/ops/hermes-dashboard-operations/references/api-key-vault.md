# API Key Vault — Hermes Dashboard

Fernet encryption, masked display, and API key management.

## Architecture

### Encryption
- **Algorithm**: Fernet (AES-128-CBC + HMAC-SHA256)
- **Master Key**: Generated on first run, stored at `~/.hermes/runtime/state/.vault_key` (0600 perms)
- **Storage**: Encrypted JSON at `~/.hermes/runtime/state/vault.enc`

### Key Structure
```python
# Vault entry
{
    "provider": "NVIDIA",
    "key_name": "API_KEY",
    "encrypted_value": "gAAAAABl...",  # Fernet encrypted
    "created_at": "2026-11-17T10:00:00Z",
    "updated_at": "2026-11-17T10:00:00Z"
}
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/vault/get` | GET | List all keys (masked) |
| `/api/vault/set` | POST | Add/update key |
| `/api/vault/delete` | POST | Delete key |
| `/api/vault/test` | POST | Test key validity |
| `/api/vault/reload` | POST | Reload from disk |

## Masked Display
On GET, values shown as: `abcd...1234` (first 4 + last 4 chars)

## Supported Providers
- NVIDIA
- NOUS
- OpenAI
- Anthropic
- Google (Gemini)
- xAI
- Custom (free text)

## Thread Safety
- `threading.Lock` for all vault operations
- Atomic write: write to temp file → rename

## CLI Usage
```bash
# Test key
curl -X POST http://localhost:8082/api/vault/test \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:8082" \
  -d '{"provider": "NVIDIA", "key_name": "API_KEY"}'

# Set key
curl -X POST http://localhost:8082/api/vault/set \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:8082" \
  -d '{"provider": "NVIDIA", "key_name": "API_KEY", "key_value": "sk-..."}'
```

## Security Notes
- Master key file permissions: 0600 (owner read/write only)
- Never log actual key values
- Keys encrypted at rest, decrypted only in memory for API calls
- HTTPS required for production (Caddy provides this)