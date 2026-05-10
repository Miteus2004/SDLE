import json
import zmq
import random
from typing import List, Optional

class DynamoClient:    
    def __init__(self, proxy_ports: List[int] = None, client_id: str = "Client"):
        if proxy_ports is None:
            proxy_ports = [6000, 6001]
        
        self.proxy_ports = proxy_ports
        self.client_id = client_id
        self.context = zmq.Context()
        self.sockets = {}
        
        print(f"  Client connected to Proxies: {proxy_ports}")
    
    def _get_socket(self, port: int) -> zmq.Socket:
        if port not in self.sockets:
            socket = self.context.socket(zmq.REQ)
            socket.connect(f"tcp://localhost:{port}")
            socket.setsockopt(zmq.RCVTIMEO, 3000)  # 3s timeout
            socket.setsockopt(zmq.LINGER, 0) # Do not wait for unsent messages on close
            self.sockets[port] = socket
        return self.sockets[port]
    
    def _send_request_to_proxy(self, request: dict) -> Optional[dict]:
        current_failed = set()

        # Retry loop for proxy failures
        retries = len(self.proxy_ports)
        
        for _ in range(retries):
            available = [p for p in self.proxy_ports if p not in current_failed]
            if not available:
                break

            proxy_port = random.choice(available)

            print(f"  [{self.client_id}] -> Sending to Proxy {proxy_port}...")
            
            try:
                socket = self._get_socket(proxy_port)
                socket.send_string(json.dumps(request))
                response = socket.recv_string()
                
                return json.loads(response)
                
            except (zmq.error.Again, Exception) as e:
                print(f"  Proxy {proxy_port} failed/timed out. Trying next...")
                current_failed.add(proxy_port)
                
                # Close "dirty" socket to force fresh connection on retry
                if proxy_port in self.sockets:
                    self.sockets[proxy_port].close()
                    del self.sockets[proxy_port]
        
        return {'status': 'error', 'reason': 'cluster_unavailable'}
    
    def put_list(self, list_id: str, list_data: dict) -> dict:
        # Client just sends data. The proxy decides which backend node gets it.
        request = {
            'action': 'put',
            'list_id': list_id,
            'list_data': list_data
        }
        return self._send_request_to_proxy(request)

    def get_list(self, list_id: str) -> dict:
        request = {
            'action': 'get',
            'list_id': list_id
        }
        return self._send_request_to_proxy(request)
    
    def get_cluster_health(self) -> dict:
        """
        Checks proxy health. Resets connections on failure to allow immediate recovery.
        """
        healthy = []
        failed = []
        
        for port in self.proxy_ports:
            try:
                socket = self._get_socket(port)
                socket.send_string(json.dumps({'action': 'ping'}))
                # Raises exception if proxy is down (timeout)
                socket.recv_string()
                
                healthy.append(port)
                
            except Exception:
                failed.append(port)
                
                if port in self.sockets:
                    self.sockets[port].close()
                    del self.sockets[port]
        
        return {
            'status': 'healthy' if not failed else 'degraded',
            'proxies_online': healthy,
            'proxies_offline': failed
        }
    
    def close(self):
        """Close all sockets"""
        for socket in self.sockets.values():
            socket.close()
        self.context.term()
