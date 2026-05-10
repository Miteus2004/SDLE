import os
import time
import subprocess
import sys
import zmq
import json
from src.client.dynamo_client import DynamoClient

class SystemManager:
    def __init__(self):
        # Separate ports by role
        self.storage_ports = [5555, 5556, 5557]
        self.proxy_ports = [6000, 6001]
        
        # Client now connects via proxies to check overall system health
        self.dynamo = DynamoClient(self.proxy_ports)
        self.context = zmq.Context()

    def clear_screen(self):
        os.system('clear' if os.name == 'posix' else 'cls')

    def _is_port_listening(self, port):
        """Check if a process is listening on the specific port"""
        try:
            cmd = f"lsof -ti:{port} -sTCP:LISTEN"
            output = subprocess.check_output(cmd.split(), stderr=subprocess.DEVNULL)
            return bool(output.strip())
        except subprocess.CalledProcessError:
            return False

    def get_states(self, ports):
        """Returns active/inactive lists for a given set of ports"""
        active = []
        inactive = []
        for port in ports:
            if self._is_port_listening(port):
                active.append(port)
            else:
                inactive.append(port)
        return active, inactive

    def display_menu(self):
        s_active, s_inactive = self.get_states(self.storage_ports)
        p_active, p_inactive = self.get_states(self.proxy_ports)
        
        print("\n" + "="*60)
        print("    DYNAMO CLUSTER MANAGER")
        print("="*60)
        print(" -- STORAGE NODES --")
        print(f"    Active:   {s_active}")
        print(f"    Inactive: {s_inactive}")
        print(" -- PROXIES --")
        print(f"    Active:   {p_active}")
        print(f"    Inactive: {p_inactive}")
        print("-" * 60)
        print("1. Show Client Connectivity (Health Check)")
        print("2. Kill a Storage Node")
        print("3. Revive a Storage Node")
        print("4. Kill a Proxy")
        print("5. Revive a Proxy")
        print("6. Add New Storage Node (Scale Up)")
        print("7. Monitor Logs")
        print("8. Stop All & Exit")
        print("="*60)

    def _force_kill_port(self, port):
        """Kill process on port"""
        try:
            cmd = f"lsof -ti:{port} -sTCP:LISTEN"
            pid_bytes = subprocess.check_output(cmd.split())
            pids = pid_bytes.decode().strip().split('\n')
            for pid in pids:
                if pid:
                    subprocess.run(["kill", "-9", pid], check=True)
            time.sleep(0.5) 
        except: pass

    # --- NODE MANAGEMENT ---

    def notify_cluster_of_new_node(self, new_port):
        """Tell existing storage nodes about the new peer"""
        print(f"    Broadcasting Node {new_port} to cluster...")
        # We talk directly to storage nodes for this internal admin task
        for port in self.storage_ports:
            if port == new_port: continue
            try:
                socket = self.context.socket(zmq.REQ)
                socket.connect(f"tcp://localhost:{port}")
                socket.setsockopt(zmq.RCVTIMEO, 1000)
                msg = {'action': 'join', 'port': new_port}
                socket.send_string(json.dumps(msg))
                socket.recv_string()
                socket.close()
            except: pass

    def start_storage_node(self, port):
        self._force_kill_port(port)
        print(f"  Starting Storage Node on {port}...")
        log_file = open(f"node_{port}.log", "w")
        
        # Storage nodes need peer list
        peers_str = ",".join(map(str, [p for p in self.storage_ports if p != port]))
        cmd = [sys.executable, "-m", "src.dynamo.storage_node", str(port), peers_str]
        
        try:
            subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT, start_new_session=True)
            
            # Update internal list
            if port not in self.storage_ports:
                self.storage_ports.append(port)
                self.storage_ports.sort()
                time.sleep(1)
                self.notify_cluster_of_new_node(port)
            print(f"    ✓ Storage Node {port} started")
        except Exception as e:
            print(f"    ✗ Failed: {e}")

    # --- PROXY MANAGEMENT ---

    def start_proxy(self, port):
        self._force_kill_port(port)
        print(f"  Starting Proxy on {port}...")
        log_file = open(f"proxy_{port}.log", "w")
        
        # Proxies don't need args besides port (they assume default backend 5555-5557 or discover)
        cmd = [sys.executable, "-m", "src.proxy.load_balancer", str(port)]
        
        try:
            subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT, start_new_session=True)
            print(f"      Proxy {port} started")
        except Exception as e:
            print(f"      Failed: {e}")

    # --- ACTIONS ---

    def monitor_logs(self):
        self.clear_screen()
        print("=== MONITORING LOGS (Ctrl+C to Exit) ===")
        print("Streaming output from node_*.log and proxy_*.log...\n")
        try:
            subprocess.run("tail -f node_*.log proxy_*.log", shell=True)
        except KeyboardInterrupt:
            print("\nStopped monitoring.")

    def add_new_storage_node(self):
        self.clear_screen()
        next_port = max(self.storage_ports) + 1 if self.storage_ports else 5555
        print(f"  Add Storage Node {next_port}? (y/n)")
        if input("  > ").lower() == 'y':
            self.start_storage_node(next_port)
        input("\nPress Enter...")

    def kill_process(self, port_list, type_name):
        self.clear_screen()
        active, _ = self.get_states(port_list)
        print(f"\n=== KILL {type_name.upper()} (Active: {active}) ===\n")
        try:
            port = int(input("  Port: "))
            if port in active:
                self._force_kill_port(port)
        except: pass
        input("\nPress Enter...")

    def revive_process(self, port_list, type_name, start_func):
        self.clear_screen()
        _, inactive = self.get_states(port_list)
        print(f"\n=== REVIVE {type_name.upper()} (Inactive: {inactive}) ===\n")
        try:
            port = int(input("  Port: "))
            if port in inactive:
                start_func(port)
        except: pass
        input("\nPress Enter...")

    def show_health(self):
        self.clear_screen()
        print("\n=== CLIENT CONNECTIVITY CHECK ===\n")
        print("Attempting to reach cluster via Proxies...")
        
        # Use the client logic to ping
        health = self.dynamo.get_cluster_health()
        
        print(f"  Overall Status: {health['status'].upper()}")
        print(f"  Proxies Online: {health.get('proxies_online', [])}")
        print(f"  Proxies Offline: {health.get('proxies_offline', [])}")
        print("\n(Note: This checks if the Client can talk to Proxies.")
        print(" Use the main menu to see OS-level status of processes.)")
        
        input("\nPress Enter to continue...")

    def stop_all_and_exit(self):
        print("\nStopping all managed processes...")
        for p in self.storage_ports: self._force_kill_port(p)
        for p in self.proxy_ports: self._force_kill_port(p)
        sys.exit(0)

    def run(self):
        while True:
            self.clear_screen()
            self.display_menu()
            c = input("\nChoice: ")
            
            if c=='1': self.show_health()
            
            # Storage
            elif c=='2': self.kill_process(self.storage_ports, "Storage Node")
            elif c=='3': self.revive_process(self.storage_ports, "Storage Node", self.start_storage_node)
            
            # Proxy
            elif c=='4': self.kill_process(self.proxy_ports, "Proxy")
            elif c=='5': self.revive_process(self.proxy_ports, "Proxy", self.start_proxy)
            
            elif c=='6': self.add_new_storage_node()
            elif c=='7': self.monitor_logs()
            elif c=='8': self.stop_all_and_exit()

if __name__ == '__main__':
    SystemManager().run()