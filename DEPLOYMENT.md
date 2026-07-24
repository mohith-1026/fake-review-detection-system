# Deployment Guide

## Production Deployment Checklist

### 1. Environment Setup

```bash
# Copy environment example
cp .env.example .env

# Edit .env with production values
# IMPORTANT: Change SECRET_KEY to a strong random value
# Set FLASK_ENV=production
# Set SESSION_COOKIE_SECURE=True
```

### 2. Database Setup

The SQLite database will be created automatically on first run. For production, consider:

- Back up the database regularly
- Use PostgreSQL for better concurrency (requires code changes)
- Set proper file permissions

### 3. Redis Setup

#### Using Docker Compose (Recommended)
```bash
docker-compose up -d
```

#### Using System Redis
```bash
# Install Redis
sudo apt-get install redis-server  # Ubuntu/Debian
sudo yum install redis             # CentOS/RHEL

# Start Redis
sudo systemctl start redis
sudo systemctl enable redis
```

### 4. Application Startup

#### Using Gunicorn (Production)
```bash
gunicorn --bind 0.0.0.0:5000 --workers 4 --threads 2 --timeout 120 app:app
```

#### Using the Production Script
```bash
python run_production.py
```

#### Using Docker
```bash
docker-compose up --build
```

### 5. Security Considerations

- **SECRET_KEY**: Must be set to a strong random value in production
- **HTTPS**: Use reverse proxy (nginx/Apache) with SSL/TLS
- **Firewall**: Restrict access to ports 5000 and 6379
- **Updates**: Keep dependencies updated regularly
- **Backups**: Regular database backups

### 6. Monitoring

- Check `app.log` for application logs
- Monitor Redis memory usage
- Track database size
- Set up error monitoring (Sentry, etc.)

### 7. Scaling

For higher traffic:
- Increase Gunicorn workers
- Use PostgreSQL instead of SQLite
- Add Redis clustering
- Implement load balancing
- Use CDN for static assets

### 8. Reverse Proxy Configuration (Nginx Example)

```nginx
server {
    listen 80;
    server_name your-domain.com;
    
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### 9. SSL/TLS Setup

Use Let's Encrypt with certbot:
```bash
sudo apt-get install certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.com
```

## Troubleshooting

### Application won't start
- Check SECRET_KEY is set
- Verify Redis is running
- Check database file permissions
- Review app.log for errors

### High memory usage
- Reduce Gunicorn workers
- Clear Redis cache: `redis-cli FLUSHDB`
- Review database size

### Slow performance
- Check Redis connection
- Review database queries
- Consider upgrading to PostgreSQL
- Add caching headers

## Backup Strategy

### Database Backup
```bash
cp reviews.db reviews.db.backup.$(date +%Y%m%d)
```

### Automated Backup Script
```bash
#!/bin/bash
BACKUP_DIR="/backups"
DATE=$(date +%Y%m%d_%H%M%S)
cp reviews.db "$BACKUP_DIR/reviews.db.$DATE"
# Keep only last 7 days
find "$BACKUP_DIR" -name "reviews.db.*" -mtime +7 -delete
```
