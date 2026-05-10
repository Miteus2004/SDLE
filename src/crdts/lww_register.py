import time
from typing import Any, Dict

class LWWRegister:
    """
    Last-Write-Wins Register CRDT
    Most recent value wins
    """
    def __init__(self, node_id: str, initial_value: Any = None):
        self.node_id = node_id
        self.value = initial_value
        self.timestamp = time.time_ns() if initial_value is not None else 0
        
    def set(self, new_value: Any) -> None:
        self.value = new_value
        self.timestamp = time.time_ns()
    
    def get(self) -> Any:
        return self.value
    
    def merge(self, other: 'LWWRegister') -> None:
        if other.timestamp > self.timestamp:
            self.value = other.value
            self.timestamp = other.timestamp
        elif other.timestamp == self.timestamp and other.node_id > self.node_id:
            self.value = other.value
            self.timestamp = other.timestamp
    
    def to_dict(self) -> Dict:
        return {
            'value': self.value,
            'timestamp': self.timestamp,
            'node_id': self.node_id
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'LWWRegister':
        register = cls(data['node_id'])
        register.value = data['value']
        register.timestamp = data['timestamp']
        return register
    
    def __repr__(self) -> str:
        return f"LWWRegister(value={self.value}, ts={self.timestamp}, node={self.node_id})"
    