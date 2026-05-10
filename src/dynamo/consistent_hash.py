import hashlib
from typing import List, Dict, Tuple
from bisect import bisect_right

class ConsistentHash:
    """
    Consistent Hashing implementation for Dynamo-style partitioning
    """
    
    def __init__(self, num_partitions: int = 256):
        """
        Initialize consistent hash ring
        num_partitions: Total number of partitions
        """
        self.num_partitions = num_partitions
        self.ring: List[int] = []  # Sorted list of hash positions
        self.ring_map: Dict[int, str] = {}  # Maps hash position to node_id
        self.node_partitions: Dict[str, List[int]] = {}  # Node -> partitions
        
    def _hash(self, key: str) -> int:
        """Hash a key to a position in the ring"""
        hash_bytes = hashlib.md5(key.encode()).digest()
        return int.from_bytes(hash_bytes[:4], byteorder='big') % self.num_partitions
    
    def add_node(self, node_id: str, num_tokens: int = None) -> None:
        """
        Add a node to the ring with virtual nodes (tokens)
        num_tokens: Number of partitions this node should handle
        """
        if num_tokens is None:
            # Default: distribute partitions evenly
            num_nodes = len(set(self.ring_map.values())) + 1
            num_tokens = self.num_partitions // num_nodes
        
        self.node_partitions[node_id] = []
        
        for i in range(num_tokens):
            # Create virtual node identifier
            virtual_key = f"{node_id}:{i}"
            position = self._hash(virtual_key)
            
            if position not in self.ring_map:
                self.ring.append(position)
                self.ring_map[position] = node_id
                self.node_partitions[node_id].append(position)
        
        self.ring.sort()
    
    def remove_node(self, node_id: str) -> None:
        """Remove a node and redistribute its partitions"""
        if node_id not in self.node_partitions:
            return
        
        # Remove all virtual nodes for this node
        positions = self.node_partitions[node_id]
        for pos in positions:
            if pos in self.ring_map:
                del self.ring_map[pos]
                self.ring.remove(pos)
        
        del self.node_partitions[node_id]
    
    def get_node(self, key: str) -> str:
        """Get the primary node responsible for a key"""
        if not self.ring:
            raise ValueError("Ring is empty")
        
        position = self._hash(key)
        
        # Find the first node clockwise from this position
        idx = bisect_right(self.ring, position)
        if idx == len(self.ring):
            idx = 0
        
        ring_position = self.ring[idx]
        return self.ring_map[ring_position]
    
    def get_preference_list(self, key: str, n: int = 3) -> List[str]:
        """
        Get the preference list for a key
        """
        if not self.ring:
            raise ValueError("Ring is empty")
        
        position = self._hash(key)
        idx = bisect_right(self.ring, position)
        
        preference_list = []
        seen_nodes = set()
        
        # Walk the ring clockwise until we have N distinct nodes
        for i in range(len(self.ring)):
            current_idx = (idx + i) % len(self.ring)
            ring_position = self.ring[current_idx]
            node_id = self.ring_map[ring_position]
            
            if node_id not in seen_nodes:
                preference_list.append(node_id)
                seen_nodes.add(node_id)
                
                if len(preference_list) == n:
                    break
        
        return preference_list
    
    def get_all_nodes(self) -> List[str]:
        """Get list of all unique nodes"""
        return list(self.node_partitions.keys())
    
    def get_node_load(self) -> Dict[str, int]:
        """Get the number of partitions per node"""
        return {node: len(partitions) 
                for node, partitions in self.node_partitions.items()}
    
    def __repr__(self) -> str:
        return f"ConsistentHash(nodes={len(self.node_partitions)}, partitions={self.num_partitions})"
