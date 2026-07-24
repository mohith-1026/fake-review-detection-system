#!/usr/bin/env python3
"""
Production startup script for ReviewPulse
"""
import os
import sys
from config import get_config, logger

# Load configuration
config = get_config()

# Set Flask environment
os.environ['FLASK_ENV'] = config.FLASK_ENV
os.environ['SECRET_KEY'] = config.SECRET_KEY

logger.info(f"Starting ReviewPulse in {config.FLASK_ENV} mode")
logger.info(f"Database path: {config.DATABASE_PATH}")
logger.info(f"Redis URL: {config.REDIS_URL}")

try:
    from app import app, socketio
    
    # Production server configuration
    if config.FLASK_ENV == 'production':
        logger.info("Using production server configuration")
        socketio.run(
            app,
            host=config.HOST,
            port=config.PORT,
            debug=False,
            use_reloader=False,
            log_output=True
        )
    else:
        logger.info("Using development server configuration")
        socketio.run(
            app,
            host=config.HOST,
            port=config.PORT,
            debug=True,
            use_reloader=True
        )
except Exception as e:
    logger.error(f"Failed to start application: {e}")
    sys.exit(1)
