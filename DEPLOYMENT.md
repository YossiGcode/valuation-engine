# Production Deployment Guide

**⚠️ CRITICAL: Read this entire guide before deploying to production.**

This application requires **mandatory security hardening** before public deployment. This guide covers all critical, high, and medium-priority issues that must be addressed.

---

## Critical Issues (Must Fix)

### 1. CORS Configuration
**Problem**: Backend is hardcoded to allow only `localhost:3000`.  
**Fix**: Set environment variable before deployment:
```bash
# .env (server only, not committed)
ENVIRONMENT=production
CORS_ALLOWED_ORIGINS=https://yourdomain.com,https://www.yourdomain.com
```

**Verification**: Test from your production domain:
```bash
curl -H "Origin: https://yourdomain.com" http://your-server:8000/health
```

### 2. TLS/HTTPS Configuration
**Problem**: No HTTPS configured. All traffic is plain HTTP.  
**Solution**: Use a reverse proxy with TLS termination (recommended):

#### Option A: Nginx + Let's Encrypt (Recommended)
```nginx
server {
    listen 443 ssl http2;
    server_name yourdomain.com;

    ssl_certificate /etc/letsencrypt/live/yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/yourdomain.com/privkey.pem;

    # Modern TLS config
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;
    ssl_prefer_server_ciphers on;

    location / {
        proxy_pass http://frontend:3000;
    }

    location /api {
        proxy_pass http://backend:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

# Redirect HTTP to HTTPS
server {
    listen 80;
    server_name yourdomain.com;
    return 301 https://$server_name$request_uri;
}
```

#### Option B: Cloud Load Balancer (AWS ALB, GCP Load Balancer, etc.)
Use your cloud provider's TLS termination.

### 3. Backend Port Exposure
**Problem**: Port 8000 is exposed directly to the internet.  
**Fix**: Update `docker-compose.yml`:
```yaml
backend:
  image: valuation-engine-backend
  # REMOVE: ports:
  #   - "8000:8000"
  # INSTEAD: Only expose to internal network
  expose:
    - "8000"
  networks:
    - internal

networks:
  internal:
    internal: true  # Not accessible from host
```

Frontend (nginx) should proxy to backend via internal network, not the internet.

---

## High Priority (Security/Stability)

### 4. Rate Limiting
**Status**: ✅ Already implemented via slowapi  
**Config**: Default is 100 requests/minute per IP  
**Customize** in `.env` if needed (currently hard-coded in main.py)

### 5. API Key Authentication
**Status**: ✅ Optional, configurable  
**Enable in production**:
```bash
# .env
API_KEY_HEADER=your-secret-api-key-here
```

**Usage**: All requests must include:
```bash
curl -H "X-API-Key: your-secret-api-key-here" https://yourdomain.com/api/v1/health
```

### 6. Sensitivity Grid DoS Cap
**Status**: ✅ Already implemented  
**Limit**: Maximum 20×20 = 400 cells per request  
**How it works**: Requests exceeding 400 cells are rejected with HTTP 400

### 7. Error Sanitization
**Status**: ✅ Already implemented  
**What changed**: Error messages no longer leak stack traces or internal details  
**Example**: Instead of "Failed to fetch EDGAR: KeyError: 'Revenue'", users see "Unable to fetch financial data. Please verify the ticker and try again."

---

## Medium Priority (Configuration & Scale)

### 8. Ticker Input Validation
**Status**: ✅ Already implemented  
**Rules**: 1-10 chars, uppercase alphanumeric + `.` and `-`  
**Rejects**: Invalid tickers with HTTP 400

### 9. Production Documentation
**Status**: ✅ Auto-disable `/docs` and `/redoc` in production  
**How**: Set `ENVIRONMENT=production`  
**Verification**: Visit `https://yourdomain.com/docs` → should return 404

### 10. SEC User-Agent Email
**Status**: ✅ Now configurable  
**MUST DO**: Replace placeholder before deployment
```bash
# .env
SEC_USER_AGENT=valuation-engine admin@youremail.com
```
**Why**: SEC will ban IPs using placeholder "example.com" emails

### 11. In-Memory Cache Scaling
**Current**: Single-worker process-local cache  
**For production**:
- Option A: Run with `--workers 1` (single process)
- Option B: Migrate to Redis (see `backend/cache/cache.py` for TODO)

**If using multiple workers without shared cache**: Each worker has its own cache, defeating its purpose.

---

## Pre-Deployment Checklist

- [ ] Set `ENVIRONMENT=production`
- [ ] Set `CORS_ALLOWED_ORIGINS` to your production domain
- [ ] Set `SEC_USER_AGENT` to your real email address
- [ ] Set `API_KEY_HEADER` (recommended) or document that API is public
- [ ] Configure TLS (nginx, cloud LB, or reverse proxy)
- [ ] Set `docker-compose.yml` backend port to internal-only (remove `ports:`, use `expose:`)
- [ ] Test CORS from your production domain
- [ ] Test rate limiting: `for i in {1..101}; do curl ...; done` → 101st request should fail
- [ ] Test API key: requests without `X-API-Key` should fail (if enabled)
- [ ] Verify `/docs` is not accessible in production
- [ ] Set up log rotation for stdout/stderr
- [ ] Configure database backups (if using persistent storage)
- [ ] Set up monitoring/alerting for:
  - API availability (`/health` endpoint)
  - Error rates
  - SEC EDGAR fetch failures
  - Rate limit hits

---

## Example .env for Production

```bash
ENVIRONMENT=production
CORS_ALLOWED_ORIGINS=https://yourdomain.com,https://www.yourdomain.com
API_KEY_HEADER=generate-a-strong-random-key-here
SEC_USER_AGENT=valuation-engine admin@youremail.com
FMP_API_KEY=your_fmp_api_key_here
ANTHROPIC_API_KEY=your_anthropic_api_key_here
```

---

## Health Check

Once deployed, verify:

```bash
# 1. Health check (should return 200)
curl https://yourdomain.com/api/v1/health

# 2. CORS works (should NOT have CORS error)
curl -H "Origin: https://yourdomain.com" https://yourdomain.com/api/v1/health

# 3. API key required (should fail if API_KEY_HEADER is set)
curl https://yourdomain.com/api/v1/financials/AAPL
# Should return 403 or 422, not 200

# 4. With API key (should work)
curl -H "X-API-Key: your-api-key" https://yourdomain.com/api/v1/financials/AAPL

# 5. Docs disabled (should return 404)
curl https://yourdomain.com/docs
```

---

## Known Limitations

- **Market price**: Yahoo Finance (no API key). Degraded if unavailable.
- **EDGAR rate limits**: SEC limits requests. See logs if hitting rate limits.
- **In-memory cache**: Resets on redeploy. No persistent cache (yet).
- **Email notifications**: Not configured. Set up monitoring separately.

---

## Support & Questions

See `README.md` for architecture overview and API documentation.
