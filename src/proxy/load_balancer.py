import zmq
import json
import random
import sys

class LoadBalancer:
    def __init__(self, frontend_port, backend_ports=None):
        if backend_ports is None:
            backend_ports = [5555, 5556, 5557]
            
        self.frontend_port = frontend_port
        self.backend_ports = backend_ports
        self.context = zmq.Context()
        
        # Frontend: Listen to Client
        self.frontend = self.context.socket(zmq.REP)
        self.frontend.bind(f"tcp://*:{frontend_port}")
        
        # Backend: Talk to Storage Nodes
        self.backend_sockets = {} 
        self.failed_nodes = set()
        
        print(f"[Proxy {frontend_port}] Started. Forwarding to: {backend_ports}")

    def _get_backend_socket(self, port):
        if port not in self.backend_sockets:
            socket = self.context.socket(zmq.REQ)
            socket.connect(f"tcp://localhost:{port}")
            socket.setsockopt(zmq.RCVTIMEO, 2000) # 2s timeout
            socket.setsockopt(zmq.LINGER, 0)
            self.backend_sockets[port] = socket
        return self.backend_sockets[port]

    def _get_healthy_node(self):
        """Select a random node that is not marked as failed."""
        healthy = [p for p in self.backend_ports if p not in self.failed_nodes]
        
        if not healthy:
            # Assume nodes might be back
            self.failed_nodes.clear()
            healthy = self.backend_ports
            
        return random.choice(healthy)

    def _forward_with_retry(self, request_data):
        """
        Forward request to backend. If a node times out, retry with another immediately.
        """
        try:
            req_json = json.loads(request_data)
            if req_json.get('action') == 'ping':
                return json.dumps({'status': 'ok', 'node_id': f'proxy_{self.frontend_port}'})
        except:
            pass 

        # Retry loop: try finding a healthy node up to N times
        max_retries = len(self.backend_ports)
        
        for _ in range(max_retries):
            node_port = self._get_healthy_node()
            
            try:
                socket = self._get_backend_socket(node_port)
                socket.send_string(request_data)
                
                response = socket.recv_string()
                
                # Success: node is healthy
                self.failed_nodes.discard(node_port)
                return response

            except zmq.error.Again:
                print(f"  [Proxy] Timeout on Node {node_port}. Retrying...")
                self.failed_nodes.add(node_port)
                
                # Close broken socket
                if node_port in self.backend_sockets:
                    self.backend_sockets[node_port].close()
                    del self.backend_sockets[node_port]
            
            except Exception as e:
                print(f"  [Proxy] Error on Node {node_port}: {e}")
                self.failed_nodes.add(node_port)
                if node_port in self.backend_sockets:
                    self.backend_sockets[node_port].close()
                    del self.backend_sockets[node_port]
        
        return json.dumps({
            'status': 'error', 
            'reason': 'service_unavailable',
            'message': 'All storage nodes are down or unreachable.'
        })

    def run(self):
        while True:
            try:
                # 1. Receive from Client
                message = self.frontend.recv_string()
                
                # 2. Forward to Backend (with retry logic)
                response = self._forward_with_retry(message)
                
                # 3. Reply to Client
                self.frontend.send_string(response)
                
            except KeyboardInterrupt:
                print(f"\n[Proxy {self.frontend_port}] Shutting down...")
                break
            except Exception as e:
                print(f"Critical Proxy Error: {e}")
                try:
                    self.frontend.send_string(json.dumps({'status': 'error', 'reason': 'proxy_internal_error'}))
                except:
                    pass
        
        self.frontend.close()
        for s in self.backend_sockets.values():
            s.close()
        self.context.term()

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python load_balancer.py <port>")
        sys.exit(1)
        
    port = int(sys.argv[1])
    lb = LoadBalancer(port)
    lb.run()
