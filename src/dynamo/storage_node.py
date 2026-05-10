import json
import zmq
import sys
import time
from typing import Dict, List, Optional, Set
from dataclasses import dataclass

from src.client.operations import ShoppingListOperations
from src.dynamo.consistent_hash import ConsistentHash


@dataclass
class NodeConfig:
    node_id: str
    port: int
    peer_ports: List[int]  # Ports of other nodes
    N: int = 3  # Replication factor
    R: int = 2  # Read quorum
    W: int = 2  # Write quorum


class DynamoStorageNode:
    """
    Replication, quorum operations, and failure handling
    """
    
    def __init__(self, config: NodeConfig):
        self.config = config
        self.node_id = config.node_id
        self.port = config.port
        db_path = f"node_{config.port}.db"
        self.ops = ShoppingListOperations(db_path)
        self.ops.node_id = config.node_id
        
        # Consistent hashing ring
        self.ring = ConsistentHash(num_partitions=256)
        self._init_ring()
        
        # ZeroMQ setup
        self.context = zmq.Context()
        
        # Server socket 
        self.server_socket = self.context.socket(zmq.REP)
        self.server_socket.setsockopt(zmq.LINGER, 0)
        self.server_socket.bind(f"tcp://*:{config.port}")
        
        # Client sockets 
        self.peer_sockets: Dict[str, zmq.Socket] = {}
        self.hints: Dict[str, List[dict]] = {}
        self.failed_nodes: Set[str] = set()
        
        # Clean Startup Log
        print(f"✓ Node {self.port} is active (Peers: {config.peer_ports})")
    
    def _init_ring(self):
        self.ring.add_node(self.node_id)
        for p in self.config.peer_ports:
            self.ring.add_node(f"node_{p}")

    def _get_peer_socket(self, peer_port: int) -> zmq.Socket:
        """Get or create socket to peer"""
        peer_addr = f"tcp://localhost:{peer_port}"
        
        if peer_addr not in self.peer_sockets:
            socket = self.context.socket(zmq.REQ)
            socket.connect(peer_addr)
            # Fast internal timeout (500ms)
            socket.setsockopt(zmq.RCVTIMEO, 500) 
            socket.setsockopt(zmq.LINGER, 0)
            self.peer_sockets[peer_addr] = socket
        return self.peer_sockets[peer_addr]
    
    def _send_to_peer(self, peer_port: int, message: dict) -> Optional[dict]:
        """Send message to peer node"""
        peer_id = f"node_{peer_port}"
        
        if peer_id in self.failed_nodes:
            if int(time.time() * 1000) % 100 != 0:
                return None

        try:
            socket = self._get_peer_socket(peer_port)
            socket.send_string(json.dumps(message))
            response = socket.recv_string()
            
            if peer_id in self.failed_nodes:
                self.failed_nodes.remove(peer_id)
                print(f"    Node {peer_id} recovered")
            
            return json.loads(response)
        except Exception:
            # Only log failure once to avoid spam
            if peer_id not in self.failed_nodes:
                print(f"  [FAILURE] Lost connection to {peer_id}")
                self.failed_nodes.add(peer_id)
            
            # Clean up socket
            peer_addr = f"tcp://localhost:{peer_port}"
            if peer_addr in self.peer_sockets:
                self.peer_sockets[peer_addr].close()
                del self.peer_sockets[peer_addr]
            return None

    def handle_join(self, new_node_port: int):
        """Handle a new node joining the cluster dynamically"""
        new_node_id = f"node_{new_node_port}"
        
        if new_node_id not in self.ring.get_all_nodes():
            self.ring.add_node(new_node_id)
            print(f"  [RING UPDATE] Added {new_node_id} to ring.")
            
            if new_node_port != self.port and new_node_port not in self.config.peer_ports:
                self.config.peer_ports.append(new_node_port)
        return {'status': 'ok'}

    def handle_request(self, request: dict) -> dict:
        """Handle incoming request"""
        action = request.get('action')
        
        if action == 'ping':
            return {'status': 'ok', 'node_id': self.node_id, 'peers': self.config.peer_ports}
        elif action == 'join':
            return self.handle_join(request.get('port'))
        elif action == 'put':
            return self._coordinate_write(request['list_id'], request['list_data'])
        elif action == 'get':
            return self._coordinate_read(request['list_id'])
        elif action == 'replicate_write':
            try:
                self.ops.import_list_snapshot(request['list_data'])
                return {'status': 'ok'}
            except Exception as e:
                return {'status': 'error', 'reason': str(e)}
        elif action == 'replicate_read':
            try:
                return {'status': 'ok', 'list_data': self.ops.get_list_snapshot(request['list_id'])}
            except Exception as e:
                return {'status': 'error', 'reason': str(e)}
        
        return {'status': 'error', 'reason': 'unknown_action'}

    def _coordinate_write(self, list_id: str, list_data: dict) -> dict:
        # Sloppy Quorum: Get extra candidates in case of failures
        preference_list = self.ring.get_preference_list(list_id, n=self.config.N + 2)
        
        successful = 0
        failed_nodes = []
        
        for node_id in preference_list:
            if successful >= self.config.W: break

            if node_id == self.node_id:
                try:
                    self.ops.import_list_snapshot(list_data)
                    successful += 1
                except: pass
            else:
                p_port = int(node_id.split('_')[1])
                resp = self._send_to_peer(p_port, {'action': 'replicate_write', 'list_data': list_data})
                if resp and resp.get('status') == 'ok': 
                    successful += 1
                else: 
                    failed_nodes.append(node_id)

        # Hinted Handoff
        if successful >= self.config.W:
            for fail_id in failed_nodes:
                 # Simplified: Store hint locally
                 self._store_hint(fail_id, list_id, list_data)
            return {'status': 'ok', 'replicas': successful}
            
        return {'status': 'error', 'reason': 'quorum_not_met', 'replicas': successful}

    def _coordinate_read(self, list_id: str) -> dict:
        preference_list = self.ring.get_preference_list(list_id, n=self.config.N + 2)
        versions = []
        
        for node_id in preference_list:
            if len(versions) >= self.config.R: break
                
            if node_id == self.node_id:
                try: versions.append(self.ops.get_list_snapshot(list_id))
                except: pass
            else:
                p_port = int(node_id.split('_')[1])
                resp = self._send_to_peer(p_port, {'action': 'replicate_read', 'list_id': list_id})
                if resp and resp.get('status') == 'ok': versions.append(resp['list_data'])
        
        if len(versions) >= self.config.R:
            versions.sort(key=lambda x: x['last_modified'], reverse=True)
            
            best_version = versions[0]
            return {
                'status': 'ok', 
                'list_data': best_version, 
                'versions': len(versions)
            }
            
        return {'status': 'error', 'reason': 'quorum_not_met'}

    def _store_hint(self, target, list_id, data):
        if target not in self.hints: self.hints[target] = []
        self.hints[target].append({'list_id': list_id, 'list_data': data})
        # Log this so you see it in the terminal
        print(f"  [HINT] Stored handoff data for {target}")

    def _deliver_hints(self):
        """Try to deliver stored hints to recovered nodes"""
        for target, hints in list(self.hints.items()):
            p_port = int(target.split('_')[1])
            delivered = []
            
            # Try to send one hint to check connectivity
            if hints:
                if self._send_to_peer(p_port, {'action': 'ping'}): 
                     # If ping works, dump hints
                     print(f"  [HANDOFF] delivering {len(hints)} items to recovered {target}...")
                     
                     for hint in hints:
                        if self._send_to_peer(p_port, {'action': 'replicate_write', 'list_data': hint['list_data']}):
                            delivered.append(hint)

            for d in delivered:
                self.hints[target].remove(d)
            if not self.hints[target]:
                del self.hints[target]

    def run(self):
        counter = 0
        while True:
            try:
                # No 'print' loop here, to keep terminal clean
                msg = self.server_socket.recv_string()
                resp = self.handle_request(json.loads(msg))
                self.server_socket.send_string(json.dumps(resp))
                
                counter += 1
                if counter % 10 == 0: self._deliver_hints()
            except Exception:
                # Silent fail on server socket error to avoid spam
                self.server_socket.send_string(json.dumps({'status': 'error'}))

if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(1)
    port = int(sys.argv[1])
    peers = [int(p) for p in sys.argv[2].split(',')] if len(sys.argv) > 2 else [p for p in [5555,5556,5557] if p!=port]
    DynamoStorageNode(NodeConfig(f"node_{port}", port, peers)).run()