"""
Database-backed Celery Broker for Redis Fallback

Implements a minimal Celery broker transport using PostgreSQL.
Used when Redis is unavailable (circuit breaker open).

Based on Celery's broker transport interface.
"""

import os
import json
import logging
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from contextlib import contextmanager

from sqlalchemy import text, event
from sqlalchemy.exc import OperationalError

from flask import current_app, has_app_context
from app.extensions import db

logger = logging.getLogger(__name__)


class DatabaseBrokerTransport:
    """
    Celery transport implementation using PostgreSQL.
    
    Provides basic queue operations: publish, consume, ack.
    Not a full Celery transport - only implements what's needed for fallback.
    """
    
    def __init__(self, client, **kwargs):
        self.client = client
        self.app = kwargs.get('app')
        self._queue_prefix = 'celery_'
        self._lock = threading.Lock()
        self._initialized = False
    
    def _get_app(self):
        """Get Flask app context."""
        if self.app:
            return self.app
        if has_app_context():
            return current_app
        return None
    
    @contextmanager
    def _app_context(self):
        """Ensure we have an app context."""
        app = self._get_app()
        if app:
            with app.app_context():
                yield
        else:
            # Try to get app from extensions
            from app.extensions import db as ext_db
            if hasattr(ext_db, 'get_app'):
                with ext_db.get_app().app_context():
                    yield
            else:
                raise RuntimeError("No Flask app context available for database broker")
    
    def _ensure_tables(self):
        """Create queue tables if they don't exist."""
        if self._initialized:
            return
        
        with self._app_context():
            with self._lock:
                if self._initialized:
                    return
                
                try:
                    db.session.execute(text("""
                        CREATE TABLE IF NOT EXISTS celery_fallback_queue (
                            id BIGSERIAL PRIMARY KEY,
                            queue_name VARCHAR(255) NOT NULL,
                            message_body TEXT NOT NULL,
                            priority INTEGER DEFAULT 0,
                            created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                            expires_at TIMESTAMP WITH TIME ZONE,
                            processed BOOLEAN DEFAULT FALSE,
                            worker_id VARCHAR(255)
                        );
                        CREATE INDEX IF NOT EXISTS idx_celery_queue_name 
                        ON celery_fallback_queue(queue_name, processed, created_at);
                    """))
                    db.session.commit()
                    self._initialized = True
                    logger.info("Initialized Celery fallback queue tables")
                except Exception as e:
                    logger.error(f"Failed to initialize fallback queue tables: {e}")
                    db.session.rollback()
    
    def _encode_message(self, message: Any) -> str:
        """Encode message for storage."""
        if isinstance(message, str):
            return message
        return json.dumps(message, default=str)
    
    def _decode_message(self, message_body: str) -> Any:
        """Decode message from storage."""
        try:
            return json.loads(message_body)
        except (json.JSONDecodeError, TypeError):
            return message_body
    
    def publish(self, queue: str, message: Any, priority: int = 0, ttl: int = None) -> bool:
        """Publish a message to the queue."""
        self._ensure_tables()
        
        with self._app_context():
            try:
                expires_at = None
                if ttl:
                    expires_at = datetime.utcnow() + timedelta(seconds=ttl)
                
                db.session.execute(text("""
                    INSERT INTO celery_fallback_queue (queue_name, message_body, priority, expires_at)
                    VALUES (:queue, :message, :priority, :expires_at)
                """), {
                    'queue': queue,
                    'message': self._encode_message(message),
                    'priority': priority,
                    'expires_at': expires_at,
                })
                db.session.commit()
                return True
            except Exception as e:
                logger.error(f"Failed to publish to fallback queue '{queue}': {e}")
                db.session.rollback()
                return False
    
    def consume(self, queue: str, worker_id: str = None, limit: int = 10) -> List[Dict]:
        """Consume messages from the queue."""
        self._ensure_tables()
        
        if not worker_id:
            import socket
            worker_id = f"{socket.gethostname()}-{os.getpid()}"
        
        with self._app_context():
            try:
                result = db.session.execute(text("""
                    UPDATE celery_fallback_queue
                    SET processed = TRUE, worker_id = :worker_id
                    WHERE id IN (
                        SELECT id FROM celery_fallback_queue
                        WHERE queue_name = :queue
                          AND processed = FALSE
                          AND (expires_at IS NULL OR expires_at > NOW())
                        ORDER BY priority DESC, created_at ASC
                        LIMIT :limit
                        FOR UPDATE SKIP LOCKED
                    )
                    RETURNING id, message_body, priority, created_at
                """), {
                    'queue': queue,
                    'worker_id': worker_id,
                    'limit': limit,
                })
                db.session.commit()
                
                messages = []
                for row in result:
                    messages.append({
                        'id': row.id,
                        'body': self._decode_message(row.message_body),
                        'priority': row.priority,
                        'created_at': row.created_at,
                    })
                return messages
            except Exception as e:
                logger.error(f"Failed to consume from fallback queue '{queue}': {e}")
                db.session.rollback()
                return []
    
    def ack(self, queue: str, message_ids: List[int]) -> bool:
        """Acknowledge messages (already marked processed in consume)."""
        # In our implementation, messages are marked processed during consume
        # This is a no-op but kept for interface compatibility
        return True
    
    def get_queue_stats(self) -> Dict:
        """Get queue statistics."""
        self._ensure_tables()
        
        with self._app_context():
            try:
                result = db.session.execute(text("""
                    SELECT queue_name, 
                           COUNT(*) FILTER (WHERE processed = FALSE) as pending,
                           COUNT(*) FILTER (WHERE processed = TRUE) as processed
                    FROM celery_fallback_queue
                    WHERE expires_at IS NULL OR expires_at > NOW()
                    GROUP BY queue_name
                """))
                return {row.queue_name: {'pending': row.pending, 'processed': row.processed} for row in result}
            except Exception:
                return {}


class DatabaseBroker:
    """
    Celery broker using database transport.
    
    Usage:
        broker = DatabaseBroker(app)
        broker.publish('queue_name', {'task': 'mytask', 'args': []})
        messages = broker.consume('queue_name')
    """
    
    def __init__(self, app=None):
        self.app = app
        self.transport = None
    
    def init_app(self, app):
        self.app = app
        self.transport = DatabaseBrokerTransport(self.app)
        if app:
            with app.app_context():
                self.transport._ensure_tables()
    
    def publish(self, queue: str, message: Any, priority: int = 0, ttl: int = None) -> bool:
        """Publish a message to the queue."""
        if not self.transport:
            self.transport = DatabaseBrokerTransport(self.app)
        return self.transport.publish(queue, message, priority, ttl)
    
    def consume(self, queue: str, worker_id: str = None, limit: int = 10) -> List[Dict]:
        """Consume messages from the queue."""
        if not self.transport:
            self.transport = DatabaseBrokerTransport(self.app)
        return self.transport.consume(queue, worker_id, limit)
    
    def ack(self, queue: str, message_ids: List[int]) -> bool:
        """Acknowledge messages."""
        if not self.transport:
            self.transport = DatabaseBrokerTransport(self.app)
        return self.transport.ack(queue, message_ids)
    
    def get_queue_stats(self) -> Dict:
        """Get queue statistics."""
        if not self.transport:
            self.transport = DatabaseBrokerTransport(self.app)
        return self.transport.get_queue_stats()


# Celery Transport Class for kombu
class DatabaseTransport:
    """
    Kombu transport for Celery using database broker.
    
    Register as: 'app.utils.celery_db_broker.DatabaseTransport'
    """
    
    def __init__(self, client, **kwargs):
        self.client = client
        self.app = kwargs.get('app')
        self._transport = DatabaseBrokerTransport(self.app)
    
    def establish_connection(self):
        """Establish connection (no-op for database)."""
        self._transport._ensure_tables()
        return self
    
    def close(self):
        """Close connection (no-op for database)."""
        pass
    
    def _get_queue(self, queue: str) -> str:
        """Normalize queue name."""
        return f"celery_{queue}"
    
    def _put(self, queue: str, message: Any, **kwargs):
        """Put message on queue."""
        return self._transport.publish(self._get_queue(queue), message, **kwargs)
    
    def _get(self, queue: str, **kwargs):
        """Get message from queue."""
        return self._transport.consume(self._get_queue(queue), **kwargs)
    
    def _ack(self, queue: str, message: Any):
        """Acknowledge message."""
        return self._transport.ack(self._get_queue(queue), message)
    
    def _purge(self, queue: str):
        """Purge queue."""
        with self._app_context():
            try:
                db.session.execute(text("""
                    DELETE FROM celery_fallback_queue
                    WHERE queue_name = :queue AND processed = FALSE
                """), {'queue': self._get_queue(queue)})
                db.session.commit()
            except Exception as e:
                logger.error(f"Failed to purge queue '{queue}': {e}")
                db.session.rollback()
    
    def _size(self, queue: str) -> int:
        """Get queue size."""
        self._ensure_tables()
        with self._app_context():
            try:
                result = db.session.execute(text("""
                    SELECT COUNT(*) FROM celery_fallback_queue
                    WHERE queue_name = :queue AND processed = FALSE
                    AND (expires_at IS NULL OR expires_at > NOW())
                """), {'queue': self._get_queue(queue)})
                return result.scalar() or 0
            except Exception:
                return 0
    
    def _ensure_tables(self):
        self._transport._ensure_tables()
    
    def _app_context(self):
        return self._transport._app_context()


# Register the transport with kombu
def register_database_transport():
    """Register database transport with kombu."""
    from kombu.transport import register_transport
    register_transport(
        'database',
        'app.utils.celery_db_broker.DatabaseTransport',
    )


# For direct use without Celery
def get_database_broker(app=None):
    """Get or create database broker instance."""
    if not hasattr(get_database_broker, '_instance'):
        get_database_broker._instance = DatabaseBroker(app)
    elif app and not get_database_broker._instance.app:
        get_database_broker._instance.init_app(app)
    return get_database_broker._instance