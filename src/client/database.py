import sqlite3
from datetime import datetime
import uuid
from contextlib import contextmanager

class Database:
    def __init__(self, db_path='shopping_lists.db'):
        self.db_path = db_path
        self.init_db()
    
    @contextmanager
    def get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row 
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    
    def init_db(self):
        with self.get_connection() as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS lists (
                    list_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    items_awmap_state TEXT DEFAULT '{}',
                    created_at TIMESTAMP NOT NULL,
                    last_modified TIMESTAMP NOT NULL
                )
            ''')
            
            conn.execute('''
                CREATE TABLE IF NOT EXISTS sync_metadata (
                    record_id TEXT PRIMARY KEY,
                    record_type TEXT NOT NULL,
                    timestamp TIMESTAMP NOT NULL,
                    node_id TEXT NOT NULL
                )
            ''')
