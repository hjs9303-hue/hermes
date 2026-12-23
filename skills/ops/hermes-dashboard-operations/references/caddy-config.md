# Caddy Production Config — Hermes Dashboard

Production Caddyfile with auto HTTPS, compression, security headers, and WebSocket support.

## Main Caddyfile
```caddyfile
# HTTP → HTTPS redirect (automatic with valid domain)
# Caddy provisions Let's Encrypt certificates automatically

hermes.yourdomain.com {
    # Reverse proxy to dashboard backend
    reverse_proxy 192.168.x.x:8082 {
        # WebSocket support
        header_upgrade {
            Connection "upgrade"
            Upgrade "websocket"
        }
    }

    # Compression
    encode gzip zstd

    # Security headers
    header {
        # HSTS (1 year, include subdomains, preload)
        Strict-Transport-Security "max-age=31536000; includeSubDomains; preload"
        
        # Prevent MIME sniffing
        X-Content-Type-Options "nosniff"
        
        # Prevent clickjacking
        X-Frame-Options "DENY"
        
        # Referrer policy
        Referrer-Policy "strict-origin-when-cross-origin"
        
        # CSP for dashboard
        Content-Security-Policy "default-src 'self' https: wss:; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://telegram.org; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; font-src 'self' data: https://cdn.jsdelivr.net; connect-src 'self' https: wss:; img-src 'self' data: https:; frame-ancestors 'self' https://web.telegram.org;"
        
        # Permissions policy
        Permissions-Policy "accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), microphone=(), payment=(), usb=()"
    }

    # Static file caching (dashboard assets)
    @static {
        path /manifest.json /sw.js /favicon.ico /robots.txt
        path /assets/* /static/*
    }
    header @static Cache-Control "public, max-age=31536000, immutable"

    # Health check endpoint (no auth, no rate limit)
    @health path /health
    handle @health {
        respond "OK" 200
    }

    # Rate limiting for API (optional)
    # ratelimit {
    #     zone api {
    #         key {remote}
    #         events 100
    #         window 1m
    #     }
    # }
    # handle /api/* {
    #     ratelimit api
    # }
}
```

## Local Development Caddyfile
```caddyfile
:80 {
    @dockge host dockge.local
    reverse_proxy @dockge localhost:5001

    @n8n host n8n.local
    reverse_proxy @n8n localhost:5678

    @paperless host paperless.local
    reverse_proxy @paperless localhost:8000

    @hermes host hermes.local
    reverse_proxy @hermes 192.168.x.x:8082

    # HTTPS for local (self-signed)
    tls internal
}
```

## WebSocket Proxy Notes
- Caddy automatically upgrades HTTP to WebSocket when `Upgrade: websocket` header present
- No extra config needed for `ws://` → `ws://` proxy
- For WSS (TLS), ensure backend supports WebSocket over TLS or use `reverse_proxy 127.0.0.1:8083` with TLS termination at Caddy

## Compression
- `gzip`: Universal compatibility
- `zstd`: Better compression ratio, supported by modern browsers
- Applied automatically to JSON, HTML, CSS, JS, WebSocket frames

## Security Headers Explained
| Header | Purpose |
|--------|---------|
| `Strict-Transport-Security` | Force HTTPS for 1 year |
| `X-Content-Type-Options` | Prevent MIME sniffing |
| `X-Frame-Options` | Prevent clickjacking |
| `Referrer-Policy` | Control referrer info |
| `Content-Security-Policy` | Control resource loading |
| `Permissions-Policy` | Disable unused browser APIs |

## CSP for Dashboard
Allows:
- `self` for same-origin resources
- `https:` for external APIs (Caddy proxy, etc.)
- `wss:` for secure WebSocket
- `https://cdn.jsdelivr.net` for Pretendard font
- `https://telegram.org` for Telegram WebApp SDK
- `'unsafe-inline'` for inline styles/scripts (dashboard uses them)
- `data:` for inline images/icons

## Deployment
```bash
# Copy to Caddy config
sudo cp Caddyfile /etc/caddy/Caddyfile

# Validate syntax
sudo caddy validate --config /etc/caddy/Caddyfile

# Reload
sudo systemctl reload caddy
# OR
sudo docker exec caddy caddy reload --config /etc/caddy/Caddyfile
```

## Troubleshooting
| Issue | Fix |
|-------|-----|
| Cert not issued | Check DNS A record points to server, port 80/443 open |
| WebSocket fails | Ensure `header_upgrade` block in reverse_proxy |
| CSP blocks resources | Check browser console, add sources to CSP |
| HSTS not working | Ensure valid cert, check `max-age` |