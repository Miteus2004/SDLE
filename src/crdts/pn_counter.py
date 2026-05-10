from typing import Dict


class PNCounter:
    """
    Positive-Negative Counter CRDT
    Allows increment and decrement operations
    """
    
    def __init__(self, node_id: str):
        self.node_id = node_id
        self.increments: Dict[str, int] = {}  # P: positive increments
        self.decrements: Dict[str, int] = {}  # N: negative decrements
    
    def increment(self, delta: int = 1) -> None:
        if delta < 0:
            raise ValueError("Delta must be positive for increment.")
        
        current = self.increments.get(self.node_id, 0)
        self.increments[self.node_id] = current + delta
    
    def decrement(self, delta: int = 1) -> None:
        if delta < 0:
            raise ValueError("Delta must be positive for decrement.")
        
        current = self.decrements.get(self.node_id, 0)
        self.decrements[self.node_id] = current + delta
    
    def value(self) -> int:
        total_increments = sum(self.increments.values())
        total_decrements = sum(self.decrements.values())
        return total_increments - total_decrements
    
    def merge(self, other: 'PNCounter') -> None:
        # Merge increments (P): max per node
        for node_id, count in other.increments.items():
            current = self.increments.get(node_id, 0)
            self.increments[node_id] = max(current, count)
        
        # Merge decrements (N): max per node
        for node_id, count in other.decrements.items():
            current = self.decrements.get(node_id, 0)
            self.decrements[node_id] = max(current, count)
    
    def to_dict(self) -> Dict:
        return {
            'node_id': self.node_id,
            'increments': self.increments.copy(),
            'decrements': self.decrements.copy()
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'PNCounter':
        counter = cls(data['node_id'])
        counter.increments = data.get('increments', {})
        counter.decrements = data.get('decrements', {})
        return counter
    
    def __repr__(self) -> str:
        return f"PNCounter(value={self.value()}, P={self.increments}, N={self.decrements})"
